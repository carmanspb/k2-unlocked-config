#!/usr/bin/env python3
"""Check reference-profile composition without opening printer hardware."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def validate(klipper):
    sys.path.insert(0, str(Path(klipper).resolve() / 'klippy'))
    from configfile import ConfigFileReader
    import jinja2

    reader = ConfigFileReader()
    path = ROOT / 'profiles/k2-plus/printer.cfg'
    config = reader.build_fileconfig_with_includes(
        reader.read_config_file(str(path)), str(path))
    required = ('motor_control', 'z_align', 'prtouch', 'box', 'motion_limits',
                'extended_zone_transform', 'fan_feedback', 'ptc_power_limiter',
                'lis2dw_k2', 'resonance_tester', 'pause_resume',
                'gcode_macro HOME_IF_NEEDED', 'gcode_macro _RETRACT_WIPE')
    for section in required:
        if not config.has_section(section):
            raise ValueError('Missing required section: ' + section)
    for section in config.sections():
        module = section.split()[0]
        if module in ('printer', 'mcu', 'extruder') or module.startswith('stepper_'):
            continue
        if not (Path(klipper) / 'klippy/extras' / (module + '.py')).exists():
            raise ValueError('Unsupported driver section: ' + section)
    if config.get('resonance_tester', 'accel_chip') != 'lis2dw_k2':
        raise ValueError('Resonance tester must use the configured sensor')
    if config.get('stepper_z', 'endstop_pin') != 'probe:z_virtual_endstop':
        raise ValueError('Base profile must retain nozzle-probe Z homing')
    if not config.getboolean('prtouch', 'register_as_probe'):
        raise ValueError('Base profile must register PRTouch as probe')
    if config.has_option('stepper_z', 'position_endstop'):
        raise ValueError('A virtual probe must own its Z endstop position')
    if config.has_option('box', 'cut_pos_x'):
        raise ValueError('Do not ship machine cutter calibration')
    if config.has_section('input_shaper'):
        raise ValueError('Do not ship measured input-shaper calibration')
    # Same delimiters as Klipper's PrinterGCodeMacro environment.
    environment = jinja2.Environment('{%', '%}', '{', '}')
    templates = {}
    for section in config.sections():
        if section.startswith('gcode_macro '):
            templates[section] = environment.from_string(
                config.get(section, 'gcode'))
    return config, templates


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--klipper', required=True)
    args = parser.parse_args()
    config, templates = validate(args.klipper)
    print('Resolved %d sections and compiled %d macros; no hardware accessed.'
          % (len(config.sections()), len(templates)))
