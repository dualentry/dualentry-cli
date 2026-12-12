"""Commands that call one v2 route the CRUD factory does not cover."""

import json
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from dualentry_cli.main import app

runner = CliRunner()


@pytest.fixture
def client():
    mock = MagicMock()
    mock.get.return_value = {"items": [], "count": 0}
    mock.post.return_value = {"success": True}
    mock.delete.return_value = {"success": True}
    with patch("dualentry_cli.main.get_client", return_value=mock):
        yield mock


def _json_file(tmp_path, body: dict):
    file = tmp_path / "body.json"
    file.write_text(json.dumps(body))
    return str(file)


@pytest.mark.parametrize("party", ["customer", "vendor"])
def test_merge_sends_target_and_every_source(party, client):
    result = runner.invoke(app, [f"{party}s", "merge", "--target", "12", "--source", "34", "--source", "56", "-o", "json"])

    assert result.exit_code == 0, result.output
    client.post.assert_called_once_with(f"/{party}s/merge/", json={f"target_{party}_id": 12, f"source_{party}_ids": [34, 56]})


def test_merge_adds_the_field_sources_of_the_file(tmp_path, client):
    file = _json_file(tmp_path, {"field_sources": {"email": 34}, "custom_field_sources": {"7": 12}})

    result = runner.invoke(app, ["customers", "merge", "--target", "12", "--source", "34", "--file", file, "-o", "json"])

    assert result.exit_code == 0, result.output
    client.post.assert_called_once_with(
        "/customers/merge/",
        json={"field_sources": {"email": 34}, "custom_field_sources": {"7": 12}, "target_customer_id": 12, "source_customer_ids": [34]},
    )


def test_merge_refuses_ids_in_the_file(tmp_path, client):
    file = _json_file(tmp_path, {"source_customer_ids": [99]})

    result = runner.invoke(app, ["customers", "merge", "--target", "12", "--source", "34", "--file", file])

    assert result.exit_code == 2
    assert "source_customer_ids" in result.output
    client.post.assert_not_called()


def test_merge_requires_a_source(client):
    result = runner.invoke(app, ["vendors", "merge", "--target", "12"])

    assert result.exit_code == 2
    client.post.assert_not_called()


@pytest.mark.parametrize(("flags", "params"), [([], None), (["--include-tax"], {"include_tax": "true"})])
def test_preview_schedule_sends_include_tax_only_when_asked(flags, params, tmp_path, client):
    file = _json_file(tmp_path, {"customer_id": 1})

    result = runner.invoke(app, ["contracts", "preview-schedule", "--file", file, *flags, "-o", "json"])

    assert result.exit_code == 0, result.output
    client.post.assert_called_once_with("/contracts/actions/preview_schedule/", json={"customer_id": 1}, params=params)


def test_milestones_complete_sends_the_date(client):
    result = runner.invoke(app, ["contracts", "milestones", "complete", "5", "9", "--date", "2026-03-31", "-o", "json"])

    assert result.exit_code == 0, result.output
    client.post.assert_called_once_with("/contracts/5/milestones/9/complete/", json={"date": "2026-03-31"})


def test_terminations_list_sends_status_as_record_status(client):
    result = runner.invoke(app, ["contracts", "terminations", "list", "5", "--status", "archived", "-o", "json"])

    assert result.exit_code == 0, result.output
    client.get.assert_called_once_with("/contracts/5/terminations/", params={"record_status": "archived", "limit": 20, "offset": 0})


@pytest.mark.parametrize(
    ("argv", "resume"),
    [
        (["contracts", "change-orders", "list", "5"], "dualentry contracts change-orders list 5 --all --offset 500"),
        (["contracts", "terminations", "list", "5"], "dualentry contracts terminations list 5 --all --offset 500"),
        (["contracts", "milestones", "list", "5"], "dualentry contracts milestones list 5 --all --offset 500"),
        (["companies", "payment-instructions", "3"], "dualentry companies payment-instructions 3 --all --offset 500"),
        (["withholding-tax", "open-items", "--company", "2"], "dualentry withholding-tax open-items --all --offset 500 --company 2"),
    ],
)
def test_nested_list_resume_hint_names_the_cli_command(argv, resume, client):
    client.paginate.return_value = {"items": [{"id": 1}], "count": 900, "next_offset": 500}

    result = runner.invoke(app, [*argv, "--all", "-o", "json"])

    assert result.exit_code == 0, result.output
    assert resume in result.stderr


def test_terminations_create_get_and_delete_use_both_ids(tmp_path, client):
    file = _json_file(tmp_path, {"termination_type": "refund", "termination_date": "2026-06-30"})

    assert runner.invoke(app, ["contracts", "terminations", "create", "5", "--file", file, "-o", "json"]).exit_code == 0
    assert runner.invoke(app, ["contracts", "terminations", "get", "5", "8", "-o", "json"]).exit_code == 0
    assert runner.invoke(app, ["contracts", "terminations", "delete", "5", "8", "-o", "json"]).exit_code == 0

    client.post.assert_called_once_with("/contracts/5/terminations/", json={"termination_type": "refund", "termination_date": "2026-06-30"})
    client.get.assert_called_once_with("/contracts/5/terminations/8/", params=None)
    client.delete.assert_called_once_with("/contracts/5/terminations/8/")


def test_payment_instructions_reads_the_company_route(client):
    result = runner.invoke(app, ["companies", "payment-instructions", "3", "-o", "json"])

    assert result.exit_code == 0, result.output
    client.get.assert_called_once_with("/companies/3/payment_instructions/", params={"limit": 20, "offset": 0})


def test_open_items_sends_the_company_and_filters(client):
    result = runner.invoke(app, ["withholding-tax", "open-items", "--company", "2", "--tax-agency", "7", "--date-from", "2026-01-01", "-o", "json"])

    assert result.exit_code == 0, result.output
    client.get.assert_called_once_with("/withholding-tax/open-items/", params={"company_id": 2, "tax_agency_id": "7", "date_from": "2026-01-01", "limit": 20, "offset": 0})


def test_open_items_requires_a_company(client):
    result = runner.invoke(app, ["withholding-tax", "open-items"])

    assert result.exit_code == 2
    client.get.assert_not_called()


@pytest.mark.parametrize(("flags", "params"), [([], None), (["--integration-id", "4"], {"integration_id": 4})])
def test_export_jobs_latest_sends_the_integration_only_when_given(flags, params, client):
    client.get.return_value = {"id": 1, "status": "completed"}

    result = runner.invoke(app, ["export-jobs", "latest", *flags, "-o", "json"])

    assert result.exit_code == 0, result.output
    client.get.assert_called_once_with("/export-jobs/latest/", params=params)


def test_bank_match_populate_posts_with_no_body(client):
    result = runner.invoke(app, ["bank-match", "populate", "-o", "json"])

    assert result.exit_code == 0, result.output
    client.post.assert_called_once_with("/bank-match/populate/", json=None)


def test_taxes_calculate_sends_the_file(tmp_path, client):
    body = {"company_id": 1, "items": [{"amount": "100.00"}]}

    result = runner.invoke(app, ["taxes", "calculate", "--file", _json_file(tmp_path, body), "-o", "json"])

    assert result.exit_code == 0, result.output
    client.post.assert_called_once_with("/taxes/calculate/", json=body)
