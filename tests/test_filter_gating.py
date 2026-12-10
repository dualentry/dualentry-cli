"""Each resource may only offer the filter flags its /public/v2 list endpoint declares."""

import re
from unittest.mock import MagicMock, patch

import pytest
import typer.main
from typer.testing import CliRunner

from dualentry_cli.main import app

runner = CliRunner()

UPDATED = {"updated-after", "updated-before"}
SYNC = {"ordering"} | UPDATED
TXN = {"search", "status", "start-date", "end-date", "company"} | SYNC
TXN_CUSTOMER = TXN | {"customer"}
TXN_VENDOR = TXN | {"vendor"}
TXN_ALL_PARTIES = TXN | {"customer", "vendor"}

EXPECTED_FILTERS = {
    "invoices": TXN_CUSTOMER,
    "bills": TXN_VENDOR,
    "sales-orders": TXN_CUSTOMER,
    "customer-payments": TXN_CUSTOMER,
    "customer-credits": TXN_CUSTOMER,
    "customer-prepayments": TXN_CUSTOMER,
    "customer-prepayment-applications": TXN_CUSTOMER,
    "customer-deposits": TXN_CUSTOMER,
    "customer-refunds": TXN_CUSTOMER,
    "cash-sales": TXN_CUSTOMER,
    "purchase-orders": TXN_VENDOR,
    "vendor-payments": TXN_VENDOR,
    "vendor-credits": TXN_VENDOR,
    "vendor-prepayments": TXN_VENDOR,
    "vendor-prepayment-applications": TXN_VENDOR,
    "vendor-refunds": TXN_VENDOR,
    "direct-expenses": TXN_VENDOR,
    "journal-entries": TXN_ALL_PARTIES | {"adjusting-entry"},
    "bank-transfers": TXN,
    "fixed-assets": {"search", "status", "company", "customer", "vendor"} | SYNC,
    "depreciation-books": UPDATED,
    "customers": {"search", "status", "company"} | SYNC,
    "vendors": TXN,
    "items": {"search", "status"} | SYNC,
    "companies": {"search"} | SYNC,
    "classifications": {"search"} | SYNC,
    "custom-fields": {"search", "company"} | SYNC,
    "product-tax-codes": {"search"} | SYNC,
    "vat-rates": set(),
    "recurring/invoices": {"search", "status", "company"} | SYNC,
    "recurring/bills": {"search", "status", "company"} | SYNC,
    "recurring/journal-entries": {"search", "status", "company"} | SYNC,
    "contracts": TXN_CUSTOMER,
    "budgets": {"search", "status", "company", "ordering"},
    "workflows": {"search", "company", "ordering"},
    "intercompany-journal-entries": TXN,
    "paper-checks": TXN_ALL_PARTIES - UPDATED,
    "inbox": {"search"},
}

FILTER_FLAGS = {"search", "status", "start-date", "end-date", "company", "customer", "vendor", "adjusting-entry", "ordering", "updated-after", "updated-before"}


def _plain(text: str) -> str:
    """Strip the ANSI styling rich injects mid-token, so `--start-date` is greppable."""
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


@pytest.fixture(autouse=True)
def mock_get_client():
    mock_client = MagicMock()
    mock_client.get.return_value = {"items": [], "count": 0}
    with patch("dualentry_cli.main.get_client", return_value=mock_client):
        yield mock_client


def _offered_filters(path: str) -> set[str]:
    """Filter flags the `list` command of a resource actually exposes."""
    cmd = typer.main.get_command(app)
    for part in path.split("/"):
        cmd = cmd.commands[part]
    list_cmd = cmd.commands["list"]
    return {opt[2:] for p in list_cmd.params for opt in p.opts if opt.startswith("--") and opt[2:] in FILTER_FLAGS}


@pytest.mark.parametrize("path", sorted(EXPECTED_FILTERS))
def test_offers_only_supported_filters(path):
    assert _offered_filters(path) == EXPECTED_FILTERS[path]


