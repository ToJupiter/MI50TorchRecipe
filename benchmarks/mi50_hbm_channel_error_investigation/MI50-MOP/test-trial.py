"""Offline tests for the maintenance gates. No device, /boot or sudo access."""

import contextlib
import io
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

T = runpy.run_path(str(Path(__file__).with_name("trial.py")))["main"].__globals__
PAGES = T["A"]["BASE"]
SAVED = (T["HERE"] / "mi50-eeprom.txt").read_text()
EVENTS = "\n".join(
    k + ": count:0, last_seqno:1"
    for k in ("Fatal Error", "Poison Creation", "Poison Consumption")
)


def journal(*lines):
    return "\n".join(
        "amdgpu " + T["BDF"] + ": " + m
        for m in (
            "MEM ECC is active.",
            "RAS records:4 exceeds 90% of threshold:0",
            *lines,
        )
    )


class Gates(unittest.TestCase):
    def setUp(self):
        self.info = dict(
            driver_source_id=T["CANDIDATE"],
            powerplay_match=True,
            power_cap_w=190,
            dpm="auto",
            unreserved_pages=[],
        )
        self.sample = dict(
            power_cap_w=190,
            performance_level="auto",
            reserved_pages=4,
            pending_pages=0,
            failed_pages=0,
            ue=0,
            ce=0,
            de=0,
            gpu_busy_percent=0,
            memory_c=34,
            junction_c=33,
        )

    def state(self, pages=PAGES, events=EVENTS):
        T["check_state"](self.info, pages, self.sample, events, True)

    def test_healthy_metadata(self):
        self.state()
        T["compare_table"](SAVED)
        with patch.dict(T, get=lambda *args: journal(T["MARK"])):
            T["check_journal"](True)

    def test_record_identity(self):
        for txt in [
            SAVED.replace("0000009C", "0000009D"),
            SAVED.rsplit("    3 ", 1)[0],
            SAVED.replace("6B308967", "6B308966").replace("0000009C", "0000009D"),
        ]:
            with self.assertRaises(ValueError):
                T["compare_table"](txt)

    def test_set(self):
        for pages in (
            set(),
            PAGES - {0x3D1E05},
            PAGES | {0xABCD},
            (PAGES - {0x3D0A25}) | {99},
        ):
            with self.assertRaises(ValueError):
                self.state(pages)
        with self.assertRaises(ValueError):
            self.state(events=EVENTS.replace("count:0", "count:1", 1))

    def test_power_driver_and_reservations(self):
        for field, value in [
            ("driver_source_id", T["STOCK"]),
            ("unreserved_pages", ["0x003d1e05"]),
            ("powerplay_match", False),
            ("dpm", "manual"),
            ("power_cap_w", 200),
        ]:
            with patch.dict(self.info, {field: value}), self.assertRaises(ValueError):
                self.state()

    def test_telemetry(self):
        for field, value in [
            ("ue", 1),
            ("ce", 1),
            ("de", 1),
            ("de", None),
            ("reserved_pages", 3),
            ("failed_pages", 1),
            ("pending_pages", 1),
            ("gpu_busy_percent", 1),
            ("memory_c", 80),
            ("junction_c", 90),
            ("power_cap_w", 191),
            ("performance_level", "manual"),
        ]:
            with patch.dict(self.sample, {field: value}), self.assertRaises(ValueError):
                self.state()

    def test_faults_and_missing_marker(self):
        marker = T["MARK"]
        for buf in [
            journal(),
            journal(marker, marker),
            journal(marker, "GPU reset begin!"),
            journal(marker, "Poison is consumed"),
            journal(marker, "RAS records:5 "),
            journal(marker, "Saved 1 pages to EEPROM"),
            journal(marker, "ring sdma0 timeout"),
            journal(marker).replace("ECC is active.", "ECC off"),
            journal(marker).replace(T["BDF"], "0000:0c:00.0"),
            journal(marker) + "\namdgpu: Unknown symbol foobar",
        ]:
            with patch.dict(T, get=lambda *args: buf), self.assertRaises(ValueError):
                T["check_journal"](True)

    def test_binary_identity(self):
        note = Mock()
        with patch.dict(T, BUILD_NOTE=note, read=lambda p: T["CANDIDATE"]):
            note.read_bytes.return_value = (
                bytes(12) + b"GNU\0" + bytes.fromhex(T["TEST_BUILD"])
            )
            T["module_identity"](True)
            note.read_bytes.return_value = (
                bytes(12) + b"GNU\0" + bytes.fromhex(T["STOCK_BUILD"])
            )
            with self.assertRaises(ValueError):
                T["module_identity"](True)

    def test_bdf_punctuation_on_both_trial_attempts(self):
        bad = "amdgpu.mi50_quarantine_bdf=0000:03.00.0"
        read = Mock(
            side_effect=AssertionError("Bad arguments should stop before sysfs")
        )
        with patch.dict(T, read=read):
            for prefix in (["ro", "quiet", "splash"], ["ro"]):
                with self.assertRaises(ValueError) as caught:
                    T["check_trial_parameters"]([*prefix, bad, *T["EXTRA"][1:]])
                self.assertIn("0000:03.00.0", str(caught.exception))
                self.assertIn("0000:03:00.0", str(caught.exception))
        read.assert_not_called()

    def test_missing_and_duplicate_arguments(self):
        args = T["EXTRA"]
        with patch.dict(
            T, read=Mock(side_effect=AssertionError("Unexpected sysfs read"))
        ):
            for i, arg in enumerate(args):
                for invalid in (args[:i] + args[i + 1 :], args + [arg]):
                    with self.assertRaises(ValueError) as caught:
                        T["check_trial_parameters"](invalid)
                    self.assertIn(arg, str(caught.exception))
            with self.assertRaises(ValueError):
                T["check_trial_parameters"](
                    args + ["amdgpu.mi50-quarantine-bdf=0000:0c:00.0"]
                )

    def test_loaded_target_must_match(self):
        with patch.dict(T, read=Mock(return_value=T["BDF"])):
            T["check_trial_parameters"](["ro", *T["EXTRA"]])
        with patch.dict(T, read=Mock(return_value="0000:0c:00.0")):
            with self.assertRaisesRegex(ValueError, "live AMDGPU target"):
                T["check_trial_parameters"](T["EXTRA"])

    def simulate(self, action, table=SAVED, h=""):
        calls = []

        def fake_sudo(exe, *args):
            calls.append(exe)
            if exe.endswith("cat"):
                return "amdgpu dev=" + T["BDF"] if args[0].name == "name" else table
            return h or T["IMAGE_HASH"]

        def noop():
            pass

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        device = Path(temp.name)
        card = device / "drm/card1"
        card.mkdir(parents=True)
        (card / "device").symlink_to(device)
        caught = None
        with (
            patch.dict(
                T,
                DEV=device,
                elevated=fake_sudo,
                recovery=noop,
                protections=noop,
                idle=Mock(),
                check_image=noop,
                read=lambda p: (
                    SAVED if p.name == "mi50-eeprom.txt" else "NoNewPrivs:\t0"
                ),
                os=Mock(geteuid=lambda: 1000),
            ),
            patch.object(sys, "argv", ["trial.py", action]),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            try:
                T["main"]()
            except ValueError as exc:
                caught = exc
        return [Path(p).name for p in calls], caught

    def test_allowed_calls(self):
        for cmd, want in [
            ("check", []),
            ("stage", ["cat", "cat", "mkdir", "install", "sync", "sha256sum"]),
            ("ready", ["sha256sum", "cat", "cat"]),
            ("verify", ["sha256sum", "cat", "cat"]),
        ]:
            calls, exc = self.simulate(cmd)
            self.assertIsNone(exc)
            self.assertEqual(want, calls)

    def test_refuse_before_writes(self):
        calls, exc = self.simulate("stage", table="incomplete")
        self.assertIsNotNone(exc)
        self.assertEqual(calls, ["cat", "cat"])

    def test_wrong_staged_image(self):
        for action in ["stage", "ready", "verify"]:
            calls, exc = self.simulate(action, h="0" * 64)
            self.assertIsNotNone(exc)
            self.assertEqual(calls[-1], "sha256sum")


if __name__ == "__main__":
    unittest.main(verbosity=2)
