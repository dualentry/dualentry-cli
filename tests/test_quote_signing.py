import json
from uuid import uuid4

import httpx
import pytest
from typer.testing import CliRunner

from dualentry_cli.client import APIError, DualEntryClient
from dualentry_cli.main import app

API = "https://api.example.com"
QUOTE = f"{API}/public/v2/quotes/12"
DOWNLOAD = "https://files.example.com/report.pdf?version=47"
runner = CliRunner()


@pytest.fixture(autouse=True)
def client(monkeypatch):
    with DualEntryClient(api_url=API, api_key=str(uuid4())) as api:
        monkeypatch.setattr("dualentry_cli.main.get_client", lambda: api)
        yield api


@pytest.mark.parametrize(
    ("command", "response", "heading"),
    [
        ("signing", {"signing_status": "none", "signers": [], "signatures": [], "signed_pdf_ready": False}, "No current signing request"),
        ("sent-pdfs", [{"id": 47, "sent_at": "2026-01-15T01:23:45Z", "file_name": "quote.pdf", "size": 200}], "quote.pdf"),
    ],
)
def test_read_as_table_or_raw_json(respx_mock, command, response, heading):
    respx_mock.get(f"{API}/public/v2/quotes/", params={"id": 45, "limit": 1}).respond(json={"items": [{"id": 45, "number": 12}]})
    respx_mock.get(f"{QUOTE}/{command.replace('-', '_')}/").respond(json=response)
    human = runner.invoke(app, ["quotes", command, "QT-45"])
    assert human.exit_code == 0, human.output
    assert heading in human.output
    machine = runner.invoke(app, ["quotes", command, "12", "-o", "json"])
    assert machine.exit_code == 0, machine.output
    assert json.loads(machine.stdout) == response


@pytest.mark.parametrize(("args", "path"), [(["sent-pdf", "QT-45", "47"], "sent_pdfs/47"), (["signed-pdf", "QT-45"], "signed_pdf")])
def test_download_writes_exact_pdf_to_requested_path(respx_mock, tmp_path, args, path):
    respx_mock.get(f"{API}/public/v2/quotes/", params={"id": 45, "limit": 1}).respond(json={"items": [{"id": 45, "number": 12}]})
    metadata = respx_mock.get(f"{QUOTE}/{path}/").respond(json={"url": DOWNLOAD, "file_name": "remote.pdf"})
    pdf = b"%PDF-1.7\n" + bytes(range(256)) * 400
    download = respx_mock.get(DOWNLOAD).respond(content=pdf)
    destination = tmp_path / "saved.pdf"
    result = runner.invoke(app, ["quotes", *args, "--output", str(destination)])
    assert result.exit_code == 0, result.output
    assert destination.read_bytes() == pdf
    assert list(tmp_path.iterdir()) == [destination]
    assert "X-API-KEY" in metadata.calls.last.request.headers
    assert "X-API-KEY" not in download.calls.last.request.headers
    assert "Authorization" not in download.calls.last.request.headers
    assert not result.stdout
    assert DOWNLOAD not in result.output


@pytest.mark.parametrize("failure", ["expired", "redirect", "invalid-content", "interrupted", "missing-link", "insecure-link"])
def test_failed_download_leaves_existing_file_intact(respx_mock, tmp_path, failure):
    destination = tmp_path / "existing.pdf"
    destination.write_bytes(b"existing")
    link = {"missing-link": None, "insecure-link": "http://files.example.com/quote.pdf"}.get(failure, DOWNLOAD)
    respx_mock.get(f"{QUOTE}/signed_pdf/").respond(json={"url": link})
    if failure == "expired":
        respx_mock.get(DOWNLOAD).respond(403)
    elif failure == "redirect":
        respx_mock.get(DOWNLOAD).respond(302, headers={"Location": "https://other.example.com/"})
    elif failure == "invalid-content":
        respx_mock.get(DOWNLOAD).respond(content=b"<html>Unavailable</html>")
    elif failure == "interrupted":

        def interrupted():
            yield b"%PDF-" + bytes(70000)
            raise httpx.ReadError("Interrupted")

        respx_mock.get(DOWNLOAD).mock(return_value=httpx.Response(200, content=interrupted()))
    result = runner.invoke(app, ["quotes", "signed-pdf", "12", "-o", str(destination)])
    assert result.exit_code == 1, result.output
    assert "Could not download" in result.stderr
    assert "files.example.com" not in result.output
    assert destination.read_bytes() == b"existing"
    assert list(tmp_path.iterdir()) == [destination]


@pytest.mark.parametrize(("args", "hint"), [(["sent-pdf", "12", "47"], "sent-pdfs"), (["signed-pdf", "12"], "signing")])
def test_unavailable_pdf_explains_how_to_check(respx_mock, tmp_path, args, hint):
    respx_mock.get().respond(404)
    result = runner.invoke(app, ["quotes", *args, "-o", str(tmp_path / "missing.pdf")])
    assert isinstance(result.exception, APIError)
    assert result.exception.status_code == 404
    assert hint in result.exception.detail
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "args", [["sent-pdf", "12", "0", "-o", "file.pdf"], ["signed-pdf", "12"], ["resend-link", "12", "--to", "other@example.com"], ["resend-link", "QT-000012"]]
)
def test_rejects_invalid_requests_before_contacting_api(respx_mock, args):
    result = runner.invoke(app, ["quotes", *args])
    assert result.exit_code == 2, result.output
    assert not respx_mock.calls


def test_resend_only_targets_existing_signers(respx_mock):
    respx_mock.get(f"{API}/public/v2/quotes/", params={"id": 45, "limit": 1}).respond(json={"items": [{"id": 45, "number": 12}]})
    action = respx_mock.post(f"{QUOTE}/signing/resend/").respond(json={"success": True})
    result = runner.invoke(app, ["quotes", "resend-link", "QT-45", "-o", "json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {"success": True}
    assert action.call_count == 1
    request = action.calls.last.request
    assert not request.content
    assert request.headers["Idempotency-Key"]


@pytest.mark.parametrize(("status", "message"), [(402, "CPQ subscription"), (403, "quote permissions"), (422, "quote_not_out_for_signature"), (429, "Retry after 20s")])
def test_resend_reports_api_refusals(respx_mock, status, message):
    respx_mock.post(f"{QUOTE}/signing/resend/").respond(status, json={"error_code": "quote_not_out_for_signature"}, headers={"Retry-After": "20"})
    result = runner.invoke(app, ["quotes", "resend-link", "12"])
    assert isinstance(result.exception, APIError)
    assert result.exception.status_code == status
    assert message in result.exception.detail
    assert "queued" not in result.output.lower()
