"""Human output of `<resource> lines <number>`: one table whose columns follow the fields each line shape has."""

import pytest

from dualentry_cli import output
from dualentry_cli.output import format_output


@pytest.fixture(autouse=True)
def wide_console(monkeypatch):
    monkeypatch.setattr(output.console, "width", 200)


def _cells(line: str) -> list[str]:
    border = "┃" if line.startswith("┃") else "│"
    return [cell.strip() for cell in line.strip(border).split(border)]


def _render(capsys, items: list[dict]) -> tuple[list[str], list[list[str]]]:
    format_output({"items": items, "count": len(items)}, resource="line")
    lines = capsys.readouterr().out.splitlines()
    headers = next(line for line in lines if line.startswith("┃"))
    return _cells(headers), [_cells(line) for line in lines if line.startswith("│")]


def test_item_lines_show_description_quantity_rate_and_amount_numbered_from_one(capsys):
    items = [
        {"position": 0, "memo": "Consulting", "item_id": 42, "account_id": 13, "quantity": "2.000000", "rate": "150.00", "amount": "300.00", "uom_id": None, "hsn_sac_code": None},
    ]

    headers, rows = _render(capsys, items)

    assert headers == ["#", "Description", "Item", "Account", "Quantity", "Rate", "Amount"]
    assert rows == [["1", "Consulting", "42", "13", "2", "150.00", "300.00"]]


def test_journal_lines_leave_the_zero_side_blank(capsys):
    items = [
        {"position": 0, "account_number": "602020", "memo": "Rent", "debit": "100.00", "credit": "0.00", "is_billable": False, "billable_customer_id": None},
        {"position": 1, "account_number": "100100", "memo": "Rent", "debit": "0.00", "credit": "100.00", "is_billable": False, "billable_customer_id": None},
    ]

    headers, rows = _render(capsys, items)

    assert headers == ["#", "Description", "Account", "Debit", "Credit"]
    assert rows == [["1", "Rent", "602020", "100.00", ""], ["2", "Rent", "100100", "", "100.00"]]


def test_applied_lines_name_the_document_they_apply_to(capsys):
    items = [
        {"position": 0, "invoice_number": 318, "customer_credit_number": None, "account_id": 7, "description": None, "amount": "250.00"},
        {"position": 1, "invoice_number": None, "customer_credit_number": 12, "account_id": 7, "description": None, "amount": "-50.00"},
    ]

    headers, rows = _render(capsys, items)

    assert headers == ["#", "Account", "Applied to", "Amount"]
    assert [row[2] for row in rows] == ["Invoice 318", "Customer credit 12"]


def test_statistical_lines_show_account_number_and_name_and_value(capsys):
    items = [{"position": 0, "account_id": 9, "account_number": "9001", "account_name": "Headcount", "memo": "", "value": "12.50"}]

    headers, rows = _render(capsys, items)

    assert headers == ["#", "Account", "Value"]
    assert rows == [["1", "9001 Headcount", "12.50"]]


def test_inventory_receipt_lines_show_the_location(capsys):
    items = [{"position": 0, "item_id": 5, "location_id": 2, "location_name": "Main warehouse", "quantity": "10", "rate": "4.00", "amount": "40.00", "memo": None}]

    headers, rows = _render(capsys, items)

    assert headers == ["#", "Item", "Location", "Quantity", "Rate", "Amount"]
    assert rows[0][2] == "Main warehouse"


def test_column_with_a_value_in_one_row_shows_for_every_row(capsys):
    items = [
        {"position": 0, "item_id": 5, "memo": None, "quantity": "1", "rate": "10.00", "amount": "10.00"},
        {"position": 1, "item_id": 6, "memo": "Setup fee", "quantity": "1", "rate": "25.00", "amount": "25.00"},
    ]

    headers, rows = _render(capsys, items)

    assert "Description" in headers
    assert [row[headers.index("Description")] for row in rows] == ["", "Setup fee"]


def test_json_output_keeps_every_line_field(capsys):
    item = {"position": 0, "item_id": 5, "uom_id": None, "hsn_sac_code": None, "amount": "10.00"}

    format_output({"items": [item], "count": 1}, resource="line", fmt="json")

    assert '"hsn_sac_code": null' in capsys.readouterr().out
