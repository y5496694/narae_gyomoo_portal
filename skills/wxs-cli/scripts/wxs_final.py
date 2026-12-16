"""Explicit, document-bound final actions through observed native WXS controls.

A click is NOT proof of server completion. Receipts are exclusive, durable and
never authorize retrying a submission whose outcome is unknown.
"""
import hashlib
import json
from pathlib import Path

LABELS = {"submit": ("상신", "결재올림"), "approve": ("결재", "결재승인", "승인")}
INTERNAL_CONFIRM = "수신자를 지정하지 않으면 내부결재로 처리됩니다. 계속하시겠습니까?"
COMPLETION_NOTICE = "정상적으로 처리되었습니다.\n결재완료후 결재완료한 문서가 그대로 보이는 경우, 목록 새로고침을 하시기 바랍니다."
ROUTE_REVIEW = "결재경로를 확인해 주시기 바랍니다."
PUBLIC_CONFIRM = "잠깐!!  원문공개 문서는 바로 국민에게 공개됩니다. \n결재 전에 주민번호, 휴대전화번호, 민감정보 등이 있는지 한번 더 확인하시기 바랍니다.\n\n계속 진행하시겠습니까?"
PARTIAL_CONFIRM = "주의! 공개 문서는 국민에게 즉시 공개됩니다.\n결재 전에 주민번호, 휴대전화번호 등 민감정보가 있는지 한번 더 확인하여 주시기 바랍니다.\n\n계속 진행하시겠습니까?"


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()


def prepare(session, operation, expected_title, button_label):
    if operation not in LABELS or button_label.replace(" ", "") not in LABELS[operation]:
        raise ValueError("Choose an observed submit/approve button for this operation")
    session.check_window()
    if session.frame_errors:
        raise ValueError("Frames could not be inspected; final action stopped")
    status = session.status()
    title = status.get("title") or status.get("hwp_title")
    if not expected_title.strip() or title != expected_title:
        raise ValueError("Current title differs from expected_title")
    if status.get("processed") is not False:
        raise ValueError("Document is processed or its processing state is unknown")
    if operation == "submit" and status.get("app_type") != "sancgian":
        raise ValueError("Submit requires an unprocessed sancgian draft")
    if operation == "approve" and status.get("app_type") != "sanckyul":
        raise ValueError("Approve requires the observed sanckyul approval form")
    if not str(status.get("document_text", "")).strip():
        raise ValueError("Read the document body before a final action")
    buttons = session.action("final_buttons")
    matches = [b for b in buttons if b["label"] == button_label and not b["disabled"]]
    if len(matches) != 1:
        raise ValueError("Expected one visible enabled final button with the exact label")
    binding = {"operation": operation, "expected_title": expected_title,
               "window": session.window, "origin": session.origin_path.geturl(),
               "document": status, "button": matches[0]}
    return {"applied": False, "status": "prepared", "fingerprint": fingerprint(binding),
            "binding": binding, "requires_explicit_authorization": True,
            "completed": False}


def apply(session, plan, expected_fingerprint, receipt_path, authorized):
    if authorized is not True:
        raise ValueError("Final action requires --confirm-final-action and explicit user authorization")
    if expected_fingerprint != plan["fingerprint"]:
        raise ValueError("Document, approval line, attachments or button changed; review a new preview")
    receipt_path = Path(receipt_path)
    receipt = {"status": "attempting", "completed": False, "retry_allowed": False,
               "fingerprint": plan["fingerprint"], "operation": plan["binding"]["operation"],
               "expected_title": plan["binding"]["expected_title"], "window": session.window}
    # Exclusive creation + flush/fsync precede the application's click.
    import os
    with receipt_path.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    # A persistent per-document attempt lock also blocks a fresh receipt name.
    directory = receipt_path.parent / ".wxs-final-attempts"
    directory.mkdir(exist_ok=True)
    identity = fingerprint({"window": session.window, "origin": session.origin_path.geturl(),
                            "title": receipt["expected_title"], "operation": receipt["operation"]})
    with (directory / (identity + ".json")).open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    session.action("final_click", {"button": plan["binding"]["button"],
                                  "expected_title": plan["binding"]["expected_title"],
                                  "operation": receipt["operation"]})
    receipt["status"] = "verification_required"
    receipt["receipt"] = str(receipt_path.resolve())
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    return receipt


