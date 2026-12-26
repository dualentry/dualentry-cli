"""Each declared `list` filter reaches the API, with the value form its kind takes."""

import json
import re
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from dualentry_cli.commands import FilterKind, list_filter, make_resource_app, short_flag
from dualentry_cli.commands.extra_filters import ROUTE_TO_EXTRA_FILTERS
from dualentry_cli.main import app

runner = CliRunner()

WEBHOOK_UUID = "3f2b8c1e-9a4d-4e7f-8b6a-1c2d3e4f5a6b"
ROUTE_ARGV = {
    "contracts/{contract_id}/change-orders": ["contracts", "change-orders", "list", "5"],
    "webhooks/{webhook_uuid}/deliveries": ["webhooks", "deliveries", WEBHOOK_UUID],
    "workflows/actions": ["workflows", "actions"],
    "exchange_rates": ["exchange-rates", "list"],
    "contracts/{contract_id}/milestones": ["contracts", "milestones", "list", "5"],
    "contracts/{contract_id}/terminations": ["contracts", "terminations", "list", "5"],
    "withholding-tax/open-items": ["withholding-tax", "open-items", "--company", "1"],
}
ROUTE_PATH = {
    "contracts/{contract_id}/change-orders": "/contracts/5/change-orders/",
    "contracts/{contract_id}/milestones": "/contracts/5/milestones/",
    "contracts/{contract_id}/terminations": "/contracts/5/terminations/",
    "webhooks/{webhook_uuid}/deliveries": f"/webhooks/{WEBHOOK_UUID}/deliveries/",
}
SAMPLE = {
    FilterKind.TEXT: ("x", "x"),
    FilterKind.IDS: ("3,4", [3, 4]),
    FilterKind.VALUES: ("a", ["a"]),
    FilterKind.BOOL: ("TRUE", "true"),
    FilterKind.TIMESTAMP: ("2026-10-01T00:00:00Z", "2026-10-01T00:00:00Z"),
}


