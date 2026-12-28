"""Local offline acceptance tests, with no sudo calls or GPU access."""

import contextlib
import hashlib
import io
import os
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot as b
import guard as g
from report import render


class Boot(unittest.TestCase):
    def test_exact_menu(self):
        if not b.CFG.is_file() or not os.access(b.CFG, os.R_OK) or b.T["digest"](b.CFG) != b.CFG_HASH:
            self.skipTest("Needs the private reference GRUB file")
        cfg = b.CFG.read_text()
        menu = b.generate(cfg).decode()
        self.assertEqual(menu.count("menuentry "), 1)
        self.assertIn(" ".join(b.T["EXTRA"]), menu)
        self.assertIn("if [ -d " + str(b.DEFAULT), menu)
        self.assertIn(' -a -z "$boot_once" -a "$recordfail" != 1 ]', menu)
        self.assertIn(str(b.IMAGE), menu)
        self.assertNotIn("149-generic", menu)
        with self.assertRaises(ValueError):
            b.generate(cfg + "\n")

    def test_no_overwrite(self):
        with (
            patch.object(b, "CUSTOM", Path(__file__)),
            patch.object(b, "sudo", side_effect=AssertionError()),
        ):
            with self.assertRaises(ValueError):
                b.install(b"sample")

    def test_temporary_link(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tmp = root / "menu.abc123abc123"
            other = root / "custom.cfg"

            def fake(command, *args, data=None):
                if command == "mktemp":
                    tmp.touch(exist_ok=False)
                    return str(tmp)
                if command == "tee":
                    tmp.write_bytes(data)
                elif command == "ln":
                    self.assertEqual(args, ("-T", "--", tmp, other))
                    other.hardlink_to(tmp)
                elif command == "sha256sum":
                    return hashlib.sha256(args[-1].read_bytes()).hexdigest()
                elif command == "sync":
                    pass
                elif command == "unlink":
                    tmp.unlink()
                else:
                    self.fail(command)

            with (
                patch.object(b, "DEST", root),
                patch.object(b, "CUSTOM", other),
                patch.object(b, "has_default", return_value=False),
                patch.object(b, "sudo", side_effect=fake),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                b.install(b"example")
                self.assertFalse(tmp.exists())
                self.assertEqual(other.read_bytes(), b"example")
                with self.assertRaises(ValueError):
                    b.menu_ok(b"changed")

    def test_bad_image(self):
        with patch.object(b, "sudo", side_effect=["0:0:41c0", "0:0:8180", "0" * 64]):
            with self.assertRaisesRegex(ValueError, "image changed"):
                b.verify_image()

    def test_no_auto_promotion(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "runs").mkdir()
            with (
                patch.object(b, "HERE", root),
                patch.object(b, "generate", return_value=b"mock menu"),
                patch.object(b, "CFG", Path(__file__)),
                patch.object(b, "integrity"),
                patch.object(b, "menu_ok"),
                patch.object(b, "verify_image"),
                patch.object(b, "sudo", side_effect=AssertionError()),
                patch.object(sys, "argv", ["boot.py", "make-default"]),
            ):
                for state, boot in (
                    ("STOP", b.BOOT_ID.read_text().strip()),
                    ("PASS", "old"),
                ):
                    (root / "runs/latest.json").write_text(
                        json.dumps({"result": state, "boot": boot})
                    )
                    with self.assertRaisesRegex(ValueError, "same-boot"):
                        b.main()


class Safety(unittest.TestCase):
    def test_telemetry(self):
        ok = dict(
            ce=0,
            ue=0,
            de=0,
            gfx_ce=0,
            gfx_ue=0,
            fatal=0,
            creation=0,
            consumption=0,
            pending_pages=0,
            failed_pages=0,
            reserved_pages=4,
            pfns_ok=True,
            power_cap_w=190,
            performance_level="auto",
            policy_ok=True,
            junction_c=61,
            memory_c=50,
            gpu_busy_percent=99,
            mhz=1680,
            power_w=168,
        )
        g.validate(ok)
        for key in (
            "ce",
            "ue",
            "de",
            "gfx_ce",
            "gfx_ue",
            "fatal",
            "creation",
            "consumption",
            "pending_pages",
            "failed_pages",
        ):
            with self.assertRaises(ValueError):
                g.validate({**ok, key: 1})
        for key, value in (
            ("power_cap_w", 200),
            ("reserved_pages", 3),
            ("pfns_ok", False),
            ("policy_ok", False),
            ("junction_c", 85),
            ("memory_c", 90),
            ("performance_level", "manual"),
        ):
            with self.assertRaises(ValueError):
                g.validate({**ok, key: value})

    def test_stock_block(self):
        with (
            patch.object(g, "integrity"),
            patch.object(g, "READ", return_value=g.T["STOCK"]),
            patch.object(g, "launch", side_effect=AssertionError()),
            patch.object(sys, "argv", ["guard.py", "run"]),
        ):
            with self.assertRaisesRegex(ValueError, "Protected AMDGPU"):
                g.main()

    def test_allocator(self):
        row = "0x00000003d0000000-0x00000003d4000000: 67108864\n"
        g.check_range("reserved:\n" + row)
        for data in [
            "",
            "reserved:\n" + row * 2,
            "reserved:\n" + row.replace("67108864", "67108863"),
            row,
        ]:
            with self.assertRaises(ValueError):
                g.check_range(data)

    def test_old_failure_detected(self):
        msgs = [
            json.loads(v)["message"]
            for v in (b.HERE.parent / "mi50-ecc-guard-kernel.jsonl")
            .read_text()
            .splitlines()
        ]
        self.assertTrue(g.suspicious(msgs[0]))
        for term in ["SIGBUS", "poison is consumed", "GPU reset begin"]:
            self.assertTrue(any(g.suspicious(m) and term in m for m in msgs))

    def test_no_cpu_pass(self):
        r = json.loads((b.HERE / "rehearsal/results.json").read_text())
        self.assertTrue(r["complete"])
        self.assertEqual(
            [
                len(r[k])
                for k in ["pointwise", "replay", "convs", "configs", "synthetic"]
            ],
            [2, 24, 24, 6, 5],
        )
        self.assertTrue(all(len(c["times"]) == 3 for c in r["configs"]))
        with self.assertRaises(ValueError):
            g.check_complete(r)
        with self.assertRaises(ValueError):
            g.check_complete({**r, "platform": "MI50"})

    def test_report_with_fixtures(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            r = json.loads((b.HERE / "rehearsal/results.json").read_text())
            r["platform"] = "MI50"
            for c in r["configs"]:
                c["accuracy"] = dict(
                    epe=0, bad1_percent=0, delta_epe=0, delta_bad1_pp=0
                )
                for timing in c["times"]:
                    timing.update(old_ms=1, delta_percent=0)
            (root / "results.json").write_text(json.dumps(r))
            (root / "guard.json").write_text('{"result":"STOP"}')
            with self.assertRaises(ValueError):
                render(root)
            (root / "guard.json").write_text('{"result":"PASS"}')
            (root / "telemetry.csv").write_text(
                "phase,junction_c,memory_c,mhz,power_w\nsoak_fp32_384x1248,40,40,1650,150\n"
            )
            render(root)
            self.assertIn("pointwise_expand", (root / "comparison.md").read_text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