def inspect_dialog(receipt_path, native_runtime, *, external_partial_review=None):
    receipt = json.loads(Path(receipt_path).read_text(encoding="utf-8"))
    if receipt.get("status") != "verification_required":
        raise ValueError("Only the attempted final action's receipt may inspect its confirmation")
    candidates = [w for w in native_runtime.process_windows(receipt["window"]["pid"])
                  if w["title"] == "웹 페이지 메시지"]
    if len(candidates) > 1:
        raise ValueError("Multiple site messages; stop and inspect the application")
    message = native_runtime.alert_details(candidates[0])[0] if candidates else None
    result = {"present": bool(candidates), "message": message, "completed": False,
              "verification_required": True, "untrusted": True}
    if external_partial_review is not None:
        if not candidates:
            raise ValueError("The external processing notice is not present")
        result["processing_external_preview"] = external_notice_preview(
            receipt_path, native_runtime, message, external_partial_review, candidates[0]["hwnd"])
        return result
    if message == ROUTE_REVIEW and receipt["operation"] == "submit":
        result["route_review"] = native_runtime.Session(receipt["window"]).action("route_review_status")
    if message == INTERNAL_CONFIRM and receipt["operation"] == "submit":
        session = native_runtime.Session(receipt["window"])
        labels = [b["label"] for b in session.action("final_buttons") if b["label"] in LABELS["submit"] and not b["disabled"]]
        if len(labels) == 1:
            result["document_preview"] = prepare(session, "submit", receipt["expected_title"], labels[0])
    if message in (PUBLIC_CONFIRM, PARTIAL_CONFIRM):
        result["processing_public_preview"] = public_notice_preview(receipt_path, native_runtime, message)
    return result


def _matches_disclosure(document, fields, message):
    if message == PUBLIC_CONFIRM:
        return document.get("disclosure") == "public" and fields.get("othbcLmtt1", {}).get("checked") is True
    if message != PARTIAL_CONFIRM or document.get("disclosure") != "partial":
        return False
    # The warning text alone does not identify the actual disclosure selection.
    expected = {"othbcLmtt1": False, "othbcLmtt2": True, "othbcLmtt3": False,
                "enfcmtRules": False, "sanctn": True}
    if any(fields.get(key, {}).get("checked") is not value for key, value in expected.items()):
        return False
    if fields["othbcLmtt2"].get("value") != "pubtype_partial":
        return False
    reasons = [fields.get(f"othbcAt{i}", {}).get("checked") for i in range(1, 9)]
    return (all(isinstance(flag, bool) for flag in reasons) and any(reasons)
            and [i for i, flag in enumerate(reasons, 1) if flag] == document.get("private_reasons"))


def _processing_notice_base(receipt_path, native_runtime):
    receipt = json.loads(Path(receipt_path).read_text(encoding="utf-8"))
    if (receipt.get("status") != "verification_required" or receipt.get("operation") != "submit"
            or not receipt.get("processing_attempted") or receipt.get("public_confirmation_attempted")):
        raise ValueError("No unconfirmed public-disclosure notice for this processing attempt")
    from urllib.parse import urlsplit
    old = receipt.get("processing_binding")
    if not old or fingerprint(old) != receipt.get("processing_fingerprint"):
        raise ValueError("The original reviewed processing binding is required")
    session = native_runtime.Session(receipt["window"])
    session.check_window()
    document = session.status()
    if session.frame_errors or document != old["document"] or document.get("processed") is not False:
        raise ValueError("Processing document changed before the public-disclosure notice")
    windows = [w for w in native_runtime.process_windows(receipt["window"]["pid"]) if w["hwnd"] == old["window"]["hwnd"] and "문서처리" in w["title"]]
    if len(windows) != 1:
        raise ValueError("The original processing dialog is required")
    docs, errors = native_runtime.native.documents(windows[0])
    root = docs[0][1]
    if errors or str(root.url) != old["origin"] or urlsplit(str(root.url)).netloc != session.origin_path.netloc:
        raise ValueError("Processing notice origin changed")
    form = session.action("processing_notice_status", root=root)
    def comparable(value):
        return dict(value, fields=[{k:v for k,v in field.items() if k != "visible"} for field in value["fields"]])
    if comparable(form) != comparable(old["form"]):
        raise ValueError("Processing options changed before the public-disclosure notice")
    binding = dict(old, form=form)
    preview = {"fingerprint":fingerprint(binding), "binding":binding, "applied":False, "completed":False}
    return receipt, session, preview


