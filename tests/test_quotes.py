import base64
import json
from unittest.mock import MagicMock, patch

import pytest
from rich.text import Text
from typer.testing import CliRunner

from dualentry_cli import output
from dualentry_cli.client import APIError
from dualentry_cli.main import app

runner = CliRunner()

QUOTE = {
    "id": 45,
    "number": 12,
    "send_status": "approved",
    "customer_name": "Acme Example",
    "company_name": "Example Co",
    "currency_iso_4217_code": "USD",
    "contract_start_date": "2026-01-01",
    "contract_end_type": "after",
    "number_of_months": 12,
    "contract_end_date": "2026-12-31",
    "valid_until": "2025-12-31",
    "sent_at": None,
    "items": [
        {
            "item_name": "Setup",
            "billing_frequency": "one_time",
            "billing_interval": 1,
            "service_start_date": "2026-01-01",
            "service_end_date": "2026-01-01",
            "quantity": "1",
            "rate": "5000",
            "line_tcv": "5000.00",
        },
        {
            "item_name": "Seats",
            "billing_frequency": "monthly",
            "billing_interval": 1,
            "billing_start_date": None,
            "billing_end_date": None,
            "service_start_date": "2026-01-01",
            "service_end_date": "2026-12-31",
            "quantity": "10",
            "rate": "50",
            "line_tcv": "6000.00",
        },
    ],
    "recipients": [
        {"name": "Sam Lee", "side": "company", "signing_order": 2},
        {"name": "Observer", "side": "buyer", "signing_order": None},
        {"name": "Ana Diaz", "side": "buyer", "signing_order": 1},
    ],
    "totals": {
        "one_time": {"total": "5000.00"},
        "recurring": [{"billing_frequency": "monthly", "billing_interval": 1, "total": "500.00"}],
        "mrr": "500.00",
        "arr": "6000.00",
        "first_invoice_amount": "5500.00",
        "tcv": "11000.00",
        "years": [{"year": 1, "total": "11000.00"}],
    },
}


def _invoke(args, client):
    with patch("dualentry_cli.main.get_client", return_value=client):
        return runner.invoke(app, args)


def test_list_passes_quote_filters():
    client = MagicMock()
    client.get.return_value = {"items": [QUOTE], "count": 1}

    result = _invoke(["quotes", "list", "--approval-status", "approved", "--customer", "7", "--valid-until-from", "2026-01-01", "--ordering", "-amount"], client)

    assert result.exit_code == 0, result.output
    client.get.assert_called_once_with(
        "/quotes/",
        params={"approval_status": ["approved"], "customer_id": "7", "valid_until_from": "2026-01-01", "ordering": "-amount", "limit": 20, "offset": 0},
    )
    assert "QT-45" in result.output


def test_quote_list_keeps_ids_amounts_and_approval_visible(monkeypatch):
    monkeypatch.setattr(output.console, "width", 80)
    client = MagicMock()
    quote = QUOTE | {"id": 12345678, "number": 52345, "amount": "1355555.00"}
    client.get.return_value = {"items": [quote], "count": 1}

    result = _invoke(["quotes", "list"], client)

    assert result.exit_code == 0, result.output
    for text in ("QT-12345678", "52345", "$1,355,555.00", "approved"):
        assert text in result.output


def test_truncated_all_resume_hint_repeats_quote_filters():
    client = MagicMock()
    client.paginate.return_value = {"items": [QUOTE], "count": 250000, "next_offset": 100000}

    result = _invoke(["quotes", "list", "--all", "--approval-status", "approved", "--valid-until-from", "2026-01-01", "--ordering", "-amount"], client)

    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[-1].strip() == "dualentry quotes list --all --offset 100000 --ordering -amount --valid-until-from 2026-01-01 --approval-status approved"


def test_get_by_number_shows_totals_and_signing_order():
    client = MagicMock()
    client.get.return_value = QUOTE

    result = _invoke(["quotes", "get", "12"], client)

    assert result.exit_code == 0, result.output
    client.get.assert_called_once_with("/quotes/12/")
    for text in ("APPROVED", "Monthly:", "$500.00", "MRR / ARR", "$11,000.00", "Year 1", "1. Ana Diaz (buyer), 2. Sam Lee (company)"):
        assert text in result.output
    assert "ongoing" not in result.output
    assert "Observer" not in result.output


