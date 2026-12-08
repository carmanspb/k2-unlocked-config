"""Check the shipped Config archive against the shared Feed layout."""

import argparse
import importlib.util
from pathlib import Path, PurePosixPath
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


CONFIG_SUFFIXES = {'klipper': '.cfg'}
SERVICE_HEADER = re.compile(r'^\s*(?:#!|\[(?:Unit|Service|Install|Socket|Timer|Mount|Path)\])', re.M)


def validate_archive(archive):
    """Reject executables, OS service definitions, and non-configuration payload files."""
    seen = set()
    with tarfile.open(archive) as stream:
        for entry in stream.getmembers():
            path = PurePosixPath(entry.name)
            if (path.is_absolute() or '..' in path.parts or entry.name in seen or not path.parts):
                raise ValueError('Unsafe or duplicate configuration archive path')
            seen.add(entry.name)
            if entry.name == 'LICENSE' and entry.isfile() and not entry.mode & 0o111:
                continue
            if path.parts[0] != 'printer':
                raise ValueError('Config archive must contain only printer defaults and its license')
            if len(path.parts) == 1 and entry.isdir():
                continue
            if len(path.parts) < 2 or path.parts[1] not in CONFIG_SUFFIXES:
                raise ValueError(f'Unexpected printer configuration location: {entry.name}')
            if entry.isdir():
                continue
            if not entry.isfile() or entry.mode & 0o111 or path.suffix != CONFIG_SUFFIXES[path.parts[1]]:
                raise ValueError(f'Non-configuration or executable payload: {entry.name}')
            text = stream.extractfile(entry).read().decode('utf-8')
            if SERVICE_HEADER.search(text):
                raise ValueError(f'OS service definition or executable script: {entry.name}')
    if 'LICENSE' not in seen:
        raise ValueError('Config archive must include its license')


def printer_layout(feed):
    """Use only printer mappings, including when validating against a pre-migration Feed pin."""
    layout = tomllib.loads((feed / 'config/package-layouts.toml').read_text())['packages']['k2-unlocked-config']
    return {'files': {source: target for source, target in layout['files'].items()
                      if source == 'LICENSE' or source.startswith('printer/klipper/')},
            'directories': {source: target for source, target in layout.get('directories', {}).items()
                            if source.startswith('printer/klipper/')}}


def validate(archive, feed):
    sys.path.insert(0, str(feed / 'scripts'))
    builder = load(feed / 'scripts/build_feed.py')
    layout = printer_layout(feed)
    validate_archive(archive)
    with tempfile.TemporaryDirectory() as directory:
        payload = Path(directory) / 'payload'
        builder.install_payload(archive, payload, layout)
        validate_installed(payload)
    print('Config-only archive layout, includes and local calibration checks passed')


def validate_installed(payload):
    """Check destinations produced by the pinned Feed installation mapping."""
    allowed = ('etc/k2-unlocked/defaults/klipper/', 'usr/share/licenses/k2-unlocked-config/')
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


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--feed', type=Path, required=True)
    args = parser.parse_args()
    validate(args.archive, args.feed)
