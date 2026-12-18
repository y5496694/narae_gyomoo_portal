import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/wxs-cli/scripts"))
from wxs_cli import parser, run


class CooperationTests(unittest.TestCase):
    def test_selector_preview_and_strict_apply(self):
        for mode in ("ok", "stale", "original", "rename", "order", "ambiguous", "extra", "not-recalled"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                title = "합성 기안"
                route = [dict(name="합성" + str(i), id="id" + str(i), role=role)
                         for i, role in enumerate(["협조", "협조", "검토", "결재"])]
                cfg = dict(title=title, expected_title=title, approval_route=route)
                config = Path(tmp) / "route.json"
                config.write_text(json.dumps(cfg), encoding="utf8")
                args = ["draft-options", "--section", "approval", "--expected-title", title, "--hwnd",
                        "1", "--dialog-hwnd", "2", "--prepend-cooperators", str(config)]
                draft = dict(title=title, hwp_title=title, app_type="sancgian", processed=False, edit_mode=2,
                             approval_rows=["-결재합성3대기", "-검토합성2완료", "-기안작성자회수"], body="내용",
                             task_card="업무", auto_send=True, recipient="외부기관", attachments=[],
                             disclosure="partial", private_reasons=[6])
                drafter = dict(id="author", name="작성자", role="기안")
                choices = dict(participants=[drafter, *route[2:]], candidates=route[:], route_buttons=[], controls=[])
                if mode == "original":
                    draft["approval_rows"][1] = "-검토다른사람"
                if mode == "not-recalled":
                    draft["approval_rows"][2] = "-기안작성자대기"
                if mode == "ambiguous":
                    choices["candidates"].append(route[0])
                if mode == "extra":
                    choices["participants"].insert(1, dict(id="other", name="다른사람"))
                if mode == "rename":
                    choices["participants"][1] = dict(route[2], name="다른사람")
                if mode == "order":
                    choices["participants"][1:] = route[2:][::-1]
                events = []
                def action(name, *args, **kw):
                    if name == "ready":
                        return True
                    if name == "approval_options":
                        return choices
                    events.append(name)
                    if name == "approval_prepend_cooperators":
                        choices["participants"] = [drafter, *route]
                        return {"ordered": True}
                    if name == "approval_route_confirm":
                        session.status.return_value = dict(draft, approval_rows=[
                            "5결재합성3", "4검토합성2", "3협조합성1", "2협조합성0", "1기안작성자"])
                        return {"scheduled": True}
                    self.fail(name)
                url = "https://school.invalid/fixture"
                session = NS(action=action, origin_path=urlsplit(url), frame_errors=[], status=Mock(return_value=draft),
                             wait_closed=Mock())
                runtime = NS(Session=lambda window: session, process_windows=lambda pid: [dict(hwnd=2, title="결재경로")])
                native = NS(select_window=lambda args: dict(pid=3), documents=lambda window: ([(0, NS(url=url))], []))
                with patch.dict(sys.modules, {"wxs_native":native, "wxs_runtime":runtime, "pythoncom":Mock()}):
                    if mode not in ("ok","stale"):
                        with self.assertRaises(ValueError):
                            run(parser().parse_args(args))
                    else:
                        preview = run(parser().parse_args(args))
                        self.assertFalse(preview["applied"])
                        apply = args + ["--apply", "--expected-fingerprint", preview["fingerprint"]]
                        if mode == "stale":
                            draft["body"] = "바뀜"
                            with self.assertRaises(ValueError):
                                run(parser().parse_args(apply))
                        else:
                            self.assertTrue(run(parser().parse_args(apply))["applied"])
                self.assertEqual(events, ["approval_prepend_cooperators", "approval_route_confirm"] if mode == "ok" else [])