def external_notice_preview(receipt_path, native_runtime, message, review_path, notice_hwnd):
    """An explicitly reviewed, auto-dispatched external draft with private files."""
    from urllib.parse import urlsplit
    if message != PARTIAL_CONFIRM:
        raise ValueError("Exact partial-disclosure notice required")
    review = json.loads(Path(review_path).read_text(encoding="utf-8-sig"))
    receipt, session, preview = _processing_notice_base(receipt_path, native_runtime)
    binding = preview["binding"]
    doc, form = binding["document"], binding["form"]
    origin = urlsplit(binding["origin"])
    if (receipt.get("processing_gate_version") != 2 or receipt.get("internal_confirmation_attempted")
            or receipt.get("processing_rejected_before_click") is not False
            or not receipt.get("fingerprint") or binding.get("original_attempt") != receipt["fingerprint"]
            or origin.scheme != "https" or not origin.path.endswith("/retrieveDocSanctn.do")
            or receipt.get("expected_title") != doc.get("title") or doc.get("app_type") != "sancgian"
            or doc.get("hwp_title") != doc.get("title") or doc.get("edit_mode") != 2
            or doc.get("private") is not False or doc.get("auto_send") is not True):
        raise ValueError("Expected the reviewed external submission with automatic dispatch")
    keys = ("title", "body", "task_card", "recipient", "approval_rows")
    if (not isinstance(review, dict) or set(review) != {*keys, "attachments"}
            or any(not doc.get(k) or review.get(k) != doc[k] for k in keys)
            or not isinstance(doc["approval_rows"], list) or len(doc["approval_rows"]) < 2
            or doc["recipient"].strip() in ("", "내부결재")
            or any(c in doc["recipient"] for c in (",", ";", "\r", "\n"))):
        raise ValueError("Title, body, task, external recipient or approval route differs from review")
    fields = {f["id"]: f for f in form["fields"]}
    if (len(fields) != len(form["fields"]) or not _matches_disclosure(doc, fields, message)
            or doc.get("private_reasons") != [6] or fields["othbcLmtt2"].get("type") != "radio"
            or fields["othbcLmtt2"].get("name") != "othbcLmtt"
            or [f["id"] for f in form["fields"] if f.get("name") == "processSe" and f.get("checked")] != ["sanctn"]
            or any(f.get("type") == "password" and f.get("visible") for f in form["fields"])):
        raise ValueError("Expected partial disclosure, reason 6 only, without posting or authentication")
    expected = review["attachments"]
    names = [row["cells"][1] for row in doc["attachments"]]
    if (not names or not all(names) or len(names) != len(set(names)) or not isinstance(expected, list)
            or any(not isinstance(row, dict) or set(row) != {"name", "size"}
                   or type(row["size"]) is not int or row["size"] <= 0 for row in expected)
            or names != [row["name"] for row in expected]):
        raise ValueError("Reviewed private attachment names and sizes required")
    files = [dict(row, open="not_open") for row in expected]
    details = session.action("attachment_diagnostics")
    for key in ("files", "groups"):
        rows = details.get(key)
        if (not isinstance(rows, list) or len(rows) != len(files)
                or any(type(row.get("size")) is not int or any(row.get(k) != v for k, v in item.items())
                       for row, item in zip(rows, files))):
            raise ValueError("File or group does not match reviewed nonpublic attachments")
    checked = dict(binding, mode="external_partial", private_files=files,
                   notice=message, notice_hwnd=notice_hwnd)
    return dict(preview, binding=checked, fingerprint=fingerprint(checked))


