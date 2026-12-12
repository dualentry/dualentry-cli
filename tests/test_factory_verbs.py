"""PATCH, DELETE, sub-resource and action commands beyond the factory's list/get/create/update."""

import base64
import json
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from dualentry_cli.main import app

runner = CliRunner()


@pytest.fixture(autouse=True)
def mock_get_client():
    mock_client = MagicMock()
    with patch("dualentry_cli.main.get_client", return_value=mock_client):
        yield mock_client


@pytest.fixture
def body_file(tmp_path):
    f = tmp_path / "body.json"
    f.write_text(json.dumps({"memo": "changed"}))
    return f


class TestPatch:
    @pytest.mark.parametrize(
        ("resource", "arg", "path"),
        [
            ("invoices", "IN-42", "/invoices/42/"),
            ("bills", "7", "/bills/7/"),
            ("vendor-payments", "3", "/vendor-payments/3/"),
            ("customers", "11", "/customers/11/"),
            ("contracts", "5", "/contracts/5/"),
            ("fixed-assets", "9", "/fixed-assets/9/"),
        ],
    )
    def test_sends_only_the_file_fields(self, mock_get_client, body_file, resource, arg, path):
        mock_get_client.patch.return_value = {"id": 1}
        result = runner.invoke(app, [resource, "patch", arg, "--file", str(body_file), "-o", "json"])
        assert result.exit_code == 0, result.output
        mock_get_client.patch.assert_called_once_with(path, json={"memo": "changed"})

    def test_not_offered_where_the_api_has_no_patch(self, body_file):
        result = runner.invoke(app, ["sales-orders", "patch", "1", "--file", str(body_file)])
        assert result.exit_code != 0


class TestDelete:
    @pytest.mark.parametrize(
        ("resource", "arg", "path", "message"),
        [
            ("customers", "11", "/customers/11/", "Customer 11 deleted."),
            ("vendors", "12", "/vendors/12/", "Vendor 12 deleted."),
            ("classifications", "4", "/classifications/4/", "Classification 4 deleted."),
            ("items", "8", "/items/8/", "Item 8 archived."),
            ("fixed-assets", "9", "/fixed-assets/9/", "Fixed Asset 9 archived."),
            ("paper-checks", "77", "/paper-checks/77/", "Paper Check 77 archived."),
        ],
    )
    def test_calls_delete_route(self, mock_get_client, resource, arg, path, message):
        result = runner.invoke(app, [resource, "delete", arg])
        assert result.exit_code == 0, result.output
        mock_get_client.delete.assert_called_once_with(path)
        assert message in result.output


class TestAccountsCreate:
    def test_posts_file(self, mock_get_client, tmp_path):
        f = tmp_path / "account.json"
        f.write_text(json.dumps({"name": "Petty cash", "number": 1010, "account_type": "bank"}))
        mock_get_client.post.return_value = {"number": 1010, "name": "Petty cash"}
        result = runner.invoke(app, ["accounts", "create", "--file", str(f), "-o", "json"])
        assert result.exit_code == 0, result.output
        mock_get_client.post.assert_called_once_with("/accounts/", json={"name": "Petty cash", "number": 1010, "account_type": "bank"})


class TestContracts:
    def test_usage_list_prints_bare_list_as_json(self, mock_get_client):
        mock_get_client.get.return_value = [{"id": 1, "quantity": "3"}]
        result = runner.invoke(app, ["contracts", "usage", "list", "5", "-o", "json"])
        assert result.exit_code == 0, result.output
        mock_get_client.get.assert_called_once_with("/contracts/5/usage/", params={})
        assert json.loads(result.output) == [{"id": 1, "quantity": "3"}]

    def test_usage_list_human_renders_a_table(self, mock_get_client):
        mock_get_client.get.return_value = [{"id": 1, "quantity": "3"}]
        result = runner.invoke(app, ["contracts", "usage", "list", "5"])
        assert result.exit_code == 0, result.output
        assert "Showing 1 of 1" in result.output

    def test_usage_upsert(self, mock_get_client, tmp_path):
        f = tmp_path / "usage.json"
        f.write_text(json.dumps({"items": [{"obligation_id": 2, "usage_date": "2026-11-30", "quantity": "10"}]}))
        mock_get_client.post.return_value = []
        result = runner.invoke(app, ["contracts", "usage", "upsert", "5", "--file", str(f), "-o", "json"])
        assert result.exit_code == 0, result.output
        mock_get_client.post.assert_called_once_with("/contracts/5/usage/bulk-upsert/", json={"items": [{"obligation_id": 2, "usage_date": "2026-11-30", "quantity": "10"}]})

    def test_change_orders_list(self, mock_get_client):
        mock_get_client.get.return_value = {"items": [], "count": 0}
        result = runner.invoke(app, ["contracts", "change-orders", "list", "5", "--status", "posted"])
        assert result.exit_code == 0, result.output
        mock_get_client.get.assert_called_once_with("/contracts/5/change-orders/", params={"record_status": "posted", "limit": 20, "offset": 0})

    def test_change_orders_get_create_update(self, mock_get_client, body_file):
        mock_get_client.get.return_value = {"id": 3}
        mock_get_client.post.return_value = {"id": 3}
        mock_get_client.put.return_value = {"id": 3}
        assert runner.invoke(app, ["contracts", "change-orders", "get", "5", "3", "-o", "json"]).exit_code == 0
        assert runner.invoke(app, ["contracts", "change-orders", "create", "5", "--file", str(body_file), "-o", "json"]).exit_code == 0
        assert runner.invoke(app, ["contracts", "change-orders", "update", "5", "3", "--file", str(body_file), "-o", "json"]).exit_code == 0
        mock_get_client.get.assert_called_once_with("/contracts/5/change-orders/3/", params=None)
        mock_get_client.post.assert_called_once_with("/contracts/5/change-orders/", json={"memo": "changed"})
        mock_get_client.put.assert_called_once_with("/contracts/5/change-orders/3/", json={"memo": "changed"})


