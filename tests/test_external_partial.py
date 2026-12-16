import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/wxs-cli/scripts"))
import wxs_final as final
from wxs_cli import parser


class ExternalPartialTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "receipt.json"
        self.review = self.path.with_name("review.json")
        self.expected = dict(title="합성 문서", body="합성 본문", task_card="예시 과제",
                             recipient="예시교육지원청교육장(교육과장)",
                             approval_rows=["3결재", "2검토", "1기안"])
        self.doc = dict(self.expected, hwp_title="합성 문서", app_type="sancgian", edit_mode=2,
                        processed=False, private=False, disclosure="partial", private_reasons=[6],
                        auto_send=True, attachments=[{"cells": ["", "예시.hwp"]}])
        self.expected["attachments"] = [dict(name="예시.hwp", size=123)]
        flags = dict(sanctn=True, enfcmtRules=False, othbcLmtt1=False,
                     othbcLmtt2=True, othbcLmtt3=False)
        flags.update({f"othbcAt{i}": i == 6 for i in range(1, 9)})
        self.fields = {k: dict(id=k, checked=v) for k, v in flags.items()}
        self.fields["othbcLmtt2"].update(name="othbcLmtt", value="pubtype_partial", type="radio")
        self.fields["sanctn"].update(name="processSe")
        form = dict(fields=list(self.fields.values()))
        url = "https://portal.invalid/example/retrieveDocSanctn.do"
        self.binding = dict(document=self.doc, form=form, origin=url, original_attempt="one",
                            window=dict(hwnd=45, title="문서처리"))
        self.receipt = dict(operation="submit", status="verification_required", window=dict(pid=1),
                            expected_title=self.doc["title"], processing_attempted=True,
                            processing_binding=self.binding, fingerprint="one",
                            processing_gate_version=2, processing_rejected_before_click=False)
        file = dict(name="예시.hwp", size=123, open="not_open")
        self.data = dict(files=[file.copy()], groups=[file.copy()])
        session = NS(check_window=Mock(), status=lambda: self.doc, frame_errors=[],
                     origin_path=urlsplit(url),
                     action=lambda k, **kw: self.data if k == "attachment_diagnostics" else form)
        self.buttons = [{"class": "Button", "text": t} for t in ("확인", "취소")]
        self.msg = final.PARTIAL_CONFIRM
        self.alert = dict(hwnd=46, title="웹 페이지 메시지")
        self.rt = NS(Session=lambda w: session, press_dialog_button=Mock(),
                     process_windows=lambda pid: [self.binding["window"], self.alert],
                     native=NS(documents=lambda w: ([(None, NS(url=url))], [])),
                     alert_details=lambda w: (self.msg, self.buttons))
        self.save()

    def save(self):
        self.receipt["processing_fingerprint"] = final.fingerprint(self.binding)
        self.path.write_text(json.dumps(self.receipt), encoding="utf-8")
        self.review.write_text(json.dumps(self.expected), encoding="utf-8-sig")

    def inspect(self):
        result = final.inspect_dialog(self.path, self.rt, external_partial_review=self.review)
        self.assertNotIn("processing_public_preview", result)
        return result["processing_external_preview"]["fingerprint"]

    def confirm(self, fp, authorized=True):
        return final.confirm(self.path, self.msg, authorized, self.rt, fp, external_partial_review=self.review)

    def test_opt_in_and_once_only(self):
        for command in ("final-confirm", "final-dialog"):
            args = [command, "--receipt", str(self.path), "--external-partial-review", str(self.review)]
            if command == "final-confirm":
                args += ["--expected-message", self.msg]
            self.assertEqual(parser().parse_args(args).external_partial_review, self.review)
        with self.assertRaises(ValueError):
            final.inspect_dialog(self.path, self.rt)
        fp = self.inspect()
        with self.assertRaises(ValueError):
            self.confirm(fp, False)
        self.rt.press_dialog_button.assert_not_called()
        result = self.confirm(fp)
        self.assertFalse(result["completed"])
        self.assertEqual(result["external_partial_fingerprint"], fp)
        with self.assertRaises(ValueError):
            self.confirm(fp)
        self.rt.press_dialog_button.assert_called_once_with(self.alert, self.buttons, "확인")

    def test_review_must_match(self):
        for k in ("title", "body", "approval_rows", "recipient", "task_card", "attachments"):
            with self.subTest(key=k):
                prev = self.expected[k]
                self.expected[k] = [] if isinstance(prev, list) else "다른 값"
                self.save()
                with self.assertRaises(ValueError):
                    self.inspect()
                self.expected[k] = prev

    def test_wrong_state(self):
        for obj, changes in (
            (self.doc, dict(auto_send=False, private=True, private_reasons=[6, 7],
                            disclosure="public", edit_mode=1, processed=True)),
            (self.receipt, dict(operation="approve", internal_confirmation_attempted=True,
                                processing_gate_version=1, processing_rejected_before_click=True)),
            (self.fields["othbcLmtt2"], dict(checked=False, name="wrong", value="pubtype_open")),
            (self.fields["othbcAt6"], dict(checked=False)),
            (self.fields["enfcmtRules"], dict(checked=True)),
        ):
            for key, value in changes.items():
                with self.subTest(key=key):
                    prev = obj.get(key)
                    obj[key] = value
                    self.save()
                    with self.assertRaises(ValueError):
                        self.inspect()
                    obj[key] = prev
        self.binding["form"]["fields"].append(dict(id="pwd", type="password", visible=True))
        self.save()
        with self.assertRaises(ValueError):
            self.inspect()

    def test_file_and_group_rechecked(self):
        fp = self.inspect()
        for rows in self.data.values():
            for k, v in (("size", 456), ("open", "open"), ("name", "다름.hwp")):
                prev = rows[0][k]
                rows[0][k] = v
                with self.assertRaises(ValueError):
                    self.confirm(fp)
                rows[0][k] = prev
        self.rt.press_dialog_button.assert_not_called()

    def test_alert_and_attempt_bound(self):
        fp = self.inspect()
        with self.assertRaises(ValueError):
            self.confirm("wrong")
        self.msg = final.PUBLIC_CONFIRM
        with self.assertRaises(ValueError):
            self.confirm(fp)
        self.msg = final.PARTIAL_CONFIRM
        self.alert["hwnd"] += 1
        with self.assertRaises(ValueError):
            self.confirm(fp)
        self.alert["hwnd"] -= 1
        self.buttons.pop()
        with self.assertRaises(ValueError):
            self.confirm(fp)
        self.rt.press_dialog_button.assert_not_called()