def public_notice_preview(receipt_path, native_runtime, message=PUBLIC_CONFIRM):
    _, _, preview = _processing_notice_base(receipt_path, native_runtime)
    document, form = preview["binding"]["document"], preview["binding"]["form"]
    fields = {f["id"]: f for f in form["fields"]}
    if (len(fields) != len(form["fields"]) or not _matches_disclosure(document, fields, message)
            or document.get("recipient") != "내부결재"
            or not fields.get("sanctn", {}).get("checked")
            or fields.get("enfcmtRules", {}).get("checked")
            or any(f.get("type") == "password" and f.get("visible") for f in form["fields"])):
        raise ValueError("Expected the reviewed internal disclosure settings without notice posting or authentication")
    return preview


def processing_preview(receipt_path, native_runtime, audit=False):
    from urllib.parse import urlsplit
    receipt = json.loads(Path(receipt_path).read_text(encoding="utf-8"))
    if receipt.get("status") != "verification_required" or receipt["operation"] != "submit" or (receipt.get("processing_attempted") and not receipt.get("processing_rejected_before_click") and not audit):
        raise ValueError("Receipt does not permit a document-processing confirmation")
    session = native_runtime.Session(receipt["window"])
    session.check_window()
    status = session.status()
    if session.frame_errors or status.get("title") != receipt["expected_title"] or status.get("app_type") != "sancgian" or status.get("processed") is not False:
        raise ValueError("Original draft identity or processing state changed")
    windows = [w for w in native_runtime.process_windows(receipt["window"]["pid"]) if "문서처리" in w["title"]]
    if len(windows) != 1:
        raise ValueError("Expected one observed document-processing dialog")
    docs, errors = native_runtime.native.documents(windows[0])
    root = docs[0][1]
    origin = urlsplit(str(root.url))
    if errors or origin.netloc != session.origin_path.netloc or not origin.path.endswith("/retrieveDocSanctn.do"):
        raise ValueError("Document-processing dialog origin or route changed")
    state = session.action("processing_status", root=root)
    binding = {"document": status, "window": windows[0], "origin": origin.geturl(), "form": state, "original_attempt": receipt["fingerprint"]}
    return {"applied": False, "completed": False, "fingerprint": fingerprint(binding), "binding": binding}


def audit_processing_rejection(receipt_path, native_runtime):
    """Prove the legacy array-serialization guard rejected this unchanged form.

    This narrowly migrates an old receipt without erasing either attempt lock.
    Unknown click outcomes and different documents remain nonretryable.
    """
    path = Path(receipt_path)
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if not receipt.get("processing_attempted") or receipt.get("processing_rejection_audited") or receipt.get("processing_gate_version", 1) != 1:
        raise ValueError("No unaudited legacy processing attempt")
    preview = processing_preview(path, native_runtime, audit=True)
    if preview["fingerprint"] != receipt.get("processing_fingerprint"):
        raise ValueError("Processing form differs from the recorded attempt; outcome stays unknown")
    docs, errors = native_runtime.native.documents(preview["binding"]["window"])
    if errors:
        raise ValueError("Processing frames could not be inspected")
    proof = native_runtime.Session(receipt["window"]).action("processing_preflight", {"expected": preview["binding"]["form"]}, root=docs[0][1])
    if proof != {"exact_state": True, "legacy_gate_passed": False}:
        raise ValueError("The legacy guard does not prove rejection before click")
    with path.with_suffix(path.suffix + ".processing-rejection-audited").open("x", encoding="utf-8") as stream:
        json.dump({"fingerprint": preview["fingerprint"], "proof": proof}, stream)
    receipt.update(processing_rejection_audited=True, processing_rejected_before_click=True)
    path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    return dict(receipt, completed=False, evidence="Unchanged form and deterministic legacy serialization guard prove no click was dispatched")


