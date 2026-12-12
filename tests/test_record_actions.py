"""`lines`, `pdf`, record actions and collection actions that the factory adds."""

import json
from unittest.mock import MagicMock, patch

import httpx
import pytest
import respx
from typer.testing import CliRunner

from dualentry_cli.client import APIError, DualEntryClient
from dualentry_cli.commands import Action, ActionBody, make_resource_app
from dualentry_cli.main import app

runner = CliRunner()
BASE = "https://api.example.com/public/v2"

LINES_RESOURCES = [
    "invoices",
    "sales-orders",
    "bills",
    "journal-entries",
    "purchase-orders",
    "customer-prepayment-applications",
    "customer-deposits",
    "customer-refunds",
    "customer-credits",
    "cash-sales",
    "customer-payments",
    "vendor-payments",
    "vendor-prepayment-applications",
    "vendor-credits",
    "vendor-refunds",
    "direct-expenses",
    "inventory-adjustments",
    "inventory-fulfillments",
    "inventory-receipts",
    "inventory-transfers",
    "statistical-journals",
]


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.get.return_value = {"items": [], "count": 0}
    client.post.return_value = {"success": True}
    client.put.return_value = {"success": True}
    with patch("dualentry_cli.main.get_client", return_value=client):
        yield client


@pytest.mark.parametrize("resource", LINES_RESOURCES)
def test_lines_reads_the_lines_route_of_the_record(resource, mock_client):
    result = runner.invoke(app, [resource, "lines", "7", "--limit", "5", "--offset", "10", "-o", "json"])

    assert result.exit_code == 0, result.output
    mock_client.get.assert_called_once_with(f"/{resource}/7/lines/", params={"limit": 5, "offset": 10})


def test_lines_strips_the_record_prefix(mock_client):
    result = runner.invoke(app, ["invoices", "lines", "IN-7", "-o", "json"])

    assert result.exit_code == 0, result.output
    mock_client.get.assert_called_once_with("/invoices/7/lines/", params={"limit": 20, "offset": 0})


def test_lines_all_pages_through_the_lines_route(mock_client):
    mock_client.paginate.return_value = {"items": [{"id": 1}, {"id": 2}], "count": 2}

    result = runner.invoke(app, ["bills", "lines", "3", "--all", "-o", "json"])

    assert result.exit_code == 0, result.output
    mock_client.paginate.assert_called_once_with("/bills/3/lines/", start_offset=0)
    assert json.loads(result.stdout)["items"] == [{"id": 1}, {"id": 2}]


def test_lines_all_truncated_prints_a_lines_resume_command(mock_client):
    mock_client.paginate.return_value = {"items": [{"id": 1}], "count": 900, "next_offset": 500}

    result = runner.invoke(app, ["bills", "lines", "3", "--all", "-o", "json"])

    assert result.exit_code == 0, result.output
    assert "dualentry bills lines 3 --all --offset 500" in result.stderr


@pytest.mark.parametrize("resource", ["invoices", "customer-credits"])
@respx.mock
def test_pdf_writes_the_response_bytes_to_the_file(resource, tmp_path):
    pdf_bytes = b"%PDF-1.7\n\x00\xff binary body"
    respx.get(f"{BASE}/{resource}/12/pdf/").mock(return_value=httpx.Response(200, content=pdf_bytes, headers={"content-type": "application/pdf"}))
    target = tmp_path / "out.pdf"

    with patch("dualentry_cli.main.get_client", return_value=DualEntryClient(api_url="https://api.example.com", api_key="test_key")):
        result = runner.invoke(app, [resource, "pdf", "12", "--output", str(target)])

    assert result.exit_code == 0, result.output
    assert target.read_bytes() == pdf_bytes


