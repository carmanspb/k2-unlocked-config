"""Check the shipped Config archive against the shared Feed layout."""

import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys
import tarfile
import tempfile
import tomllib


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate(archive, feed):
    sys.path.insert(0, str(feed / 'scripts'))
    builder = load(feed / 'scripts/build_feed.py')
    layouts = tomllib.loads((feed / 'config/package-layouts.toml').read_text())['packages']
    with tarfile.open(archive) as stream:
        names = {entry.name for entry in stream.getmembers() if entry.isfile()}
        if 'LICENSE' not in names or any(name != 'LICENSE' and not name.startswith('printer/') for name in names):
            raise ValueError('Config archive must contain only printer defaults and its license')
    with tempfile.TemporaryDirectory() as directory:
        payload = Path(directory) / 'payload'
        builder.install_payload(archive, payload, layouts['k2-unlocked-config'])
        validate_installed(payload)
    print('Config archive layout, includes, local calibration, and identity checks passed')


def validate_installed(payload):
    """Check destinations produced by the pinned Feed installation mapping."""
    allowed = ('etc/k2-unlocked/defaults/', 'usr/share/licenses/k2-unlocked-config/')
    for path in payload.rglob('*'):
        if path.is_file() and not path.relative_to(payload).as_posix().startswith(allowed):
            raise ValueError('Config payload would overwrite a protected runtime file')
    defaults = payload / 'etc/k2-unlocked/defaults'
    klipper = defaults / 'klipper'
    for name in ['K2Plus.cfg', 'K2Pro.cfg']:
        text = (klipper / name).read_text()
        includes = re.findall(r'^\[include ([^\]\n]+)\]$', text, re.M)
        if not includes or includes[-1] != 'printer-overrides.cfg':
            raise ValueError('Model must apply local overrides last')
        if any(Path(name).name != name or not (klipper / name).is_file() for name in includes):
            raise ValueError('Model includes do not resolve after Feed installation')
    for path in klipper.glob('*.cfg'):
        if re.search(r'^\s*#\*#', path.read_text(), re.M):
            raise ValueError('Saved printer calibration must remain local')
    if any(line.strip() and not line.lstrip().startswith('#')
           for line in (klipper / 'printer-overrides.cfg').read_text().splitlines()):
        raise ValueError('Tracked local overrides must remain an empty template')
    bridge = json.loads((defaults / 'creality-bridge/creality-bridge.json').read_text())
    if any(bridge['printer'].get(key) for key in ['mac', 'model', 'firmware_version']):
        raise ValueError('Printer identity must remain installation-specific')
    json.loads((defaults / 'camera/camera.json').read_text())
    if not (defaults / 'moonraker/moonraker.conf').is_file() or not (defaults / 'touchscreen/native-screen.cfg').is_file():
        raise ValueError('Missing application defaults')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--feed', type=Path, required=True)
    args = parser.parse_args()
    validate(args.archive, args.feed)
