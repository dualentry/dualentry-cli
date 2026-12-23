import json
from uuid import uuid4

import httpx
import pytest
from rich.console import Console
from typer.testing import CliRunner

from dualentry_cli.client import APIError, DualEntryClient
from dualentry_cli.main import app

API = "https://api.example.com"
JOBS = f"{API}/public/v2/intercompany-bill-jobs/"
runner = CliRunner()

BILL = {"id": 201, "number": 7, "code": "BI-7", "record_status": "draft", "company_id": 2, "company_name": "Buyer", "has_access": True}
NO_ACCESS_BILL = BILL | {"id": None, "number": None, "code": None, "has_access": False}


def _item(status, *, message="", bill=None, invoice_id=101, invoice_code="INV-1"):
    return {"id": 1, "status": status, "invoice_id": invoice_id, "invoice_code": invoice_code, "reason": None, "message": message, "bill": bill}


def _job(status="completed", display_status=None, items=(), **fields):
    counts = {"created_count": 0, "posted_count": 0, "for_approval_count": 0, "skipped_count": 0, "failed_count": 0}
    return {
        "id": 42,
        "kind": "create_drafts",
        "status": status,
        "display_status": display_status or status,
        "total_count": len(items),
        **counts,
        "error": "",
        "created_by_name": "Test User",
        "agent": {"channel": "cli", "client_name": None},
        "created_at": "2026-12-01T10:00:00Z",
        "completed_at": None,
        "items": list(items),
        **fields,
    }


def _ok(job):
    return httpx.Response(200, json=job)


@pytest.fixture(autouse=True)
def client(monkeypatch):
    monkeypatch.setattr("dualentry_cli.output.console", Console(width=160))
    with DualEntryClient(api_url=API, api_key=str(uuid4())) as api:
        monkeypatch.setattr("dualentry_cli.main.get_client", lambda: api)
        yield api


@pytest.fixture
def pauses(monkeypatch):
    calls = []
    monkeypatch.setattr("dualentry_cli.commands.intercompany_bill_jobs.time.sleep", calls.append)
    return calls


@pytest.mark.parametrize(
    ("args", "path", "body"),
    [
        pytest.param(["create", "--invoice-id", "101,102"], "", {"invoice_ids": [101, 102], "post": False}, id="create-drafts"),
        pytest.param(["create", "--invoice-id", "101", "--invoice-id", "102", "--post"], "", {"invoice_ids": [101, 102], "post": True}, id="create-and-post"),
        pytest.param(["post-bills", "--bill-id", "201,202"], "post_bills/", {"bill_ids": [201, 202]}, id="post-bills"),
    ],
)
def test_start_sends_the_ids_and_shows_the_job(respx_mock, args, path, body):
    route = respx_mock.post(f"{JOBS}{path}").respond(202, json={"job_id": 42})

    human = runner.invoke(app, ["intercompany-bill-jobs", *args])
    machine = runner.invoke(app, ["intercompany-bill-jobs", *args, "-o", "json"])

    assert human.exit_code == 0, human.output
    assert "intercompany-bill-jobs wait 42" in human.output
    assert json.loads(machine.stdout) == {"job_id": 42}
    assert [json.loads(call.request.content) for call in route.calls] == [body, body]


@pytest.mark.parametrize("args", [["create"], ["post-bills"], ["create", "--invoice-id", ""], ["create", "--invoice-id", "IN-101"], ["post-bills", "--bill-id", "1,x"]])
def test_start_without_valid_ids_sends_nothing(respx_mock, args):
    result = runner.invoke(app, ["intercompany-bill-jobs", *args])

    assert result.exit_code == 2, result.output
    assert not respx_mock.calls


def test_list_shows_the_jobs_of_the_requested_page(respx_mock):
    row = _job(display_status="partially_failed", total_count=3, created_count=2, failed_count=1)
    respx_mock.get(JOBS, params={"limit": 5, "offset": 10}).respond(json={"items": [row], "count": 11})

    result = runner.invoke(app, ["intercompany-bill-jobs", "list", "--limit", "5", "--offset", "10"])

    assert result.exit_code == 0, result.output
    for text in ("42", "Create drafts", "partially failed", "2 created, 1 failed", "Test User", "Showing 1 of 11"):
        assert text in result.output