def test_get_shows_signers_without_numbering_when_they_can_sign_in_any_order():
    client = MagicMock()
    client.get.return_value = QUOTE | {"enforce_signing_order": False}

    result = _invoke(["quotes", "get", "12"], client)

    assert result.exit_code == 0, result.output
    assert "Signers (any order): Ana Diaz (buyer), Sam Lee (company)" in Text.from_ansi(result.output).plain
    assert "Observer" not in result.output


def test_get_ongoing_quote_shows_ongoing_tcv():
    client = MagicMock()
    client.get.return_value = QUOTE | {"contract_end_type": "ongoing", "totals": QUOTE["totals"] | {"tcv": None, "years": []}}

    result = _invoke(["quotes", "get", "12"], client)

    assert result.exit_code == 0, result.output
    assert "Ongoing" in result.output


def test_human_output_preserves_literal_text():
    client = MagicMock()
    client.get.return_value = QUOTE | {"customer_name": "Sales [legacy]", "memo": "Renewal [/2026]"}

    result = _invoke(["quotes", "get", "12"], client)

    assert result.exit_code == 0, result.output
    assert "Sales [legacy]" in result.output
    assert "Renewal [/2026]" in result.output


def test_get_labels_a_ramp_line_without_an_item_name():
    client = MagicMock()
    ramp = QUOTE["items"][1] | {"item_name": None, "ramp_group_id": "c26e760f-6940-4837-82a1-e1e6758c9831"}
    client.get.return_value = QUOTE | {"items": [ramp]}

    result = _invoke(["quotes", "get", "12"], client)

    assert result.exit_code == 0, result.output
    assert "- (ramp)" in result.output


@pytest.mark.parametrize(("command", "reference"), [("get", "QT-45"), ("get-id", "45"), ("get-id", "QT-45")])
def test_get_by_qt_id_resolves_the_number(command, reference):
    client = MagicMock()
    client.get.side_effect = [{"items": [QUOTE], "count": 1}, QUOTE]

    result = _invoke(["quotes", command, reference, "-o", "json"], client)

    assert result.exit_code == 0, result.output
    assert [c.args[0] for c in client.get.call_args_list] == ["/quotes/", "/quotes/12/"]
    assert client.get.call_args_list[0].kwargs["params"] == {"id": 45, "limit": 1}


@pytest.mark.parametrize("items", [[], [{"id": 46, "number": 12}], [{"number": 12}], [{"id": 45}]])
def test_send_stops_when_the_id_lookup_cannot_be_verified(items):
    client = MagicMock()
    client.get.return_value = {"items": items}

    result = _invoke(["quotes", "send", "QT-45"], client)

    assert isinstance(result.exception, APIError)
    assert result.exception.status_code == 404
    client.post.assert_not_called()


def test_get_rejects_other_references():
    result = _invoke(["quotes", "get", "IN-12"], MagicMock())

    assert result.exit_code == 2
    assert "not a quote number" in result.output


def test_invoice_send_rejects_a_quote_id():
    client = MagicMock()
    client.post.return_value = {"success": True}

    result = _invoke(["invoices", "send", "QT-45", "-o", "json"], client)

    assert result.exit_code == 2
    assert "Quote IDs" in Text.from_ansi(result.output).plain
    client.post.assert_not_called()


def test_send_does_not_treat_padded_company_codes_as_ids():
    client = MagicMock()

    result = _invoke(["quotes", "send", "QT-0045"], client)

    assert result.exit_code == 2
    assert "--code" in Text.from_ansi(result.output).plain
    client.get.assert_not_called()
    client.post.assert_not_called()


def test_create_merges_display_options(tmp_path):
    file = tmp_path / "quote.json"
    file.write_text(json.dumps({"company_id": 1}))
    client = MagicMock()
    client.post.return_value = QUOTE

    result = _invoke(["quotes", "create", "-f", str(file), "--display-options", '{"headline_total": "annual", "year_by_year": true}', "-o", "json"], client)

    assert result.exit_code == 0, result.output
    client.post.assert_called_once_with("/quotes/", json={"company_id": 1, "document_headline_total": "annual", "document_year_by_year": True})


def test_display_options_reject_unknown_keys(tmp_path):
    file = tmp_path / "quote.json"
    file.write_text("{}")

    result = _invoke(["quotes", "create", "-f", str(file), "--display-options", '{"colour": "red"}'], MagicMock())

    assert result.exit_code == 2


