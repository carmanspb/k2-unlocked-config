"""Exercise protected printer state and installed profile contracts."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[2]
FEED = Path(os.environ.get('K2_FEED_CHECKOUT', ROOT / '.feed-validation'))
sys.path.insert(0, str(ROOT / 'tools'))
import validate_payload


class PayloadValidationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        archive = self.root / 'config.tar.gz'
        with archive.open('wb') as output:
            subprocess.run(['git', '-C', str(ROOT), 'archive', '--format=tar.gz', 'HEAD', 'printer', 'LICENSE'],
                           stdout=output, check=True)
        builder = validate_payload.load(FEED / 'scripts/build_feed.py')
        layout = tomllib.loads((FEED / 'config/package-layouts.toml').read_text())['packages']['k2-unlocked-config']
        self.payload = self.root / 'installed'
        builder.install_payload(archive, self.payload, layout)
        self.klipper = self.payload / 'etc/k2-unlocked/defaults/klipper'

    def test_actual_profiles_pass_installed_layout_checks(self):
        validate_payload.validate_installed(self.payload)

    def test_runtime_database_is_protected(self):
        path = self.payload / 'etc/apk/world'
        path.parent.mkdir(parents=True)
        path.write_text('unexpected package state')
        with self.assertRaisesRegex(ValueError, 'protected runtime'):
            validate_payload.validate_installed(self.payload)

    def test_model_include_must_resolve_after_installation(self):
        (self.klipper / 'prtouch.cfg').unlink()
        with self.assertRaisesRegex(ValueError, 'includes do not resolve'):
            validate_payload.validate_installed(self.payload)

    def test_saved_calibration_and_active_overrides_are_rejected(self):
        profile = self.klipper / 'K2Plus.cfg'
        profile.write_text(profile.read_text() + '\n#*# [bed_mesh default]\n#*# points = 0.1\n')
        with self.assertRaisesRegex(ValueError, 'calibration must remain local'):
            validate_payload.validate_installed(self.payload)
        profile.write_text(profile.read_text().split('\n#*#')[0])
        (self.klipper / 'printer-overrides.cfg').write_text('[mcu]\nserial: installation-specific\n')
        with self.assertRaisesRegex(ValueError, 'empty template'):
            validate_payload.validate_installed(self.payload)

    def test_identity_is_not_baked_into_shared_defaults(self):
        path = self.payload / 'etc/k2-unlocked/defaults/creality-bridge/creality-bridge.json'
        data = json.loads(path.read_text())
        data['printer']['mac'] = 'fixture-printer-identity'
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, 'installation-specific'):
            validate_payload.validate_installed(self.payload)


if __name__ == '__main__':
    unittest.main()