class TestWorkflows:
    def test_execution_states_list_maps_status_param(self, mock_get_client):
        mock_get_client.get.return_value = {"items": [], "count": 0}
        result = runner.invoke(app, ["workflows", "execution-states", "list", "--workflow", "2", "--status", "pending"])
        assert result.exit_code == 0, result.output
        mock_get_client.get.assert_called_once_with("/workflows/execution-states/", params={"status": "pending", "workflow_id": 2, "limit": 20, "offset": 0})

    @pytest.mark.parametrize(
        ("args", "path", "params"),
        [
            (["execution-states", "get", "4"], "/workflows/execution-states/4/", None),
            (["execution-states", "actions", "4"], "/workflows/execution-states/4/actions/", None),
            (["roles"], "/workflows/roles/", None),
            (["versions", "2"], "/workflows/2/versions/", None),
            (["versions", "2", "--include-snapshot"], "/workflows/2/versions/", {"include_snapshot": "true"}),
        ],
    )
    def test_read_commands(self, mock_get_client, args, path, params):
        mock_get_client.get.return_value = []
        result = runner.invoke(app, ["workflows", *args, "-o", "json"])
        assert result.exit_code == 0, result.output
        mock_get_client.get.assert_called_once_with(path, params=params)

    def test_actions_list(self, mock_get_client):
        mock_get_client.get.return_value = {"items": [], "count": 0}
        result = runner.invoke(app, ["workflows", "actions", "--action-type", "approved"])
        assert result.exit_code == 0, result.output
        mock_get_client.get.assert_called_once_with("/workflows/actions/", params={"action_type": "approved", "limit": 20, "offset": 0})


class TestPaperChecks:
    def test_print_now_saves_pdf_and_hides_it(self, mock_get_client, tmp_path):
        pdf = tmp_path / "check.pdf"
        mock_get_client.post.return_value = {"paper_check": {"id": 5, "check_number": 1001}, "pdf_content": base64.b64encode(b"%PDF-1.4").decode()}
        result = runner.invoke(app, ["paper-checks", "print-now", "--transaction-id", "12", "--pdf", str(pdf)])
        assert result.exit_code == 0, result.output
        mock_get_client.post.assert_called_once_with("/paper-checks/print-now/", json={"transaction_id": 12})
        assert pdf.read_bytes() == b"%PDF-1.4"
        assert "JVBER" not in result.output

    def test_print_later(self, mock_get_client):
        mock_get_client.post.return_value = [{"id": 5}, {"id": 6}]
        result = runner.invoke(app, ["paper-checks", "print-later", "--transaction-id", "12,13"])
        assert result.exit_code == 0, result.output
        mock_get_client.post.assert_called_once_with("/paper-checks/print-later/", json={"transaction_ids": [12, 13]})

    def test_print_batch(self, mock_get_client):
        mock_get_client.put.return_value = {"printed_checks": [{"id": 5}], "pdf_content": "", "total_printed": 1}
        result = runner.invoke(app, ["paper-checks", "print-batch", "--check-id", "5", "--first-check-number", "1001"])
        assert result.exit_code == 0, result.output
        mock_get_client.put.assert_called_once_with("/paper-checks/print-batch/", json={"paper_check_ids": [5], "first_check_number": 1001})

    def test_print_later_requires_ids(self, mock_get_client):
        result = runner.invoke(app, ["paper-checks", "print-later"])
        assert result.exit_code != 0
        mock_get_client.post.assert_not_called()


class TestInbox:
    def test_transactions_list(self, mock_get_client):
        mock_get_client.get.return_value = {"items": [], "count": 0}
        result = runner.invoke(app, ["inbox", "transactions", "list", "--transaction-type", "bill"])
        assert result.exit_code == 0, result.output
        mock_get_client.get.assert_called_once_with("/inbox/transactions/", params={"transaction_type": "bill", "limit": 20, "offset": 0})

    def test_records_get_sends_record_type(self, mock_get_client):
        mock_get_client.get.return_value = {"record_id": 3}
        result = runner.invoke(app, ["inbox", "records", "get", "3", "--record-type", "vendor", "-o", "json"])
        assert result.exit_code == 0, result.output
        mock_get_client.get.assert_called_once_with("/inbox/records/3/", params={"record_type": "vendor"})


class TestFixedAssetSchedule:
    def test_schedule(self, mock_get_client):
        mock_get_client.get.return_value = []
        result = runner.invoke(app, ["fixed-assets", "schedule", "9", "2", "--from-date", "2026-01-01", "-o", "json"])
        assert result.exit_code == 0, result.output
        mock_get_client.get.assert_called_once_with("/fixed-assets/9/schedules/2/schedule/", params={"from_date": "2026-01-01"})
