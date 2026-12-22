from dualentry_cli import output

TIME = "2026-01-10T15:03:09Z"
EMPTY = {"signing_status": "none", "signed_count": 0, "signer_count": 0, "signers": [], "signatures": [], "signed_pdf_ready": False}
SIGNER = {"name": "Ana [buyer]", "email": "buyer@example.com", "signing_order": 1, "side": "buyer", "state": "signed", "state_at": TIME}
SIGNATURE = {"signing_round_id": 711, "signer_name": SIGNER["name"], "signer_email": SIGNER["email"], "kind": "drawn", "signed_at": TIME, "is_void": False}


def test_signing_distinguishes_progress_from_earlier_void_signatures(capsys, monkeypatch):
    monkeypatch.setattr(output.console, "width", 80)
    next_signer = SIGNER | {"name": "Sam Lee", "email": "sam@example.com", "signing_order": 2, "state": "sent", "side": "company"}
    earlier = SIGNATURE | {"signing_round_id": 710, "kind": "typed", "is_void": True, "void_cause": "edit", "voided_at": TIME}
    record = {
        "signing_status": "out_for_signature",
        "signed_count": 1,
        "signer_count": 2,
        "cutoff_at": "2026-02-10T12:00:00Z",
        "signers": [SIGNER, next_signer],
        "signatures": [earlier, SIGNATURE | {"drawn_signature": "image data", "consent_text": "consent details"}],
        "signed_pdf_ready": False,
    }

    output.print_quote_signing(record)

    text = capsys.readouterr().out
    for value in ("Out for signature", "1 of 2 signed", "Signing ends", "Ana [buyer]", "Sam Lee", "sent", "Void (edit)", "drawn", "Signed PDF unavailable"):
        assert value in text
    assert text.index("710") < text.index("711")
    assert "image data" not in text
    assert "consent details" not in text


def test_signing_keeps_void_history_without_a_current_round(capsys):
    output.print_quote_signing(EMPTY | {"signatures": [SIGNATURE | {"is_void": True, "void_cause": "archive"}]})

    text = capsys.readouterr().out
    assert "No current signing request." in text
    assert "Void (archive)" in text
    assert "No signatures recorded." not in text


def test_decline_keeps_literal_text_and_omits_terminal_controls(capsys):
    decline = {"signer_name": "Sam Lee", "signer_email": "sam@example.com", "declined_at": TIME, "reason": "Update [terms]\x1b[31m"}
    output.print_quote_signing(EMPTY | {"signing_status": "declined", "decline": decline})

    text = capsys.readouterr().out
    assert "Sam Lee <sam@example.com> declined" in text
    assert "Update [terms]" in text
    assert "\x1b[31m" not in text
    assert "No signatures recorded." in text


def test_signed_pdf_availability_comes_from_the_api(capsys):
    signed = EMPTY | {"signing_status": "signed", "signed_count": 1, "signer_count": 1, "signers": [SIGNER], "signatures": [SIGNATURE]}
    output.print_quote_signing(signed)
    assert "Signed PDF unavailable" in capsys.readouterr().out
    output.print_quote_signing(signed | {"signed_pdf_ready": True})
    assert "Signed PDF available" in capsys.readouterr().out


def test_sent_pdfs_keep_ids_and_api_order_for_repeated_file_names(capsys):
    row = {"id": 512, "sent_at": TIME, "file_name": "Quote [trial].pdf", "size": 2048}
    output.print_quote_sent_pdfs([row, row | {"id": 511, "sent_at": "2026-01-09T15:03:09Z"}])
    text = capsys.readouterr().out
    assert text.index("512") < text.index("511")
    assert text.count("Quote [trial].pdf") == 2
    assert "2 KiB" in text

    output.print_quote_sent_pdfs([])
    assert "No sent PDFs for this quote." in capsys.readouterr().out