@pytest.mark.parametrize("content", ["[]", "null", '{"display_options":{"year_by_year":true}}'])
def test_update_rejects_invalid_files_before_lookup(tmp_path, content):
    file = tmp_path / "invalid.json"
    file.write_text(content)
    client = MagicMock()

    result = _invoke(["quotes", "update", "QT-45", "-f", str(file)], client)

    assert result.exit_code == 2
    assert "--file" in Text.from_ansi(result.output).plain
    client.get.assert_not_called()
    client.put.assert_not_called()


def test_patch_patches_only_sent_fields(tmp_path):
    file = tmp_path / "changes.json"
    file.write_text(json.dumps({"memo": "Renewal"}))
    client = MagicMock()
    client.patch.return_value = QUOTE

    result = _invoke(["quotes", "patch", "12", "-f", str(file), "-o", "json"], client)

    assert result.exit_code == 0, result.output
    client.patch.assert_called_once_with("/quotes/12/", json={"memo": "Renewal"})


def test_patch_needs_something_to_send():
    result = _invoke(["quotes", "patch", "12"], MagicMock())

    assert result.exit_code == 2


def test_submit_posts_the_quote():
    client = MagicMock()
    client.patch.return_value = QUOTE | {"send_status": "awaiting_approval"}

    result = _invoke(["quotes", "submit", "12"], client)

    assert result.exit_code == 0, result.output
    client.patch.assert_called_once_with("/quotes/12/", json={"record_status": "posted"})
    assert "AWAITING APPROVAL" in result.output


def test_send_attaches_the_pdf(tmp_path):
    pdf = tmp_path / "quote.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    client = MagicMock()

    result = _invoke(["quotes", "send", "12", "--pdf", str(pdf), "--cc", "cc@example.com"], client)

    assert result.exit_code == 0, result.output
    client.post.assert_called_once_with(
        "/quotes/12/send/",
        json={"cc_emails": ["cc@example.com"], "attach_pdf": True, "pdf_content": base64.b64encode(b"%PDF-1.4").decode()},
    )


def test_send_without_pdf():
    client = MagicMock()

    result = _invoke(["quotes", "send", "12", "--no-pdf"], client)

    assert result.exit_code == 0, result.output
    client.post.assert_called_once_with("/quotes/12/send/", json={"attach_pdf": False})
    assert "queued for sending" in result.output


def test_send_rejects_an_empty_pdf(tmp_path):
    pdf = tmp_path / "empty.pdf"
    pdf.touch()
    client = MagicMock()

    result = _invoke(["quotes", "send", "12", "--pdf", str(pdf)], client)

    assert result.exit_code == 2
    assert "PDF is empty" in result.output
    client.post.assert_not_called()


def test_missing_subscription_is_a_clear_error():
    client = MagicMock()
    client.get.side_effect = APIError(402, "Subscription required for this feature")

    result = _invoke(["quotes", "list"], client)

    assert result.exit_code != 0
    assert isinstance(result.exception, APIError)
    assert result.exception.status_code == 402


def test_template_is_valid_json():
    result = runner.invoke(app, ["quotes", "template"])

    assert result.exit_code == 0
    template = json.loads(result.output)
    assert template["items"][1]["billing_frequency"] == "monthly"
    assert [person["signing_order"] for person in template["recipients"]] == [1, 2]


def test_update_keeps_full_replacement(tmp_path):
    file = tmp_path / "quote.json"
    file.write_text('{"number":12,"memo":"Replacement"}')
    client = MagicMock()
    client.put.return_value = QUOTE

    result = _invoke(["quotes", "update", "12", "--file", str(file), "-o", "json"], client)

    assert result.exit_code == 0, result.output
    client.put.assert_called_once_with("/quotes/12/", json={"number": 12, "memo": "Replacement"})


def test_send_keeps_file_fields_and_json_response(tmp_path):
    file = tmp_path / "send.json"
    file.write_text('{"to_emails":["buyer@example.com"],"cc_emails":[]}')
    client = MagicMock()
    client.post.return_value = {"success": True}

    result = _invoke(["quotes", "send", "12", "--file", str(file), "--subject", "Quote", "-o", "json"], client)

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {"success": True}
    client.post.assert_called_once_with("/quotes/12/send/", json={"to_emails": ["buyer@example.com"], "cc_emails": [], "subject": "Quote"})