def _plain(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


@pytest.fixture(autouse=True)
def client():
    mock_client = MagicMock()
    mock_client.get.return_value = {"items": [], "count": 0}
    mock_client.post.return_value = {"id": 1}
    with patch("dualentry_cli.main.get_client", return_value=mock_client):
        yield mock_client


@pytest.mark.parametrize(
    ("route", "list_filter_"),
    [(route, f) for route, filters in sorted(ROUTE_TO_EXTRA_FILTERS.items()) for f in filters],
    ids=lambda value: value if isinstance(value, str) else value.flag,
)
def test_each_declared_filter_reaches_the_api(client, route, list_filter_):
    typed, sent = SAMPLE[list_filter_.kind]
    argv = ROUTE_ARGV.get(route, [*route.split("/"), "list"])
    result = runner.invoke(app, [*argv, list_filter_.flag, typed])
    assert result.exit_code == 0, result.output
    (path,) = client.get.call_args.args
    assert path == ROUTE_PATH.get(route, f"/{route}/")
    assert client.get.call_args.kwargs["params"][list_filter_.param] == sent


class TestFilterKinds:
    def test_ids_merge_commas_and_repeats(self, client):
        result = runner.invoke(app, ["invoices", "list", "--number", "1,2", "--number", "3"])
        assert result.exit_code == 0, result.output
        assert client.get.call_args.kwargs["params"]["number"] == [1, 2, 3]

    def test_values_repeat(self, client):
        result = runner.invoke(app, ["invoices", "list", "--transaction-currency", "USD", "--transaction-currency", "EUR"])
        assert result.exit_code == 0, result.output
        assert client.get.call_args.kwargs["params"]["transaction_currency"] == ["USD", "EUR"]

    def test_bool_rejects_other_values(self, client):
        result = runner.invoke(app, ["customers", "list", "--active", "yes"])
        assert result.exit_code == 2
        assert "expected true or false" in _plain(result.output)
        client.get.assert_not_called()

    def test_timestamp_needs_a_timezone(self, client):
        result = runner.invoke(app, ["invoices", "list", "--amount-due-updated-at-gte", "2026-10-01T00:00:00"])
        assert result.exit_code != 0
        client.get.assert_not_called()

    def test_omitted_filters_send_nothing(self, client):
        result = runner.invoke(app, ["invoices", "list"])
        assert result.exit_code == 0, result.output
        client.get.assert_called_once_with("/invoices/", params={"limit": 20, "offset": 0})


def test_workflow_approvers_list_reads_its_route(client):
    result = runner.invoke(app, ["workflows", "approvers", "list"])
    assert result.exit_code == 0, result.output
    client.get.assert_called_once_with("/workflows/approvers/", params={"limit": 20, "offset": 0})


def test_fixed_assets_asset_status_and_record_status_are_separate(client):
    result = runner.invoke(app, ["fixed-assets", "list", "--status", "posted", "--asset-status", "disposed"])
    assert result.exit_code == 0, result.output
    client.get.assert_called_once_with("/fixed-assets/", params={"record_status": "posted", "status": ["disposed"], "limit": 20, "offset": 0})


def test_resume_hint_repeats_declared_filters(client):
    client.paginate.return_value = {"items": [], "count": 200000, "next_offset": 100000}
    result = runner.invoke(app, ["invoices", "list", "--all", "--number", "1,2", "--transaction-currency", "USD", "--transaction-currency", "EUR"])
    assert result.exit_code == 0, result.output
    hint = _plain(result.output)
    assert "--number 1,2" in hint
    assert "--transaction-currency USD --transaction-currency EUR" in hint


def test_webhook_deliveries_resume_hint_keeps_ordering(client):
    client.paginate.return_value = {"items": [], "count": 200000, "next_offset": 100000}
    result = runner.invoke(app, ["webhooks", "deliveries", WEBHOOK_UUID, "--all", "--ordering", "-created_at"])
    assert result.exit_code == 0, result.output
    assert f"dualentry webhooks deliveries {WEBHOOK_UUID} --all --offset 100000 --ordering -created_at" in _plain(result.output)


def test_a_filter_that_reuses_an_option_name_is_rejected():
    with pytest.raises(ValueError, match="declared more than once"):
        make_resource_app("widgets", "widget", "widgets", filters={"company"}, extra_filters=(list_filter("company_id", FilterKind.IDS),))


@pytest.mark.parametrize(
    ("param", "flag"),
    [
        ("record_status", "--status"),
        ("ap_account_id", "--ap-account"),
        ("id", "--id"),
        ("is_active", "--active"),
        ("is_1099_eligible", "--is-1099-eligible"),
        ("transaction_currency", "--transaction-currency"),
    ],
)
def test_short_flag(param, flag):
    assert short_flag(param) == flag


class TestApplyDefaultClassifications:
    @pytest.fixture
    def body(self, tmp_path):
        f = tmp_path / "body.json"
        f.write_text(json.dumps({"items": []}))
        return f

    @pytest.mark.parametrize(
        "path", ["invoices", "bills", "journal-entries", "recurring/invoices", "contracts", "statistical-journals", "quotes", "inventory-receipts", "withholding-tax-remittances"]
    )
    def test_false_is_sent(self, client, body, path):
        result = runner.invoke(app, [*path.split("/"), "create", "--file", str(body), "--apply-default-classifications", "false"])
        assert result.exit_code == 0, result.output
        client.post.assert_called_once_with(f"/{path}/", json={"items": []}, params={"apply_default_classifications": "false"})

    def test_omitted_sends_no_query_parameter(self, client, body):
        result = runner.invoke(app, ["invoices", "create", "--file", str(body)])
        assert result.exit_code == 0, result.output
        client.post.assert_called_once_with("/invoices/", json={"items": []})

    def test_resources_without_the_parameter_reject_it(self, client, body):
        result = runner.invoke(app, ["customers", "create", "--file", str(body), "--apply-default-classifications", "false"])
        assert result.exit_code == 2
        client.post.assert_not_called()


@pytest.mark.parametrize(
    ("dates", "expected"),
    [
        (["--effective-date", "2026-01-15"], {"effective_date": "2026-01-15"}),
        (["--start-date", "2026-01-01", "--end-date", "2026-01-31"], {"start_date": "2026-01-01", "end_date": "2026-01-31"}),
    ],
)
def test_exchange_rate_date_and_currency_filters(client, dates, expected):
    result = runner.invoke(
        app,
        [
            "exchange-rates",
            "list",
            "--base-currency",
            "USD",
            "--transaction-currency",
            "EUR",
            "--transaction-currency",
            "GBP",
            *dates,
        ],
    )
    assert result.exit_code == 0, result.output
    params = client.get.call_args.kwargs["params"]
    assert params["base_currency"] == "USD"
    assert params["transaction_currency"] == ["EUR", "GBP"]
    assert {key: params[key] for key in expected} == expected