@respx.mock
def test_pdf_error_writes_no_file(tmp_path):
    respx.get(f"{BASE}/invoices/12/pdf/").mock(return_value=httpx.Response(404, json={"errors": {"__all__": ["Not found"]}}))
    target = tmp_path / "out.pdf"

    with patch("dualentry_cli.main.get_client", return_value=DualEntryClient(api_url="https://api.example.com", api_key="test_key")):
        result = runner.invoke(app, ["invoices", "pdf", "12", "--output", str(target)])

    assert result.exit_code != 0
    assert not target.exists()


@respx.mock
def test_get_bytes_raises_the_api_error_of_a_refusal():
    respx.get(f"{BASE}/invoices/12/pdf/").mock(return_value=httpx.Response(500, json={"errors": {"pdf_service": ["down"]}}))
    client = DualEntryClient(api_url="https://api.example.com", api_key="test_key")

    with pytest.raises(APIError) as exc:
        client.get_bytes("/invoices/12/pdf/")

    assert exc.value.status_code == 500


def test_pdf_requires_an_output_file(mock_client):
    result = runner.invoke(app, ["invoices", "pdf", "12"])

    assert result.exit_code == 2
    mock_client.get_bytes.assert_not_called()


@pytest.mark.parametrize(
    ("argv", "route"),
    [
        (["invoices", "send", "IN-4"], "/invoices/4/send/"),
        (["quotes", "send", "9"], "/quotes/9/send/"),
        (["amortizable-assets", "terminate", "2"], "/amortizable-assets/2/terminate/"),
        (["ownership-recognitions", "reverse", "5"], "/ownership-recognitions/5/reverse/"),
    ],
)
def test_action_without_file_posts_an_empty_body(argv, route, mock_client):
    result = runner.invoke(app, [*argv, "-o", "json"])

    assert result.exit_code == 0, result.output
    mock_client.post.assert_called_once_with(route, json={})


def test_action_sends_the_file_as_the_body(tmp_path, mock_client):
    body = {"to_emails": ["ap@example.com"], "subject": "Your invoice"}
    file = tmp_path / "send.json"
    file.write_text(json.dumps(body))

    result = runner.invoke(app, ["invoices", "send", "4", "--file", str(file), "-o", "json"])

    assert result.exit_code == 0, result.output
    mock_client.post.assert_called_once_with("/invoices/4/send/", json=body)


def test_required_body_action_refuses_a_missing_file(mock_client):
    result = runner.invoke(app, ["allocation-schedules", "run", "3"])

    assert result.exit_code == 2
    mock_client.post.assert_not_called()


def test_action_on_an_id_resource_keeps_the_key(tmp_path, mock_client):
    file = tmp_path / "run.json"
    file.write_text(json.dumps({"period_start_date": "2026-01-01", "period_end_date": "2026-01-31"}))

    result = runner.invoke(app, ["allocation-schedules", "run", "IN-3", "--file", str(file), "-o", "json"])

    assert result.exit_code == 0, result.output
    mock_client.post.assert_called_once_with("/allocation-schedules/IN-3/run/", json={"period_start_date": "2026-01-01", "period_end_date": "2026-01-31"})


def test_currencies_toggle_puts_with_no_body(mock_client):
    result = runner.invoke(app, ["currencies", "toggle", "EUR", "-o", "json"])

    assert result.exit_code == 0, result.output
    mock_client.put.assert_called_once_with("/currencies/EUR/toggle/", json=None)
    mock_client.post.assert_not_called()


def test_vat_rates_import_posts_to_the_collection_route(mock_client):
    result = runner.invoke(app, ["vat-rates", "import", "-o", "json"])

    assert result.exit_code == 0, result.output
    mock_client.post.assert_called_once_with("/vat-rates/import/", json=None)


def test_collection_action_with_a_body_is_refused_at_build():
    with pytest.raises(ValueError, match="takes no body"):
        make_resource_app("widgets", "widget", "widgets", collection_actions=(Action("import", "Import.", body=ActionBody.OPTIONAL),), filters=set())