def process(receipt_path, preview, expected_fingerprint, authorized, native_runtime):
    if authorized is not True or preview["fingerprint"] != expected_fingerprint:
        raise ValueError("Processing confirmation requires authorization and the reviewed fingerprint")
    fresh = processing_preview(receipt_path, native_runtime)
    if fresh["fingerprint"] != expected_fingerprint:
        raise ValueError("Document or processing options changed after preview")
    path = Path(receipt_path)
    receipt = json.loads(path.read_text(encoding="utf-8"))
    suffix = ".processing-confirmed-after-rejection" if receipt.get("processing_rejected_before_click") else ".processing-confirmed"
    with path.with_suffix(path.suffix + suffix).open("x", encoding="utf-8") as stream:
        stream.write(expected_fingerprint)
    receipt["processing_attempted"] = True
    receipt["processing_gate_version"] = 2
    receipt["processing_rejected_before_click"] = False
    receipt["processing_fingerprint"] = expected_fingerprint
    receipt["processing_binding"] = fresh["binding"]
    path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    docs, errors = native_runtime.native.documents(fresh["binding"]["window"])
    if errors:
        raise ValueError("Processing frames changed; attempt retained without retry")
    native_runtime.Session(receipt["window"]).action("processing_click", {"expected": fresh["binding"]["form"]}, root=docs[0][1])
    return dict(receipt, completed=False, evidence="Observed processing confirmation clicked once; verify server document status")


def bind_reviewed_processing(receipt_path, preview_path):
    """Recover only a byte-for-byte hash-bound preview from an older receipt."""
    path = Path(receipt_path)
    receipt = json.loads(path.read_text(encoding="utf-8"))
    preview = json.loads(Path(preview_path).read_text(encoding="utf-8"))
    binding = preview.get("binding")
    if (receipt.get("status") != "verification_required" or not receipt.get("processing_attempted")
            or receipt.get("processing_binding") or receipt.get("public_confirmation_attempted")
            or not binding or fingerprint(binding) != receipt.get("processing_fingerprint")
            or preview.get("fingerprint") != receipt["processing_fingerprint"]):
        raise ValueError("Only the exact recorded legacy processing preview may be bound")
    receipt["processing_binding"] = binding
    path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"bound":True, "applied":False, "completed":False, "evidence":"Original attempt and locks preserved; no UI action"}


