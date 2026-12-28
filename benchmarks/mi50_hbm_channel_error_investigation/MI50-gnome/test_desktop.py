"""Offline tests. All service requests are mocked, including the success case."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import desktop as d

real_target = d.target
IDLE = dict.fromkeys(
    "ce ue de gfx_ce gfx_ue fatal creation consumption pending_pages failed_pages gpu_busy_percent".split(), 0)
IDLE.update(power_w=18, power_cap_w=190, performance_level="auto", policy_ok=True, pfns_ok=True,
            reserved_pages=4, junction_c=34, memory_c=35, mhz=858)


class DesktopChecks(unittest.TestCase):
    def setUp(self):
        # Patch the subprocess boundary first, so no test can start a service.
        self.run = self.enterContext(patch.object(d.subprocess, "run"))
        self.enterContext(patch("builtins.print"))
        self.protected = self.enterContext(patch.object(d, "protected", wraps=d.protected))
        self.target = self.enterContext(patch.object(d, "target"))
        self.display = self.enterContext(patch.object(d, "display"))
        self.enterContext(patch.object(d.os, "isatty", return_value=True))
        self.tty = self.enterContext(patch.object(d.os, "ttyname", return_value="/dev/tty3"))
        self.sample = self.enterContext(patch.object(d.g, "sample", return_value=IDLE))

    def assume_protected(self):
        self.protected.return_value = None

    def test_stock_rejected_before_sudo(self):
        with patch.object(d, "read", return_value=d.t["STOCK"]):
            with self.assertRaisesRegex(ValueError, "absent"):
                d.start()
        self.run.assert_not_called()

    def test_tty1_ssh_and_gui_rejected(self):
        self.assume_protected()
        for name in ["/dev/tty1", "/dev/pts/0", "/dev/tty2"]:
            self.tty.return_value = name
            with self.assertRaisesRegex(ValueError, name + ".*F3.*Do not use script"):
                d.start()
        self.run.assert_not_called()

    def test_early_check_explains_login_order(self):
        self.assume_protected()
        props = {"Id": "gdm.service", "LoadState": "loaded", "ActiveState": "inactive"}
        self.target.side_effect = real_target
        with patch.dict(d.t, get=lambda cmd, show, unit, p, prop, value: props[prop]):
            with self.assertRaisesRegex(ValueError, "after graphical login.*gnome start"):
                d.check()
        self.display.assert_not_called()
        self.run.assert_not_called()

    def test_failed_or_partial_start_does_not_suggest_retry(self):
        for dm, graphical in [("failed", "inactive"), ("inactive", "active"),
                              ("active", "inactive"), ("activating", "active")]:
            def query(cmd, show, unit, p, prop, value):
                return {"Id":"gdm.service", "LoadState":"loaded",
                        "ActiveState":dm if unit == "display-manager.service" else graphical}[prop]
            with patch.dict(d.t, get=query):
                with self.assertRaisesRegex(ValueError, "journal"):
                    real_target(True, before_check=True)
        self.run.assert_not_called()

    def test_gdm_remains_off_after_start_is_a_failure(self):
        props = {"Id": "gdm.service", "LoadState": "loaded", "ActiveState": "inactive"}
        with patch.dict(d.t, get=lambda cmd, show, unit, p, prop, value: props[prop]):
            real_target(False)
            with self.assertRaisesRegex(ValueError, "journal"):
                real_target(True)
        self.run.assert_not_called()

    def test_display_cabling_change_blocks_login(self):
        self.assume_protected()
        self.display.side_effect = [None, ValueError("new display")]
        with self.assertRaisesRegex(ValueError, "new display"):
            d.start()
        self.run.assert_called_once_with(d.PRECHECK, check=True)

    def test_guard_failure_never_starts_desktop(self):
        self.assume_protected()
        self.run.side_effect = subprocess.CalledProcessError(1, d.PRECHECK)
        with self.assertRaises(subprocess.CalledProcessError):
            d.start()
        self.run.assert_called_once_with(d.PRECHECK, check=True)

    def test_bad_sample_never_starts_desktop(self):
        self.assume_protected()
        for key, val in dict(ce=1, ue=1, de=1, creation=1, consumption=1, pfns_ok=False,
                             reserved_pages=3, power_cap_w=200, policy_ok=False,
                             gpu_busy_percent=1, junction_c=80, memory_c=80).items():
            with self.subTest(key=key):
                self.run.reset_mock()
                self.sample.return_value = dict(IDLE, **{key:val})
                with self.assertRaises(ValueError):
                    d.start()
                self.run.assert_called_once_with(d.PRECHECK, check=True)

    def test_success_starts_graphical_once_after_guard(self):
        self.assume_protected()
        d.start()
        self.assertEqual(d.PRECHECK[-2:], [str(d.KIT / "guard.py"), "check"])
        self.assertEqual(d.START, ["/usr/bin/sudo","--","/usr/bin/systemctl","start","graphical.target"])
        self.assertEqual(self.run.call_args_list, [call(d.PRECHECK,check=True),call(d.START,check=True)])
        self.assertEqual(self.target.call_args_list,[call(False),call(False),call(True)])

    def test_primary_selection(self):
        d.primary("Boot VGA GPU /dev/dri/card4 selected as primary", "card4")
        for text in ("", "Boot VGA GPU /dev/dri/card1 selected as primary",
                     "/dev/dri/card4 selected as primary\n/dev/dri/card1 selected as primary"):
            with self.assertRaises(ValueError):
                d.primary(text,"card4")

    def test_login_sampling(self):
        with patch.object(Path, "iterdir", return_value=[]):
            d.observe(0)
            self.sample.return_value = dict(IDLE,ue=1)
            with self.assertRaises(ValueError):
                d.observe(0)
        with patch.object(Path, "iterdir", return_value=[Path("client")]):
            with self.assertRaisesRegex(ValueError,"Compute client"):
                d.observe(0)
        self.run.assert_not_called()

    def test_check_does_not_start_or_promote(self):
        self.assume_protected()
        funcs = ("recovery", "protections", "check_journal", "read_table")
        with patch.dict(d.t, {k:lambda *args:None for k in funcs}):
            for k in ["integrity","check_topology","menu_ok","generate","verify_image","allocator"]:
                self.enterContext(patch.object(d.g,k))
            self.enterContext(patch.object(d,"observe"))
            d.check()
            d.g.allocator.assert_called_once()
            self.display.assert_called_with(True)
        self.run.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
