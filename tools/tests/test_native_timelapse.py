"""Check that native recording cannot park or pause the printer."""
import unittest

from test_macro_rendering import ROOT


class NativeTimelapseTests(unittest.TestCase):
    def test_profiles_leave_capture_to_native_recorder(self):
        for model in ("k2-plus", "k2-pro"):
            with self.subTest(model=model):
                profile = (ROOT / "models" / (model + ".cfg")).read_text()
                self.assertNotIn("[include timelapse.cfg]", profile)
        self.assertFalse((ROOT / "timelapse.cfg").exists())
        self.assertNotIn("TIMELAPSE", (ROOT / "macros.cfg").read_text())