def confirm(receipt_path, expected_message, authorized, native_runtime, expected_fingerprint=None, *, external_partial_review=None):
    if authorized is not True or not expected_message.strip():
        raise ValueError("Exact observed message and --confirm-final-action are required")
    path = Path(receipt_path)
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if receipt.get("status") != "verification_required" or receipt.get("confirmation_attempted"):
        raise ValueError("Receipt does not permit another confirmation; inspect the current state")
    candidates = [w for w in native_runtime.process_windows(receipt["window"]["pid"])
                  if w["title"] == "웹 페이지 메시지"]
    if len(candidates) != 1:
        raise ValueError("Expected exactly one observed WXS site message")
    window = candidates[0]
    message, children = native_runtime.alert_details(window)
    if message != expected_message:
        raise ValueError("Site message changed; no confirmation applied")
    if external_partial_review is not None or message in (PUBLIC_CONFIRM, PARTIAL_CONFIRM):
        if external_partial_review is not None:
            preview = external_notice_preview(path, native_runtime, message, external_partial_review, window["hwnd"])
        else:
            preview = public_notice_preview(path, native_runtime, message)
        if expected_fingerprint != preview["fingerprint"]:
            raise ValueError("Review the same public-disclosure processing preview first")
        if sorted(c.get("text", "").replace("&", "").strip() for c in children if c.get("class") == "Button") != ["취소", "확인"]:
            raise ValueError("Public-disclosure confirmation buttons changed")
        with path.with_suffix(path.suffix + ".public-confirmed").open("x", encoding="utf-8") as stream:
            stream.write(expected_fingerprint)
        receipt["public_confirmation_attempted"] = True
        if external_partial_review is not None:
            receipt["external_partial_fingerprint"] = expected_fingerprint
        path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
        native_runtime.press_dialog_button(window, children, "확인")
        return dict(receipt, completed=False, evidence="Exact reviewed public-disclosure notice accepted once; verify server status")
    if message == ROUTE_REVIEW and receipt["operation"] == "submit":
        session = native_runtime.Session(receipt["window"])
        state, proof = session.status(), session.action("route_review_status")
        if state.get("title") != receipt["expected_title"] or state.get("processed") is not False or session.frame_errors or proof != {"reviewed": False, "message": ROUTE_REVIEW, "guard": True, "processing_gate": True}:
            raise ValueError("Route validation does not prove rejection before document processing")
        with path.with_suffix(path.suffix + ".route-review-requested").open("x", encoding="utf-8") as stream:
            json.dump({"document": state, "proof": proof}, stream, ensure_ascii=False)
        receipt.update(status="route_review_required", route_validation_document=state, route_validation_proof=proof)
        path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
        native_runtime.press_dialog_button(window, children, "확인")
        return dict(receipt, completed=False, evidence="Native validation returned before processing; confirm the existing route before final-resume")
    if message == INTERNAL_CONFIRM and receipt["operation"] == "submit":
        if receipt.get("internal_confirmation_attempted"):
            raise ValueError("Internal approval confirmation already attempted")
        # Re-observe the original document, including route and recipient, while
        # its native modal is open. The receipt's window identity stays fixed.
        session = native_runtime.Session(receipt["window"])
        status = session.status()
        if status.get("recipient") != "내부결재":
            raise ValueError("Internal approval confirmation requires the observed internal recipient")
        buttons = session.action("final_buttons")
        labels = [b["label"] for b in buttons if b["label"] in LABELS["submit"] and not b["disabled"]]
        reviewed_fingerprint = expected_fingerprint or receipt["fingerprint"]
        if len(labels) != 1 or prepare(session, "submit", receipt["expected_title"], labels[0])["fingerprint"] != reviewed_fingerprint:
            raise ValueError("Document changed before internal approval confirmation")
        with path.with_suffix(path.suffix + ".internal-confirmed").open("x", encoding="utf-8") as stream:
            stream.write(receipt["fingerprint"])
        receipt["internal_confirmation_attempted"] = True
        receipt["internal_confirmation_fingerprint"] = reviewed_fingerprint
        path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
        native_runtime.press_dialog_button(window, children, "확인")
        return dict(receipt, completed=False, evidence="Exact internal approval prompt accepted; inspect the next dialog and server status")
    import re
    # Do not confirm signatures, deletion, rejection, sending or unrelated prompts.
    compact = re.sub(r"\s+", "", message)
    allowed = (r"(?:상신|결재올림)(?:을)?(?:하시겠습니까|하겠습니까)\??" if receipt["operation"] == "submit"
               else r"(?:결재|승인)(?:를|을)?(?:하시겠습니까|하겠습니까)\??")
    if not re.fullmatch(allowed, compact):
        raise ValueError("This message is not a supported operation-specific confirmation")
    receipt["confirmation_attempted"] = True
    # Claim atomically before pressing any native button.
    with path.with_suffix(path.suffix + ".confirmed").open("x", encoding="utf-8") as stream:
        stream.write(receipt["fingerprint"])
    path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    native_runtime.press_dialog_button(window, children, "확인")
    return dict(receipt, completed=False, status="verification_required",
                evidence="Exact native confirmation accepted; verify server document status separately")