class TestUnsupportedFlagsRejected:
    @pytest.mark.parametrize(
        ("path", "flag"),
        [
            ("customers", "--start-date"),
            ("customers", "--end-date"),
            ("items", "--start-date"),
            ("items", "--end-date"),
            ("companies", "--start-date"),
            ("companies", "--status"),
            ("budgets", "--start-date"),
            ("budgets", "--end-date"),
            ("depreciation-books", "--search"),
            ("classifications", "--status"),
            ("workflows", "--end-date"),
            ("inbox", "--status"),
            ("vat-rates", "--ordering"),
            ("vat-rates", "--updated-after"),
            ("budgets", "--updated-after"),
            ("paper-checks", "--updated-before"),
            ("depreciation-books", "--ordering"),
        ],
    )
    def test_exits_non_zero_naming_flag_and_resource(self, path, flag, mock_get_client):
        result = runner.invoke(app, [path, "list", flag, "2025-01-01"])
        assert result.exit_code != 0
        output = _plain(result.output)
        assert f"does not support {flag}" in output
        assert f"dualentry {path.replace('/', ' ')} list" in output
        mock_get_client.get.assert_not_called()

    @pytest.mark.parametrize(("path", "alias"), [("companies", "-c"), ("depreciation-books", "-s"), ("items", "-c")])
    def test_short_aliases_are_gated_too(self, path, alias, mock_get_client):
        result = runner.invoke(app, [path, "list", alias, "x"])
        assert result.exit_code != 0
        assert f"does not support {alias}" in _plain(result.output)
        mock_get_client.get.assert_not_called()

    def test_recurring_status_sends_record_status(self, mock_get_client):
        result = runner.invoke(app, ["recurring", "invoices", "list", "--status", "posted"])
        assert result.exit_code == 0, result.output
        mock_get_client.get.assert_called_once_with("/recurring/invoices/", params={"record_status": "posted", "limit": 20, "offset": 0})


class TestSupportedFiltersStillForwarded:
    def test_customers_status_is_sent(self, mock_get_client):
        result = runner.invoke(app, ["customers", "list", "--status", "posted"])
        assert result.exit_code == 0
        mock_get_client.get.assert_called_once_with("/customers/", params={"record_status": "posted", "limit": 20, "offset": 0})

    def test_items_search_is_sent(self, mock_get_client):
        result = runner.invoke(app, ["items", "list", "--search", "widget"])
        assert result.exit_code == 0
        mock_get_client.get.assert_called_once_with("/items/", params={"search": "widget", "limit": 20, "offset": 0})

    def test_invoices_accept_the_full_generic_set(self, mock_get_client):
        result = runner.invoke(
            app,
            ["invoices", "list", "--search", "acme", "--status", "posted", "--start-date", "2025-01-01", "--end-date", "2025-12-31"],
        )
        assert result.exit_code == 0
        mock_get_client.get.assert_called_once_with(
            "/invoices/",
            params={
                "search": "acme",
                "record_status": "posted",
                "start_date": "2025-01-01",
                "end_date": "2025-12-31",
                "limit": 20,
                "offset": 0,
            },
        )

    def test_customers_company_filter_is_now_offered(self, mock_get_client):
        result = runner.invoke(app, ["customers", "list", "--company", "7"])
        assert result.exit_code == 0
        mock_get_client.get.assert_called_once_with("/customers/", params={"company_id": "7", "limit": 20, "offset": 0})


class TestStatusParamName:
    def test_contracts_status_maps_to_status_not_record_status(self, mock_get_client):
        result = runner.invoke(app, ["contracts", "list", "--status", "active"])
        assert result.exit_code == 0
        mock_get_client.get.assert_called_once_with("/contracts/", params={"status": "active", "limit": 20, "offset": 0})

    def test_fixed_assets_status_stays_record_status(self, mock_get_client):
        result = runner.invoke(app, ["fixed-assets", "list", "--status", "posted"])
        assert result.exit_code == 0
        mock_get_client.get.assert_called_once_with("/fixed-assets/", params={"record_status": "posted", "limit": 20, "offset": 0})


class TestFactoryGuards:
    def test_unknown_filter_flag_is_rejected_at_registration(self):
        from dualentry_cli.commands import make_resource_app

        with pytest.raises(ValueError, match="unknown filter flags"):
            make_resource_app("widgets", "widget", "widgets", filters={"nonsense"})

    def test_filters_argument_is_required(self):
        from dualentry_cli.commands import make_resource_app

        with pytest.raises(TypeError):
            make_resource_app("widgets", "widget", "widgets")


