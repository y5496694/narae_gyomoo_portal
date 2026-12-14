"""No live editor or user data in these tests."""
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'skills'/'wxs-cli'/'scripts'))
from wxs_requisition import preview_close


class RequisitionTests(unittest.TestCase):
    def setUp(self):
        self.doc = dict(title="예시 물품 품의", hwp_title="예시 물품 품의", body="테스트\r\n본문",
                        app_type="sancgian", edit_mode=2, processed=False, is_modified=False,
                        task_card="과제카드", auto_send=None, recipient="내부결재",
                        attachments=[{"cells": ["", "예시.hwpx", "2 KB"]}], approval_rows=["1기안교사 가상"])
        self.session = SimpleNamespace(frame_errors=[], window=dict(pid=42, enabled=True),
                                       check_window=lambda: None, status=lambda: self.doc)
        self.runtime = SimpleNamespace(process_windows=lambda pid: [])

    def inspect(self):
        return preview_close(self.session, self.runtime, "예시 물품 품의", "테스트\n본문", ["예시.hwpx"])

    def test_matches_and_binds(self):
        first = self.inspect()
        self.assertFalse(first['applied'])
        self.doc['attachments'][0]['cells'][2] = '3 KB'
        self.assertNotEqual(first['fingerprint'], self.inspect()['fingerprint'])

    def test_preserves_changed_or_routed_drafts(self):
        for key, bad in dict(processed=True, is_modified=True, title='다른 품의', body="편집됨",
                             approval_rows=["1기안", "2협조"], attachments=[], auto_send=True,
                             task_card="과제 지정됨", recipient="외부기관").items():
            value = self.doc[key]
            self.doc[key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.inspect()
            self.doc[key] = value