def resume_route_review(receipt_path, expected_fingerprint, authorized, native_runtime, apply=False):
    path = Path(receipt_path)
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if receipt.get("status") != "route_review_required" or receipt.get("operation") != "submit" or any(receipt.get(k) for k in ("confirmation_attempted", "processing_attempted", "internal_confirmation_attempted")):
        raise ValueError("Only a proven route-validation rejection may resume")
    session = native_runtime.Session(receipt["window"])
    proof = session.action("route_review_status")
    if proof != {"reviewed": True, "message": ROUTE_REVIEW, "guard": True, "processing_gate": True}:
        raise ValueError("Existing approval route has not been confirmed")
    labels = [b["label"] for b in session.action("final_buttons") if b["label"] in LABELS["submit"] and not b["disabled"]]
    if len(labels) != 1:
        raise ValueError("Expected one observed submit control")
    preview = prepare(session, "submit", receipt["expected_title"], labels[0])
    old, current = receipt["route_validation_document"], preview["binding"]["document"]
    if any(value != current.get(key) for key, value in old.items() if key not in {"approval_rows", "is_modified", "document_text"}):
        raise ValueError("Document changed outside the approval-route confirmation")
    if old["document_text"] != current["document_text"]:
        from wxs_document import normalize_export_text
        drafter = session.action("route_review_drafter")
        before_text, after_text = normalize_export_text(old["document_text"]), normalize_export_text(current["document_text"])
        marker = "\n" + drafter + "\n"
        if before_text.count(marker) != 1 or before_text.replace(marker, "\n\n", 1) != after_text or native_runtime.native.call(session.editor(), "GetFieldText", "서명.1") != "":
            raise ValueError("Document changed outside the native drafter-signature reset")
    if not apply:
        return preview
    if authorized is not True or expected_fingerprint != preview["fingerprint"]:
        raise ValueError("Resume requires explicit authorization and a reviewed fingerprint")
    with path.with_suffix(path.suffix + ".route-review-resumed").open("x", encoding="utf-8") as stream:
        stream.write(expected_fingerprint)
    receipt.update(status="verification_required", route_review_original_fingerprint=receipt["fingerprint"], fingerprint=expected_fingerprint, route_review_resumed=True)
    path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    session.action("final_click", {"button": preview["binding"]["button"], "expected_title": receipt["expected_title"], "operation": "submit"})
    return dict(receipt, completed=False, evidence="Resumed once after the original route-validation rejection; verify subsequent dialogs")


def acknowledge(receipt_path, expected_message, native_runtime):
    """Dismiss only the observed completion notice, never a decision prompt."""
    path = Path(receipt_path)
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if receipt.get("status") != "verification_required" or not receipt.get("processing_attempted") or receipt.get("completion_notice_acknowledged"):
        raise ValueError("Receipt does not permit a completion-notice acknowledgment")
    if expected_message != COMPLETION_NOTICE:
        raise ValueError("Only the exact supported completion notice can be acknowledged")
    windows = [w for w in native_runtime.process_windows(receipt["window"]["pid"]) if w["title"] == "웹 페이지 메시지"]
    if len(windows) != 1:
        raise ValueError("Expected one completion notice")
    message, children = native_runtime.alert_details(windows[0])
    if message != expected_message:
        raise ValueError("Completion notice changed")
    with path.with_suffix(path.suffix + ".notice-acknowledged").open("x", encoding="utf-8") as stream:
        stream.write(receipt["fingerprint"])
    receipt["completion_notice_acknowledged"] = True
    path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    native_runtime.press_dialog_button(windows[0], children, "확인")
    return dict(receipt, completed=False, evidence="Completion notice dismissed; server-list verification is still required")


def acknowledge_failure(receipt_path, expected_message, native_runtime):
    """Dismiss one observed failure notice; never unlock or retry the attempt."""
    path = Path(receipt_path)
    receipt = json.loads(path.read_text(encoding='utf-8'))
    if (receipt.get('status') != 'verification_required' or not receipt.get('processing_attempted') or
            receipt.get('failure_notice_acknowledged') or expected_message != '에러가 발생했습니다.'):
        raise ValueError('Receipt does not permit this exact failure-notice acknowledgement')
    session = native_runtime.Session(receipt['window'])
    session.check_window()
    state = session.status()
    if state.get('title') != receipt['expected_title'] or state.get('processed') is not False:
        raise ValueError('Original draft identity or processing state changed')
    windows = [w for w in native_runtime.process_windows(receipt['window']['pid']) if w['title'] == '웹 페이지 메시지']
    if len(windows) != 1:
        raise ValueError('Expected one native failure notice')
    message, children = native_runtime.alert_details(windows[0])
    if message != expected_message or [c.get('text', '').replace('&', '').strip() for c in children if c.get('class') == 'Button'] != ['확인']:
        raise ValueError('Failure notice changed or includes a decision')
    with path.with_suffix(path.suffix + '.failure-acknowledged').open('x', encoding='utf-8') as stream:
        stream.write(receipt['fingerprint'])
    receipt['failure_notice_acknowledged'] = True
    path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    native_runtime.press_dialog_button(windows[0], children, '확인')
    return dict(receipt, completed=False, retry_allowed=False,
                evidence='Failure notice dismissed; original attempt lock preserved; verify actual server state before recovery')
