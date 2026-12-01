#!/usr/bin/env python3
"""Assemble a flat Klipper config bundle for a fresh installation."""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
KLIPPER_CONFIG = ROOT / 'config/klipper'
SUPPORTED_MODELS = ('k2', 'k2-pro', 'k2-plus')
PROBES = ('prtouch', 'cartographer')
EXTRUDERS = ('stock', 'dxc2')
HOTENDS = ('stock', 'micro-swiss-flowtech')
ENTRY_INCLUDES = (
    'prtouch.cfg', 'cfs.cfg', 'macros.cfg', 'printer-overrides.cfg',
)
OPTION_FILES = (
    'prtouch.cfg', 'cfs.cfg', 'macros.cfg', 'dxc2.cfg',
    'micro-swiss-flowtech.cfg', 'cartographer.cfg',
)


def read_fragment(path):
    """Read a self-contained fragment for the flat deployment bundle."""
    content = path.read_text()
    if re.search(r'^\s*(?:\[include\s|#\*#)', content, re.MULTILINE):
        raise ValueError(f'{path} must contain neither includes nor SAVE_CONFIG')
    return content.strip()


def build(output, model, probe, overrides=None, cartographer_workflow=None, *,
          extruder='stock', hotend='stock'):
    if model not in SUPPORTED_MODELS:
        raise ValueError(f'{model} has no complete model config')
    if probe not in PROBES:
        raise ValueError(f'Unknown probe mode: {probe}')
    if extruder not in EXTRUDERS or hotend not in HOTENDS:
        raise ValueError(f'Unknown extruder or hotend: {extruder}, {hotend}')
    if cartographer_workflow is not None and probe != 'cartographer':
        raise ValueError('A custom scan workflow requires Cartographer mode')
    local = read_fragment(overrides) if overrides is not None else ''
    if probe == 'cartographer' and not local:
        raise ValueError('Cartographer mode requires machine-specific overrides')

    printer = read_fragment(KLIPPER_CONFIG / f'models/{model}.cfg')
    includes = '\n'.join(f'[include {name}]' for name in ENTRY_INCLUDES)
    files = {name: read_fragment(KLIPPER_CONFIG / name) for name in OPTION_FILES}
    if cartographer_workflow is not None:
        scanner, _ = files['cartographer.cfg'].split(
            '\n# Scan workflow from k2-unlocked-cartographer', 1)
        files['cartographer.cfg'] = (
            scanner.rstrip() + '\n\n' + read_fragment(cartographer_workflow))

    local_config = read_fragment(KLIPPER_CONFIG / 'printer-overrides.cfg')
    for name in (extruder, hotend, probe):
        if name not in ('stock', 'prtouch'):
            commented = f'# [include {name}.cfg]'
            local_config = local_config.replace(commented, commented[2:])

    files['printer.cfg'] = printer + '\n\n' + includes
    files['printer-overrides.cfg'] = (local_config + '\n\n' + local).rstrip()
    # Require a fresh directory to preserve the live config and its calibration.
    output.mkdir(mode=0o700)
    for name, content in files.items():
        (output / name).write_text(content + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', required=True, choices=SUPPORTED_MODELS)
    parser.add_argument('--probe', required=True, choices=PROBES)
    parser.add_argument('--output', required=True, type=Path,
                        help='New output directory')
    parser.add_argument('--extruder', choices=EXTRUDERS, default='stock')
    parser.add_argument('--hotend', choices=HOTENDS, default='stock')
    parser.add_argument('--overrides', type=Path)
    parser.add_argument('--cartographer-workflow', type=Path)
    args = parser.parse_args()
    try:
        build(args.output, args.model, args.probe, args.overrides,
              args.cartographer_workflow, extruder=args.extruder,
              hotend=args.hotend)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