def test_get_shows_the_bill_or_the_message_of_each_item(respx_mock):
    long_message = "The exchange rate is not available for the invoice date. [EUR/USD] Add the rate and run the job again for this invoice."
    items = [
        _item("created", bill=BILL),
        _item("skipped", message="A bill already exists for this invoice.", bill=NO_ACCESS_BILL, invoice_code=None, invoice_id=102),
        _item("failed", message=long_message, invoice_code="INV-3"),
    ]
    respx_mock.get(f"{JOBS}42/").respond(json=_job(display_status="partially_failed", items=items, created_count=1, skipped_count=1, failed_count=1))

    result = runner.invoke(app, ["intercompany-bill-jobs", "get", "42"])

    assert result.exit_code == 0, result.output
    for text in ("BI-7", "IN-102", "No access", "A bill already exists for this invoice.", "INV-3", "[EUR/USD]", "for this invoice.", "Test User", "cli"):
        assert text in result.output


def test_get_shows_the_error_of_a_failed_job(respx_mock):
    respx_mock.get(f"{JOBS}42/").respond(json=_job("failed", error="The job stopped."))

    assert "The job stopped." in runner.invoke(app, ["intercompany-bill-jobs", "get", "42"]).output


def test_wait_polls_until_the_job_completes(respx_mock, pauses):
    done = _job(items=[_item("skipped", message="Nothing to bill.")], skipped_count=1)
    respx_mock.get(f"{JOBS}42/").mock(side_effect=[_ok(_job("initiated", "in_progress")), _ok(_job("in_progress")), _ok(done)])

    result = runner.invoke(app, ["intercompany-bill-jobs", "wait", "42", "--interval", "2", "-o", "json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == done
    assert pauses == [2, 2]


@pytest.mark.parametrize(
    "job",
    [
        pytest.param(_job("failed", error="The job stopped."), id="job-failed"),
        pytest.param(_job(display_status="partially_failed", items=[_item("created"), _item("failed", message="Period is locked.")], failed_count=1), id="item-failed"),
    ],
)
def test_wait_exits_one_when_the_job_or_an_item_failed(respx_mock, job):
    respx_mock.get(f"{JOBS}42/").respond(json=job)

    result = runner.invoke(app, ["intercompany-bill-jobs", "wait", "42"])

    assert result.exit_code == 1
    assert (job["error"] or "Period is locked.") in result.output


def test_wait_exits_one_at_the_timeout(respx_mock, pauses, monkeypatch):
    clock = iter([0.0, 0.0, 10.0])
    monkeypatch.setattr("dualentry_cli.commands.intercompany_bill_jobs.time.monotonic", lambda: next(clock))
    respx_mock.get(f"{JOBS}42/").respond(json=_job("in_progress"))

    result = runner.invoke(app, ["intercompany-bill-jobs", "wait", "42", "--timeout", "5"])

    assert result.exit_code == 1
    assert "Timed out" in result.stderr
    assert "still running" in result.stderr


@pytest.mark.parametrize(
    ("status", "errors", "message"),
    [
        (400, {"invoice_ids": ["Select 50 invoices or fewer."]}, "Select 50 invoices or fewer."),
        (402, {"__all__": ["Subscription required for this feature"]}, "bills subscription"),
        (403, {"__all__": ["Access denied"]}, "invoice view and bill create access"),
        (404, {"detail": ["Not found."]}, "access to its company"),
        (422, {"__all__": ["An intercompany bill job needs a user."]}, "needs a user"),
        (503, {"error": ["The bill queue is not available. Try again."]}, "temporarily unavailable"),
    ],
)
def test_start_reports_api_refusals(respx_mock, status, errors, message):
    respx_mock.post(JOBS).respond(status, json={"success": False, "errors": errors})

    result = runner.invoke(app, ["intercompany-bill-jobs", "create", "--invoice-id", "101"])

    assert isinstance(result.exception, APIError)
    assert result.exception.status_code == status
    assert message in result.exception.detail
    assert "Started" not in result.output
