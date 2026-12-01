#!/usr/bin/env python3
"""Check reference-profile composition without opening printer hardware."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from build_klipper_config import SUPPORTED_MODELS, build


def validate(klipper, model='k2-plus'):
    sys.path.insert(0, str(Path(klipper).resolve() / 'klippy'))
    from configfile import ConfigFileReader
    import jinja2

    reader = ConfigFileReader()
    with TemporaryDirectory() as directory:
        output = Path(directory) / 'bundle'
        build(output, model, 'prtouch')
        path = str(output / 'printer.cfg')
        config = reader.build_fileconfig_with_includes(
            reader.read_config_file(path), path)
    required = ('motor_control', 'prtouch', 'box', 'motion_limits',
                'extended_zone_transform', 'fan_feedback',
                'lis2dw_k2', 'resonance_tester', 'pause_resume',
                'gcode_macro HOME_IF_NEEDED', 'gcode_macro _RETRACT_WIPE',
                'gcode_macro START_PRINT', 'gcode_macro END_PRINT')
    if model == 'k2-plus':
        required += ('stepper_z1', 'z_align', 'z_tilt')
    else:
        required += ('tmc2208 stepper_z', 'safe_z_home')
        if any(config.has_section(name) for name in ('stepper_z1', 'z_align', 'z_tilt')):
            raise ValueError('Single-Z profiles must use single-axis probe homing')
    if model != 'k2':
        required += ('heater_generic chamber_heater', 'ptc_power_limiter')
    elif config.has_section('heater_generic chamber_heater'):
        raise ValueError('K2 has no chamber heater')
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
    y_max = config.getfloat('stepper_y', 'position_max')
    standard_y = config.getfloat('extended_zone_transform', 'standard_y_max')
    extended_y = config.getfloat('extended_zone_transform', 'extended_y_max')
    waste_y = config.getfloat('box', 'wastebin_pos_y')
    if y_max != standard_y or not standard_y < waste_y <= extended_y:
        raise ValueError('CFS wastebin must be inside the extended Y service zone')
    if not config.getboolean('filament_switch_sensor filament_sensor', 'pause_on_runout'):
        raise ValueError('The filament switch must pause before runout handling')
    if config.get('filament_switch_sensor filament_sensor', 'runout_gcode').strip() != '_RUNOUT_REFILL':
        raise ValueError('The filament switch must call the shared runout macro')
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


def validate_host_config(klipper, path):
    """Initialize Klipper objects and validate options before MCU identification."""
    sys.path.insert(0, str(Path(klipper).resolve() / 'klippy'))
    from klippy import Printer
    from reactor import Reactor

    reactor = Reactor()
    try:
        printer = Printer(reactor, None, {
            'config_file': str(Path(path).resolve()),
            'debuginput': '/dev/null',
        })
        try:
            # Do not run the reactor or call _connect: those open MCU devices.
            printer._read_config()
            return len(printer.objects)
        finally:
            # The executor starts its worker during config loading. Other
            # disconnect handlers assume the reactor and MCUs were started.
            dispatcher = printer.lookup_object('aio_executor', None)
            if dispatcher is not None:
                dispatcher._handle_disconnect()
    finally:
        reactor.finalize()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--klipper', required=True)
    parser.add_argument('--host-config', type=Path,
                        help='Initialize a staged printer.cfg without connecting MCUs')
    args = parser.parse_args()
    if args.host_config is not None:
        count = validate_host_config(args.klipper, args.host_config)
        print(f'Initialized {count} objects; no MCU connections attempted.')
    else:
        for model in SUPPORTED_MODELS:
            config, templates = validate(args.klipper, model)
            print('%s: resolved %d sections and compiled %d macros; no hardware accessed.'
                  % (model, len(config.sections()), len(templates)))