class TestAdjustingEntryFilter:
    @pytest.mark.parametrize(("value", "sent"), [("true", "true"), ("false", "false"), ("TRUE", "true"), ("False", "false")])
    def test_value_maps_to_is_adjusting_entry(self, mock_get_client, value, sent):
        result = runner.invoke(app, ["journal-entries", "list", "--adjusting-entry", value])
        assert result.exit_code == 0, result.output
        mock_get_client.get.assert_called_once_with("/journal-entries/", params={"is_adjusting_entry": sent, "limit": 20, "offset": 0})

    def test_omitted_sends_no_filter(self, mock_get_client):
        result = runner.invoke(app, ["journal-entries", "list"])
        assert result.exit_code == 0, result.output
        mock_get_client.get.assert_called_once_with("/journal-entries/", params={"limit": 20, "offset": 0})

    def test_other_values_are_a_usage_error(self, mock_get_client):
        result = runner.invoke(app, ["journal-entries", "list", "--adjusting-entry", "yes"])
        assert result.exit_code == 2
        assert "expected true or false" in _plain(result.output)
        mock_get_client.get.assert_not_called()

    @pytest.mark.parametrize("path", ["invoices", "intercompany-journal-entries", "recurring/journal-entries"])
    def test_other_resources_reject_it(self, mock_get_client, path):
        result = runner.invoke(app, [*path.split("/"), "list", "--adjusting-entry", "true"])
        assert result.exit_code != 0
        assert "does not support --adjusting-entry" in _plain(result.output)
        mock_get_client.get.assert_not_called()

    def test_help_lists_the_flag(self):
        result = runner.invoke(app, ["journal-entries", "list", "--help"])
        assert result.exit_code == 0
        assert "--adjusting-entry" in _plain(result.output)

    def test_all_resume_hint_keeps_the_filter(self):
        from dualentry_cli.commands import _resume_all_command

        cmd = _resume_all_command("journal-entries", 100000, {"is_adjusting_entry": "true"})
        assert cmd == "dualentry journal-entries list --all --offset 100000 --adjusting-entry true"


class TestSyncFilters:
    def test_ordering_and_updated_range_are_sent(self, mock_get_client):
        result = runner.invoke(
            app,
            ["invoices", "list", "--ordering", "-updated_at", "--updated-after", "2026-10-01T00:00:00Z", "--updated-before", "2026-11-01T00:00:00+02:00"],
        )
        assert result.exit_code == 0, result.output
        mock_get_client.get.assert_called_once_with(
            "/invoices/",
            params={"ordering": "-updated_at", "updated_after": "2026-10-01T00:00:00Z", "updated_before": "2026-11-01T00:00:00+02:00", "limit": 20, "offset": 0},
        )

    @pytest.mark.parametrize("value", ["2026-10-01T00:00:00", "yesterday"])
    def test_naive_or_malformed_timestamp_is_rejected(self, mock_get_client, value):
        result = runner.invoke(app, ["bills", "list", "--updated-after", value])
        assert result.exit_code != 0
        mock_get_client.get.assert_not_called()

    def test_accounts_accept_sync_filters(self, mock_get_client):
        result = runner.invoke(app, ["accounts", "list", "--ordering", "number", "--updated-after", "2026-10-01T00:00:00Z"])
        assert result.exit_code == 0, result.output
        mock_get_client.get.assert_called_once_with("/accounts/", params={"ordering": "number", "updated_after": "2026-10-01T00:00:00Z", "limit": 20, "offset": 0})

    def test_resume_hint_repeats_sync_filters(self, mock_get_client):
        mock_get_client.paginate.return_value = {"items": [], "count": 200000, "next_offset": 100000}
        result = runner.invoke(app, ["invoices", "list", "--all", "--ordering", "id", "--updated-after", "2026-10-01T00:00:00Z"])
        assert result.exit_code == 0, result.output
        output = _plain(result.output)
        assert "--ordering id" in output
        assert "--updated-after 2026-10-01T00:00:00Z" in output
