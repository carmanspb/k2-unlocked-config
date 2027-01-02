"""Render the installed macro scripts with Klipper's Jinja delimiters."""

import ast
import configparser
import json
from pathlib import Path
import unittest

import jinja2


ROOT = Path(__file__).resolve().parents[2] / 'printer/klipper'
ENV = jinja2.Environment('{%', '%}', '{', '}')


def macro(path, name):
    config = configparser.RawConfigParser(strict=False)
    config.read(ROOT / path)
    return config['gcode_macro ' + name]['gcode']


def render(path, name, printer, params=None):
    context = {
        'printer': printer,
        'params': params or {},
        'rawparams': ' '.join(f'{key}={value}'
                              for key, value in (params or {}).items()),
        'action_raise_error': lambda message: (_ for _ in ()).throw(
            ValueError(message)),
        'action_respond_info': lambda message: 'INFO ' + message,
    }
    script = ENV.from_string(macro(path, name)).render(context)
    return [line.strip() for line in script.splitlines()
            if line.strip() and not line.lstrip().startswith('#')]


def model_config(model, cartographer=False):
    """Read model and shared includes in the order used by the installed profile."""
    config = configparser.RawConfigParser(
        strict=False, inline_comment_prefixes=('#',))

    def read(path):
        source = configparser.RawConfigParser(
            strict=False, inline_comment_prefixes=('#',))
        with (ROOT / path).open() as handle:
            source.read_file(handle)
        for section in source.sections():
            if section.startswith('include '):
                read(section.removeprefix('include '))
            else:
                if not config.has_section(section):
                    config.add_section(section)
                for key, value in source[section].items():
                    config[section][key] = value

    read(f'models/k2-{model}.cfg')
    if cartographer:
        # The enabled local override includes the installed model-specific file.
        read(f'models/cartographer-k2-{model}.cfg')
    return config


def printer(model, homed='xyz', cartographer=False):
    config = model_config(model, cartographer)
    separation = {
        name.removeprefix('variable_'): ast.literal_eval(value)
        for name, value in config['gcode_macro _SEPARATE_FROM_PRINT'].items()
        if name.startswith('variable_')
    }
    # Represent configfile.settings with the types returned by the corresponding
    # Klipper config accessors; only options read by the rendered macros need
    # typed values. Unspecified driver defaults are derived below.
    settings = {section: dict(config[section]) for section in config.sections()}
    numeric_options = {
        'k2_homing_sequence': ('probe_max_temperature', 'clearance'),
        'prtouch': ('touch_temperature',),
        'printer': ('max_z_velocity', 'max_velocity', 'max_accel',
                    'square_corner_velocity', 'minimum_cruise_ratio'),
        'z_align': ('rise_slow_speed',),
        'k2_print_warmup': ('max_chamber_target', 'active_chamber_heat_threshold',
                            'idle_chamber_exhaust_target', 'chamber_exhaust_headroom'),
        'heater_bed': ('min_temp', 'max_temp'),
        'heater_generic chamber_heater': ('max_temp',),
        'temperature_fan chamber_fan': ('max_temp',),
        'extruder': ('min_temp', 'max_temp'),
        'box': ('pause_retract_length', 'pause_retract_speed',
                'pause_standby_temperature', 'service_park_lift',
                'service_park_z_speed', 'manual_purge_max_length'),
        'bed_mesh': ('horizontal_move_z', 'adaptive_margin'),
        'extended_zone_transform': ('standard_y_max',),
    }
    for section, keys in numeric_options.items():
        for key in keys:
            settings[section][key] = config.getfloat(section, key)

    def point(section, key, convert=float):
        return tuple(convert(value.strip()) for value in config[section][key].split(','))

    for key in ('mesh_min', 'mesh_max', 'zero_reference_position'):
        settings['bed_mesh'][key] = point('bed_mesh', key)
    settings['bed_mesh']['probe_count'] = point('bed_mesh', 'probe_count', int)
    settings['resonance_tester']['probe_points'] = (
        point('resonance_tester', 'probe_points'),)
    # klippy/extras/heaters.py defaults to 170 C; k2_homing_sequence.py derives
    # the service speed from the slower configured XY homing speed.
    settings['extruder']['min_extrude_temp'] = config.getfloat(
        'extruder', 'min_extrude_temp', fallback=170.)
    # Native ExtruderStepper registers both configured values and its defaults.
    settings['extruder']['pressure_advance'] = config.getfloat(
        'extruder', 'pressure_advance', fallback=0.)
    settings['extruder']['pressure_advance_smooth_time'] = config.getfloat(
        'extruder', 'pressure_advance_smooth_time', fallback=.040)
    settings['k2_homing_sequence']['xy_service_speed'] = config.getfloat(
        'k2_homing_sequence', 'xy_service_speed', fallback=min(
            config.getfloat('stepper_' + axis, 'homing_speed') for axis in 'xy'))
    maximum = {axis: config.getfloat('stepper_' + axis, 'position_max')
               for axis in 'xyz'}
    minimum = {axis: config.getfloat('stepper_' + axis, 'position_min')
               for axis in 'xyz'}
    center = point('prtouch', 'home_xy')
    return {
        'gcode': {'commands': {'PREPARE_PRINT_Z': {}}},
        'configfile': {'settings': settings},
        'toolhead': {'homed_axes': homed,
                     'position': {'x': center[0], 'y': center[1], 'z': 10},
                     'axis_minimum': minimum, 'axis_maximum': maximum},
        'heater_bed': {'temperature': 25, 'target': 0},
        'extruder': {'temperature': 25, 'target': 0,
                     'can_extrude': False},
        'virtual_sdcard': {'file_path': ''},
        'cartographer': {'mcu': {'data_error': None}},
        'pause_resume': {'is_paused': False},
        'print_stats': {'state': 'printing'},
        'fan': {'speed': .5},
        'gcode_macro _SEPARATE_FROM_PRINT': separation,
        'gcode_macro PARK': {'minimum_z': config.getint('gcode_macro PARK', 'variable_minimum_z')},
    }


class MacroRenderingTests(unittest.TestCase):
    def test_indexed_slicer_fan_dispatch_for_both_models(self):
        def dispatch(device, command, params):
            script = render('macros.cfg', command, device, params)
            self.assertEqual(len(script), 1)
            helper, *args = script[0].split()
            self.assertEqual(helper, '_SET_SLICER_FAN')
            return render('macros.cfg', helper, device,
                          dict(arg.split('=', 1) for arg in args))

        for model in ('plus', 'pro'):
            device = printer(model)
            config = model_config(model)
            self.assertIn('fan', config)
            self.assertIn('fan_generic auxiliary_fan', config)
            self.assertIn('temperature_fan_manual_floor chamber_fan', config)
            for command, params, expected in (
                ('M106', {}, 'M106.1 S255.0'),
                ('M106', {'S': '125.5'}, 'M106.1 S125.5'),
                ('M106', {'P': '0', 'S': '0'}, 'M106.1 S0.0'),
                ('M107', {}, 'M107.1'),
                ('M107', {'P': '0'}, 'M107.1'),
                ('M106', {'P': '2'}, 'SET_FAN_SPEED FAN=auxiliary_fan SPEED=1.0'),
                ('M106', {'P': '2', 'S': '204'}, 'SET_FAN_SPEED FAN=auxiliary_fan SPEED=0.8'),
                ('M106', {'P': '2', 'S': '0'}, 'SET_FAN_SPEED FAN=auxiliary_fan SPEED=0.0'),
                ('M107', {'P': '2'}, 'SET_FAN_SPEED FAN=auxiliary_fan SPEED=0.0'),
                ('M106', {'P': '1', 'S': '51'}, 'SET_TEMPERATURE_FAN_MANUAL_SPEED TEMPERATURE_FAN=chamber_fan SPEED=0.2'),
                ('M106', {'P': '3'}, 'SET_TEMPERATURE_FAN_MANUAL_SPEED TEMPERATURE_FAN=chamber_fan SPEED=1.0'),
                ('M106', {'P': '3', 'S': '0'}, 'SET_TEMPERATURE_FAN_MANUAL_SPEED TEMPERATURE_FAN=chamber_fan SPEED=0.0'),
                ('M107', {'P': '1'}, 'SET_TEMPERATURE_FAN_MANUAL_SPEED TEMPERATURE_FAN=chamber_fan SPEED=0.0'),
                ('M107', {'P': '3'}, 'SET_TEMPERATURE_FAN_MANUAL_SPEED TEMPERATURE_FAN=chamber_fan SPEED=0.0'),
            ):
                with self.subTest(model=model, command=command, params=params):
                    self.assertEqual(dispatch(device, command, params), [expected])
            for command in ('M106', 'M107'):
                for index in ('-1', '4', '2.5', 'bad', '', 'nan', 'inf'):
                    with self.subTest(model=model, command=command, index=index):
                        with self.assertRaisesRegex(ValueError, 'Unsupported fan index'):
                            dispatch(device, command, {'P': index})
            # Traditional parsing may turn textual non-finite values into keys.
            for command in ('M106', 'M107'):
                for params in ({'M': '106', 'SNAN': ''},
                               {'M': '106', 'PINF': ''},
                               {'M': '106', 'S': '1', 'E': '309'}):
                    with self.subTest(model=model, command=command, params=params):
                        with self.assertRaisesRegex(ValueError, 'Unsupported M106/M107 parameter'):
                            dispatch(device, command, params)
            for speed in ('-1', '256', 'bad', '', 'nan', 'inf', '-inf'):
                with self.subTest(model=model, speed=speed):
                    with self.assertRaisesRegex(ValueError, 'Fan speed S must'):
                        dispatch(device, 'M106', {'S': speed})

    def test_pause_resume_keeps_existing_fan_control(self):
        for model in ('plus', 'pro'):
            with self.subTest(model=model):
                device = printer(model)
                device['fan_generic auxiliary_fan'] = {'speed': 0.8}
                device['fan']['speed'] = 0.4
                pause = render('macros.cfg', 'PAUSE', device)
                self.assertIn('SET_GCODE_VARIABLE MACRO=PAUSE VARIABLE=part_cooling VALUE=0.4', pause)
                self.assertIn('SET_GCODE_VARIABLE MACRO=PAUSE VARIABLE=auxiliary_cooling VALUE=0.8', pause)
                self.assertIn('M107', pause)
                self.assertIn('SET_FAN_SPEED FAN=auxiliary_fan SPEED=0', pause)
                device['pause_resume']['is_paused'] = True
                device['gcode_macro PAUSE'] = dict(nozzle_target=0,
                    part_cooling=0.4, auxiliary_cooling=0.8)
                resume = render('macros.cfg', 'RESUME', device)
                self.assertIn('M106 S102', resume)
                self.assertIn('SET_FAN_SPEED FAN=auxiliary_fan SPEED=0.8', resume)
                self.assertFalse(any('TEMPERATURE_FAN_MANUAL_SPEED' in line
                                     for line in pause + resume))

    def test_model_profiles_supply_real_macro_limits(self):
        for model, limits, center, temperature in (
                ('plus', (352.5, 400., 352.5), 175., 350.),
                ('pro', (302., 302., 302.5), 150., 300.)):
            with self.subTest(model=model):
                device = printer(model)
                head = device['toolhead']
                settings = device['configfile']['settings']
                self.assertEqual(tuple(head['axis_maximum'][a] for a in 'xyz'), limits)
                self.assertEqual((head['position']['x'], head['position']['y']),
                                 (center, center))
                self.assertEqual(settings['extruder']['max_temp'], temperature)
                self.assertEqual('z_tilt' in settings, model == 'plus')
                self.assertEqual(settings['box']['pause_retract_length'], 2.)
                self.assertEqual(settings['box']['pause_retract_speed'], 360.)
                self.assertEqual(settings['box']['pause_standby_temperature'], 140.)
                device['extruder'].update(target=220, can_extrude=True)
                pause = render('macros.cfg', 'PAUSE', device)
                self.assertIn('M104 S140.0', pause)
                self.assertIn('G1 E-2.0 F360.0', pause)
                params = {'BED_TEMP': '60', 'EXTRUDER_TEMP': str(temperature)}
                self.assertIn(f'M109 S{temperature}',
                              render('macros.cfg', 'START_PRINT', device, params))
                params['EXTRUDER_TEMP'] = str(temperature + 1)
                with self.assertRaisesRegex(ValueError, 'valid EXTRUDER_TEMP'):
                    render('macros.cfg', 'START_PRINT', device, params)

    def test_canonical_chamber_fan_preserves_exhaust_and_heater_controls(self):
        for model in ('plus', 'pro'):
            for cartographer in (False, True):
                with self.subTest(model=model, cartographer=cartographer):
                    device = printer(model, cartographer=cartographer)
                    settings = device['configfile']['settings']
                    floor = settings['temperature_fan_manual_floor chamber_fan']
                    self.assertEqual(floor['manual_fan'], 'chamber_exhaust_fan')
                    self.assertIn('chamber_heater_circulation_fan chamber_heater_fan',
                                  settings)
                    for target, exhaust, heater in ((0, 35, 0), (35, 35, 0),
                                                     (50, 52, 50)):
                        commands = render('macros.cfg', 'M141', device, {'S': target})
                        self.assertEqual(commands, [
                            f'SET_TEMPERATURE_FAN_TARGET TEMPERATURE_FAN=chamber_fan TARGET={float(exhaust)}',
                            f'SET_HEATER_TEMPERATURE HEATER=chamber_heater TARGET={float(heater) if heater else 0}',
                        ])
                    self.assertIn('WAIT_FOR_CHAMBER TARGET=50.0',
                                  render('macros.cfg', 'M191', device, {'S': 50}))
                    cleanup = render('macros.cfg', 'PRINT_CLEANUP', device)
                    self.assertIn('SET_TEMPERATURE_FAN_TARGET TEMPERATURE_FAN=chamber_fan TARGET=0', cleanup)

    def test_file_start_routes_filament_source_for_both_models(self):
        for model in ('plus', 'pro'):
            for source in ('AUTO', 'EXTERNAL'):
                with self.subTest(model=model, source=source):
                    device = printer(model)
                    device['box'] = {'boxes': [] if source == 'EXTERNAL' else [{}]}
                    device['virtual_sdcard']['file_path'] = 'object.gcode'
                    params = {'BED_TEMP': '60', 'EXTRUDER_TEMP': '220',
                              'FILAMENT_SOURCE': source}
                    commands = render('macros.cfg', 'START_PRINT', device, params)
                    self.assertLess(
                        commands.index(f'CFS_READ_PRINT_SETTINGS SOURCE={source}'),
                        commands.index('HOME_FOR_PRINT'))

    def test_idle_timeout_preserves_paused_print(self):
        for model in ('plus', 'pro'):
            profile = configparser.RawConfigParser(
                strict=False, inline_comment_prefixes=('#',))
            profile.read(ROOT / 'models' / ('k2-' + model + '.cfg'))
            self.assertEqual(profile['idle_timeout']['gcode'],
                             '_HANDLE_IDLE_TIMEOUT')
            device = printer(model)
            device['print_stats']['state'] = 'paused'
            device['pause_resume']['is_paused'] = True
            commands = render('macros.cfg', '_HANDLE_IDLE_TIMEOUT', device)
            self.assertEqual([line for line in commands
                              if not line.startswith('INFO ')], ['M104 S0'])

            device['gcode']['commands']['REPORT_IDLE_TIMEOUT'] = {}
            self.assertEqual(
                render('macros.cfg', '_HANDLE_IDLE_TIMEOUT', device),
                ['M104 S0', 'REPORT_IDLE_TIMEOUT ACTION=idle_paused'])

            device['print_stats']['state'] = 'standby'
            self.assertEqual(
                render('macros.cfg', '_HANDLE_IDLE_TIMEOUT', device),
                ['TURN_OFF_HEATERS', 'M84',
                 'REPORT_IDLE_TIMEOUT ACTION=idle_shutdown'])
            del device['gcode']['commands']['REPORT_IDLE_TIMEOUT']
            self.assertEqual(
                render('macros.cfg', '_HANDLE_IDLE_TIMEOUT', device)[:2],
                ['TURN_OFF_HEATERS', 'M84'])

    def test_both_models_load_shared_print_watch(self):
        for model in ('plus', 'pro'):
            with self.subTest(model=model):
                config = configparser.RawConfigParser(strict=False)
                config.read(ROOT / 'models' / ('k2-' + model + '.cfg'))
                self.assertIn('print_watch', config)
                self.assertNotIn('bed_inspection', config)

    def test_input_shaping_lowers_bed_before_resonance_motion(self):
        for model in ('plus', 'pro'):
            with self.subTest(model=model):
                device = printer(model)
                device['print_stats']['state'] = 'standby'
                commands = render('calibration.cfg', 'INPUT_SHAPING', device)
                self.assertEqual(commands,
                                 ['G90', f'G0 Z100.0 F{1800.0 if model == "plus" else 600.0}', 'SHAPER_CALIBRATE'])
                config = configparser.RawConfigParser(strict=False)
                config.read(ROOT / 'models' / ('k2-' + model + '.cfg'))
                point = config['resonance_tester']['probe_points'].split(',')
                self.assertGreaterEqual(float(point[2]), 100.)
                section = configparser.RawConfigParser(strict=False)
                section.read(ROOT / 'calibration.cfg')
                self.assertTrue(section['gcode_macro INPUT_SHAPING']
                                .getboolean('preserve_gcode_state'))

    def test_shared_z_sequence_on_both_models(self):
        for model in ('plus', 'pro'):
            with self.subTest(model=model):
                config = configparser.RawConfigParser(strict=False)
                config.read(ROOT / 'macros.cfg')
                self.assertNotIn('gcode_macro PREPARE_Z', config)
                profile = configparser.RawConfigParser(
                    strict=False, inline_comment_prefixes=('#',))
                profile.read(ROOT / 'models' / ('k2-' + model + '.cfg'))
                self.assertEqual(
                    profile['prtouch'].getfloat('touch_temperature'), 140.)
                self.assertNotIn('clean_fallback_temperature',
                                 profile['prtouch'])
                commands = render('macros.cfg', 'START_PRINT',
                                  printer(model),
                                  {'BED_TEMP': '70', 'EXTRUDER_TEMP': '220'})
                self.assertEqual(commands.count(
                    'PREPARE_PRINT_Z BED_TEMP=70.0 CHAMBER_TEMP=0.0 INITIAL_BED_TEMP=25'), 1)

    def test_standalone_z_tilt_passes_configured_bed_temperature(self):
        path = 'models/k2-plus.cfg'
        config = configparser.RawConfigParser(strict=False)
        config.read(ROOT / path)
        bed_temperature = config['gcode_macro Z_TILT_ADJUST'].getfloat(
            'variable_bed_temperature')
        self.assertEqual(bed_temperature, 40.)
        template = ENV.from_string(macro(path, 'Z_TILT_ADJUST'))
        for params, rawparams, expected in (
            ({}, '', 'PREPARE_Z TILT=1 BED_TEMP=40.0'),
            ({'BED_TEMP': '45'}, 'BED_TEMP=45', 'PREPARE_Z TILT=1 BED_TEMP=45'),
        ):
            with self.subTest(params=params):
                self.assertEqual(template.render(
                    params=params, rawparams=rawparams,
                    bed_temperature=bed_temperature).strip(), expected)

    def test_print_start_prepares_z_once_before_mesh(self):
        params = {'BED_TEMP': '70', 'EXTRUDER_TEMP': '220',
                  'CHAMBER_TEMP': '45'}
        for model in ('plus', 'pro'):
            for scanner in (False, True):
                for homed in ('', 'xy', 'xyz'):
                    with self.subTest(model=model, scanner=scanner,
                                      homed=homed):
                        self._check_print_start(model, scanner, homed, params)

    def test_print_start_resets_tuning_before_filament_checks(self):
        for model, accel, ratio in (('plus', 30000, 0.5), ('pro', 20000, 0.0)):
            with self.subTest(model=model):
                device = printer(model)
                device['virtual_sdcard']['file_path'] = 'cube.gcode'
                device['box'] = {}
                # Local limits must take precedence over the shipped values.
                device['configfile']['settings']['printer'].update(
                    max_velocity=620, square_corner_velocity=7)
                commands = render('macros.cfg', 'START_PRINT', device,
                                  {'BED_TEMP': '70', 'EXTRUDER_TEMP': '220'})
                resets = ['M220 S100', 'M221 S100',
                          'SET_PRESSURE_ADVANCE EXTRUDER=extruder ADVANCE=0.0 SMOOTH_TIME=0.04',
                          f'SET_VELOCITY_LIMIT VELOCITY=620 ACCEL={accel}.0 '
                          f'SQUARE_CORNER_VELOCITY=7 MINIMUM_CRUISE_RATIO={ratio}']
                self.assertEqual([line for line in commands if line.startswith(
                    ('M220 ', 'M221 ', 'SET_PRESSURE_ADVANCE ', 'SET_VELOCITY_LIMIT '))], resets)
                self.assertLess(commands.index(resets[-1]),
                                commands.index('CFS_READ_PRINT_SETTINGS SOURCE=AUTO'))

    def test_print_start_restores_configured_pressure_advance(self):
        params = {'BED_TEMP': '70', 'EXTRUDER_TEMP': '220'}
        for model in ('plus', 'pro'):
            for scanner in (False, True):
                with self.subTest(model=model, scanner=scanner):
                    device = printer(model, cartographer=scanner)
                    device['configfile']['settings']['extruder'].update(
                        pressure_advance=.025, pressure_advance_smooth_time=.055)
                    # Previous job's live values must not become the next baseline.
                    device['extruder'].update(pressure_advance=.09, smooth_time=.08)
                    expected = ('SET_PRESSURE_ADVANCE EXTRUDER=extruder '
                                'ADVANCE=0.025 SMOOTH_TIME=0.055')
                    for _ in range(2):
                        commands = render('macros.cfg', 'START_PRINT', device, params)
                        self.assertEqual([line for line in commands if
                                          line.startswith('SET_PRESSURE_ADVANCE ')],
                                         [expected])
                        self.assertLess(commands.index('M221 S100'),
                                        commands.index(expected))
                        device['extruder'].update(pressure_advance=.12, smooth_time=.1)
                    device['pause_resume']['is_paused'] = True
                    device['gcode_macro PAUSE'] = dict(nozzle_target=0, part_cooling=0)
                    for name in ('PAUSE', 'RESUME', 'PRINT_CLEANUP'):
                        commands = render('macros.cfg', name, device)
                        self.assertFalse(any(line.startswith('SET_PRESSURE_ADVANCE ')
                                             for line in commands))

    def test_resume_keeps_saved_tuning(self):
        device = printer('plus')
        device['pause_resume']['is_paused'] = True
        device['gcode_macro PAUSE'] = dict(nozzle_target=0, part_cooling=0)
        commands = render('macros.cfg', 'RESUME', device)
        self.assertIn('RESUME_BASE', commands)
        self.assertFalse(any(line.startswith(('M220 ', 'M221 ', 'SET_VELOCITY_LIMIT '))
                             for line in commands))

    def test_print_start_resets_only_live_z_before_homing(self):
        for model in ('plus', 'pro'):
            for scanner in (False, True):
                for retry in (False, True):
                    with self.subTest(model=model, scanner=scanner, retry=retry):
                        device = printer(model, cartographer=scanner)
                        device['virtual_sdcard']['retrying_bed_inspection'] = retry
                        commands = render('macros.cfg', 'START_PRINT', device,
                                          {'BED_TEMP': '70', 'EXTRUDER_TEMP': '220'})
                        self.assertEqual([line for line in commands
                                          if line.startswith('SET_GCODE_OFFSET')],
                                         ['SET_GCODE_OFFSET Z=0'])
                        self.assertLess(commands.index('SET_GCODE_OFFSET Z=0'),
                                        commands.index('HOME_FOR_PRINT'))

    def test_pause_resume_and_cfs_macros_do_not_reset_live_z(self):
        for filename in ('macros.cfg', 'cfs.cfg'):
            config = configparser.RawConfigParser(strict=False)
            config.read(ROOT / filename)
            for section in config.sections():
                if not section.startswith('gcode_macro ') or section == 'gcode_macro START_PRINT':
                    continue
                with self.subTest(section=section):
                    self.assertNotIn('SET_GCODE_OFFSET', config[section]['gcode'])
                    self.assertNotRegex(config[section]['gcode'], r'(?im)^\s*START_PRINT\b')

    def test_print_start_always_uses_current_commands(self):
        for model in ('plus', 'pro'):
            with self.subTest(model=model):
                device = printer(model, homed='')
                # Startup must not select a legacy path from command discovery.
                del device['gcode']
                commands = render('macros.cfg', 'START_PRINT', device,
                                  {'BED_TEMP': '70', 'EXTRUDER_TEMP': '220'})
                home = commands.index('HOME_FOR_PRINT')
                self.assertEqual(commands[home + 1],
                                 'PREPARE_PRINT_Z BED_TEMP=70.0 CHAMBER_TEMP=0.0 INITIAL_BED_TEMP=25')
                self.assertFalse(any(line.startswith((
                    'HOME_IF_NEEDED ', 'G28', 'PRINT_WARMUP ', 'PREPARE_Z',
                    'TEMPERATURE_WAIT ')) for line in commands))
                self.assertEqual(commands[-1], 'REPORT_PRINTING')

    def test_print_start_forwards_preheat_actual_bed_snapshot(self):
        for model in ('plus', 'pro'):
            with self.subTest(model=model):
                device = printer(model, homed='')
                device['heater_bed'].update(temperature=68.5, target=70.)
                commands = render('macros.cfg', 'START_PRINT', device,
                                  {'BED_TEMP': '70', 'EXTRUDER_TEMP': '220'})
                self.assertLess(commands.index('M140 S70.0'),
                                commands.index('HOME_FOR_PRINT'))
                self.assertEqual(
                    commands[commands.index('HOME_FOR_PRINT') + 1],
                    'PREPARE_PRINT_Z BED_TEMP=70.0 CHAMBER_TEMP=0.0 INITIAL_BED_TEMP=68.5')
                profile = configparser.RawConfigParser(
                    strict=False, inline_comment_prefixes=('#',))
                profile.read(ROOT / 'models' / ('k2-' + model + '.cfg'))
                self.assertNotIn('soak_seconds', profile['k2_print_warmup'])
                self.assertEqual(profile['k2_print_warmup'].getfloat(
                    'high_soak_seconds'), 300.)

    def test_hot_print_start_delegates_cooldown_to_combined_homing(self):
        for model in ('plus', 'pro'):
            for homed in ('', 'xy', 'xyz'):
                for retry in (False, True):
                    with self.subTest(model=model, homed=homed, retry=retry):
                        device = printer(model, homed)
                        device['extruder'].update(temperature=220, target=220)
                        device['gcode']['commands']['HOME_FOR_PRINT'] = {}
                        device['virtual_sdcard']['retrying_bed_inspection'] = retry
                        commands = render('macros.cfg', 'START_PRINT', device,
                                          {'BED_TEMP': '70', 'EXTRUDER_TEMP': '220'})
                        home = commands.index('HOME_FOR_PRINT')
                        self.assertLess(commands.index('M104 S140.0'),
                                        commands.index('M140 S70.0'))
                        self.assertNotIn('M104 S0', commands)
                        self.assertEqual(commands.count('M104 S140.0'), 1)
                        self.assertLess(commands.index('M140 S70.0'), home)
                        self.assertEqual(commands[home + 1],
                                         'PREPARE_PRINT_Z BED_TEMP=70.0 CHAMBER_TEMP=0.0 INITIAL_BED_TEMP=25')
                        self.assertFalse(any(line.startswith((
                            'TEMPERATURE_WAIT ', 'HOME_IF_NEEDED ', 'G28'))
                            for line in commands))

    def test_cold_print_uses_configured_touch_temperature_before_homing(self):
        for model in ('plus', 'pro'):
            for scanner in (False, True):
                for homed in ('', 'xyz'):
                    with self.subTest(model=model, scanner=scanner, homed=homed):
                        device = printer(model, homed, cartographer=scanner)
                        settings = device['configfile']['settings']
                        settings['prtouch']['touch_temperature'] = 135.
                        commands = render('macros.cfg', 'START_PRINT', device,
                                          {'BED_TEMP': '70', 'EXTRUDER_TEMP': '220'})
                        self.assertLess(commands.index('M104 S135.0'),
                                        commands.index('M140 S70.0'))
                        self.assertLess(commands.index('M140 S70.0'),
                                        commands.index('HOME_FOR_PRINT'))
                        self.assertNotIn('M104 S0', commands)
                        self.assertIn('M109 S220.0', commands)
                        settings['prtouch']['touch_temperature'] = 151.
                        with self.assertRaisesRegex(ValueError, 'Z probe limit'):
                            render('macros.cfg', 'START_PRINT', device,
                                   {'BED_TEMP': '70', 'EXTRUDER_TEMP': '220'})

    def _check_print_start(self, model, scanner, homed, params):
        device = printer(model, homed, cartographer=scanner)
        device['box'] = {}
        commands = render('macros.cfg', 'START_PRINT', device, params)
        prepare = 'PREPARE_PRINT_Z BED_TEMP=70.0 CHAMBER_TEMP=45.0 INITIAL_BED_TEMP=25'
        self.assertEqual(commands.count(prepare), 1)
        self.assertFalse(any(line.startswith('PRINT_WARMUP')
                             for line in commands))
        self.assertEqual(commands[commands.index('HOME_FOR_PRINT') + 1],
                         prepare)
        mesh = '_PREPARE_PRINT_MESH'
        self.assertEqual(commands[commands.index(prepare) + 1], mesh)
        self.assertEqual(commands[commands.index(mesh) + 1:][:2],
                         ['PARK MIN_Z=5.0 LIFT=0', 'M109 S220.0'])
        self.assertEqual(commands[-2:],
                         ['PRINT_WATCH_START', 'REPORT_PRINTING'])
        self.assertLess(commands.index('M109 S220.0'),
                        commands.index('PRINT_WATCH_START'))

    def test_printing_message_follows_preparation(self):
        for model in ('plus', 'pro'):
            for scanner in (False, True):
                with self.subTest(model=model, scanner=scanner):
                    device = printer(model, cartographer=scanner)
                    device['gcode']['commands']['REPORT_PRINTING'] = {}
                    params = {'BED_TEMP': '60', 'EXTRUDER_TEMP': '220'}
                    commands = render('macros.cfg', 'START_PRINT', device, params)
                    self.assertEqual(commands[-2:],
                                     ['PRINT_WATCH_START', 'REPORT_PRINTING'])
                    self.assertEqual(commands.count('REPORT_PRINTING'), 1)
                    self.assertLess(commands.index('M109 S220.0'),
                                    commands.index('REPORT_PRINTING'))

    def test_print_mesh_selection_on_both_probes(self):
        # Captured from genuine CP 7.3.3.6465 and Orca 2.5.4 exports.
        # XY values independently cover positive first-layer extrusion moves,
        # including full-circle bounds of the encountered XY arcs.
        fixtures = json.loads((Path(__file__).parent / 'fixtures' /
                               'adaptive-print-bounds.json').read_text())
        for model in ('plus', 'pro'):
            for scanner in (False, True):
                # Use the same installed-profile fixture as every other macro test.
                device = printer(model, cartographer=scanner)
                mesh = device['configfile']['settings']['bed_mesh']
                mesh_min, mesh_max = mesh['mesh_min'], mesh['mesh_max']
                baseline = {'default': {'mesh_params': dict(zip(
                    ('min_x', 'min_y', 'max_x', 'max_y'),
                    (*mesh_min, *mesh_max)))}}
                full = 'BED_MESH_CALIBRATE' + (' Z_PREPARED=1' if scanner else '')
                if scanner:
                    count = '7,8' if model == 'plus' else '5,6'
                    partial = (full + ' MESH_MIN=15.0,29.0 MESH_MAX=85.0,110.0'
                               f' PROBE_COUNT={count} SAVE_PROFILE=0')
                    limit, narrow_y = (290, 22) if model == 'plus' else (274, 15)
                    narrow = (full + f' MESH_MIN=15.0,29.0 MESH_MAX=26.0,{float(limit)}'
                              f' PROBE_COUNT=4,{narrow_y} SAVE_PROFILE=0')
                else:
                    count_y = 4 if model == 'plus' else 5
                    partial = (full + ' MESH_MIN=5.0,20.0 MESH_MAX=85.0,110.0'
                               f' PROBE_COUNT=4,{count_y} SAVE_PROFILE=0')
                    narrow_y = 9 if model == 'plus' else 11
                    narrow = (full + ' MESH_MIN=5.0,20.0 MESH_MAX=26.0,290.0'
                              f' PROBE_COUNT=4,{narrow_y} SAVE_PROFILE=0')
                bounds = {'PRINT_MIN': '15,30', 'PRINT_MAX': '75,100'}
                no_mesh = 'INFO Measuring the full bed: no valid saved full-bed mesh.'
                no_bounds = ('INFO Measuring the full bed: no valid first-layer '
                             'bounds from START_PRINT.')
                for calibrate, profiles, area, expected in (
                    (False, baseline, {}, ['BED_MESH_PROFILE LOAD=default']),
                    (False, baseline, bounds, ['BED_MESH_PROFILE LOAD=default']),
                    (True, baseline, bounds, [partial]),
                    (True, baseline, {'PRINT_MIN': '15,30', 'PRINT_MAX': '16,280'}, [narrow]),
                    (False, {}, {}, [no_mesh, full]),
                    (True, {}, bounds, [no_mesh, full]),
                    (True, {'default': {'mesh_params': {
                        'min_x': 20., 'min_y': 20., 'max_x': 80., 'max_y': 80.,
                    }}}, bounds, [no_mesh, full]),
                    (True, baseline, {}, [no_bounds, full]),
                    (True, baseline, {'PRINT_MIN': '15,30'}, [no_bounds, full]),
                    (True, baseline, {'PRINT_MIN': 'bad,30', 'PRINT_MAX': '75,100'}, [no_bounds, full]),
                    (True, baseline, {'PRINT_MIN': '15,30,40', 'PRINT_MAX': '75,100'}, [no_bounds, full]),
                    (True, baseline, {'PRINT_MIN': 'nan,30', 'PRINT_MAX': '75,100'}, [no_bounds, full]),
                    (True, baseline, {'PRINT_MIN': '15,30', 'PRINT_MAX': 'inf,100'}, [no_bounds, full]),
                    (True, baseline, {'PRINT_MIN': '75,30', 'PRINT_MAX': '15,100'}, [no_bounds, full]),
                    (True, baseline, {'PRINT_MIN': '15,30', 'PRINT_MAX': '15,100'}, [no_bounds, full]),
                    (True, baseline, {'PRINT_MIN': '400,400', 'PRINT_MAX': '450,450'}, [no_bounds, full]),
                ):
                    with self.subTest(model=model, scanner=scanner,
                                      calibrate=calibrate, area=area):
                        device['bed_mesh'] = {'profiles': profiles}
                        # Legacy metadata must not override the slicer pair.
                        device['virtual_sdcard'].update(
                            calibrate=calibrate, print_bounds=(15, 30, 75, 100))
                        start = render('macros.cfg', 'START_PRINT', device, {
                            'BED_TEMP': '70', 'EXTRUDER_TEMP': '220', **area})
                        mesh_cmd = next(line for line in start
                                        if line.startswith('_PREPARE_PRINT_MESH'))
                        mesh_params = dict(item.split('=', 1)
                                           for item in mesh_cmd.split()[1:])
                        self.assertEqual(
                            render('macros.cfg', '_PREPARE_PRINT_MESH',
                                   device, mesh_params), expected)

                for fixture in (f for f in fixtures if f['model'] == model):
                    with self.subTest(model=model, scanner=scanner,
                                      slicer=fixture['slicer'], case=fixture['case']):
                        sliced_params = dict(item.split('=', 1) for item in
                                             fixture['start_print'].split()[1:])
                        device['bed_mesh'] = {'profiles': baseline}
                        device['virtual_sdcard']['calibrate'] = True
                        start = render('macros.cfg', 'START_PRINT', device, sliced_params)
                        mesh_cmd = next(line for line in start
                                        if line.startswith('_PREPARE_PRINT_MESH'))
                        mesh_params = dict(item.split('=', 1)
                                           for item in mesh_cmd.split()[1:])
                        commands = render('macros.cfg', '_PREPARE_PRINT_MESH',
                                          device, mesh_params)
                        self.assertEqual(len(commands), 1)
                        actual_mesh = dict(item.split('=', 1)
                                           for item in commands[0].split()[1:])
                        self.assertEqual(actual_mesh['SAVE_PROFILE'], '0')
                        self.assertEqual(actual_mesh.get('Z_PREPARED'),
                                         '1' if scanner else None)
                        lower = tuple(map(float, actual_mesh['MESH_MIN'].split(',')))
                        upper = tuple(map(float, actual_mesh['MESH_MAX'].split(',')))
                        observed = fixture['first_layer_xy']
                        for axis in (0, 1):
                            # The scanner may not physically reach the entire
                            # print area, even when probing its full saved grid.
                            self.assertLessEqual(lower[axis],
                                                 max(mesh_min[axis], observed[axis]))
                            self.assertGreaterEqual(upper[axis],
                                                    min(mesh_max[axis], observed[axis + 2]))
                            self.assertGreaterEqual(lower[axis], mesh_min[axis])
                            self.assertLessEqual(upper[axis], mesh_max[axis])
                        if scanner:
                            scan = render('cartographer-macros.cfg', 'BED_MESH_CALIBRATE',
                                          device, actual_mesh)
                            forwarded = next(line for line in scan
                                             if line.startswith('_RUN_CARTOGRAPHER_MESH'))
                            scan_params = dict(item.split('=', 1)
                                               for item in forwarded.split()[1:])
                            self.assertEqual(scan_params, {
                                key: value for key, value in actual_mesh.items()
                                if key != 'Z_PREPARED'
                            })
                        self.assertEqual(device['bed_mesh']['profiles'], baseline)

    def test_auto_scrub_profiles_and_cartographer_reference(self):
        for model, size, bounds, zone in (
                ('plus', 350, (173, 223, 353, 356), (355, 400, 132, 230)),
                ('pro', 300, (145, 195, 304.5, 307.5), (302, 331, 123, 210))):
            profile = configparser.RawConfigParser(
                strict=False, inline_comment_prefixes=('#',))
            profile.read(ROOT / 'models' / ('k2-' + model + '.cfg'))
            probe = profile['prtouch']
            self.assertTrue(probe.getboolean('auto_scrub'))
            self.assertEqual(probe.getfloat('scrub_speed'), 100.)
            self.assertEqual(tuple(probe.getfloat('scrub_' + option)
                                   for option in ('x_start', 'x_end',
                                                  'y_min', 'y_max')), bounds)
            route = profile['extended_zone_transform']
            self.assertEqual(tuple(route.getfloat(option) for option in (
                'standard_y_max', 'extended_y_max', 'safe_x_min',
                'safe_x_max')), zone)
            self.assertLess(size - bounds[1], zone[2])
            device = printer(model, cartographer=True)
            device['print_stats']['state'] = 'standby'
            ref = size / 2
            commands = render('cartographer-macros.cfg',
                              'CARTOGRAPHER_NOZZLE_CALIBRATE', device)
            self.assertEqual(commands[commands.index('G28 X Y Z') + 1:-1], [
                f'G1 Z5.0 F{600.0 if model == "plus" else 300.0}',
                f'G1 X{ref} Y{ref} F7200.0',
                'HOME_Z_PRECISE CURRENT_XY=1 CLEAN=1 SCAN_REFERENCE=1',
                'CARTOGRAPHER_SCAN_CALIBRATE METHOD=reference'])
            self.assertEqual(render('cartographer-macros.cfg',
                                    'BED_MESH_CALIBRATE', device,
                                    {'METHOD': 'tap'}),
                             ['_RUN_CARTOGRAPHER_MESH METHOD=tap'])

    def test_scanner_mesh_reference_is_session_only(self):
        for model in ('plus', 'pro'):
            for prepared in (False, True):
                with self.subTest(model=model, prepared=prepared):
                    device = printer(model, cartographer=True)
                    device['gcode_move'] = {'homing_origin': dict(x=0, y=0, z=0)}
                    device['heater_bed'] = dict(target=60, temperature=60)
                    params = {'Z_PREPARED': '1'} if prepared else {}
                    mesh = render('cartographer-macros.cfg',
                                  'BED_MESH_CALIBRATE', device, params)
                    self.assertIn('_CARTOGRAPHER_NOZZLE_PREPARE_SCAN', mesh)
                    calibration = render('cartographer-macros.cfg',
                                         '_CARTOGRAPHER_NOZZLE_PREPARE_SCAN',
                                         device)
                    self.assertEqual(calibration[-1],
                                     'CARTOGRAPHER_SCAN_CALIBRATE METHOD=reference_runtime')
                    self.assertFalse(any('SAVE_CONFIG' in line for line in calibration))
                    device['print_stats']['state'] = 'standby'
                    commissioning = render('cartographer-macros.cfg',
                                           'CARTOGRAPHER_NOZZLE_CALIBRATE', device)
                    self.assertIn('CARTOGRAPHER_SCAN_CALIBRATE METHOD=reference',
                                  commissioning)
                    self.assertIn('SAVE_CONFIG', commissioning[-1])

    def test_scanner_prepares_standalone_z_only(self):
        device = printer('plus', cartographer=True)
        standalone = render('cartographer-macros.cfg',
                            'BED_MESH_CALIBRATE', device)
        prepared = render('cartographer-macros.cfg',
                          'BED_MESH_CALIBRATE', device,
                          {'Z_PREPARED': '1'})
        self.assertEqual(standalone,
                         ['PREPARE_Z SCAN_REFERENCE=1',
                          '_CARTOGRAPHER_NOZZLE_PREPARE_SCAN',
                          '_RUN_CARTOGRAPHER_MESH'])
        self.assertEqual(prepared,
                         ['_CARTOGRAPHER_NOZZLE_PREPARE_SCAN',
                          '_RUN_CARTOGRAPHER_MESH'])

    def test_scanner_forwards_settings_and_announces_measurement(self):
        device = printer('plus', cartographer=True)
        for method, verb in [('scan', 'Scanning'), ('tap', 'Measuring')]:
            with self.subTest(method=method):
                params = {'METHOD': method, 'PROFILE': 'test'}
                expected_args = f'METHOD={method} PROFILE=test'
                commands = render('cartographer-macros.cfg',
                                  'BED_MESH_CALIBRATE', device,
                                  dict(params, Z_PREPARED='1'))
                self.assertEqual(commands[-1],
                                 f'_RUN_CARTOGRAPHER_MESH {expected_args}')
                self.assertEqual(
                    render('cartographer-macros.cfg',
                           '_RUN_CARTOGRAPHER_MESH', device, params),
                    [f'INFO {verb} the bed surface to build the bed mesh.',
                     f'_CARTOGRAPHER_MESH_BASE {expected_args}'])

    def test_print_start_reuses_mesh_clearance(self):
        for model in ('plus', 'pro'):
            device = printer(model, cartographer=True)
            settings = device['configfile']['settings']
            clearance = settings['k2_homing_sequence']['clearance']
            self.assertEqual(clearance, 5.0)
            self.assertEqual(settings['bed_mesh']['horizontal_move_z'], clearance)
            device['box'] = {}
            for z, minimum in ((clearance, clearance), (10, clearance), (3, 7.0)):
                with self.subTest(model=model, z=z, minimum=minimum):
                    settings['k2_homing_sequence']['clearance'] = minimum
                    start = render('macros.cfg', 'START_PRINT', device,
                                   {'BED_TEMP': '70', 'EXTRUDER_TEMP': '220'})
                    park = start[start.index('_PREPARE_PRINT_MESH') + 1]
                    device['toolhead']['position']['z'] = z
                    device['gcode_move'] = {'gcode_position': {'z': z}}
                    params = dict(arg.split('=') for arg in park.split()[1:])
                    moves = render('macros.cfg', 'PARK', device, params)
                    self.assertEqual(moves[-2:], ['BOX_GO_TO_WASTEBIN', 'M400'])
                    expected = ['G1 Z7.0'] if z < minimum else []
                    self.assertEqual([line.split(' F')[0] for line in moves
                                      if line.startswith('G1 Z')], expected)

    def test_park_lifts_in_gcode_coordinates_with_z_offset(self):
        device = printer('plus')
        device['box'] = {}
        device['toolhead'].update(
            position={'z': 344}, axis_maximum={'z': 350})
        device['gcode_move'] = {'gcode_position': {'z': 342}}
        device['configfile']['settings']['box'] = {
            'service_park_lift': 5, 'service_park_z_speed': 600}
        commands = render('macros.cfg', 'PARK', device)
        self.assertIn('G1 Z347.0 F600', commands)
        self.assertLess(commands.index('G90'),
                        commands.index('BOX_GO_TO_WASTEBIN'))

    def test_cancel_park_lowers_bed_without_xy_travel(self):
        for model in ('plus', 'pro'):
            with self.subTest(model=model):
                device = printer(model)
                device['box'] = {}
                device['toolhead'].update(
                    position={'z': 5})
                device['gcode_move'] = {'gcode_position': {'z': 3}}
                commands = render('macros.cfg', 'PARK', device,
                                  {'LOCATION': 'HERE', 'MIN_Z': '100',
                                   'LIFT': '10'})
                self.assertEqual(commands, ['G90', 'G1 Z13.0 F300.0', f'G1 Z98.0 F{1800.0 if model == "plus" else 600.0}', 'M400'])

    def test_clear_park_uses_custom_limit_and_never_raises_the_bed(self):
        device = printer('pro')
        settings = device['configfile']['settings']
        settings['printer']['max_z_velocity'] = 8
        settings['box'].update(service_park_lift=5, service_park_z_speed=300)
        for start in (20, 100, 150):
            device['toolhead']['position']['z'] = start
            device['gcode_move'] = {'gcode_position': {'z': start - 2}}
            commands = render('macros.cfg', 'PARK', device,
                              {'LOCATION': 'HERE', 'MIN_Z': '100', 'LIFT': '0'})
            moves = [line for line in commands if line.startswith('G1')]
            self.assertEqual(moves, ['G1 Z98.0 F480'] if start < 100 else [])

    def test_input_shaping_uses_slow_rise_from_below_test_height(self):
        device = printer('pro')
        device['print_stats']['state'] = 'standby'
        device['toolhead']['position']['z'] = 150
        self.assertIn('G0 Z100.0 F300.0',
                      render('calibration.cfg', 'INPUT_SHAPING', device))

    def test_custom_park_height_applies_to_finish_cancel_and_purge(self):
        device = printer('plus')
        device['gcode_macro PARK']['minimum_z'] = 85
        device['gcode_macro _SEPARATE_FROM_PRINT']['clearance'] = 12
        device['box'] = {}
        device['print_stats']['state'] = 'standby'
        device['extruder']['can_extrude'] = True
        device['filament_switch_sensor filament_sensor'] = {'filament_detected': True}
        device['configfile']['settings']['box']['manual_purge_max_length'] = 100
        for macro in ('_PARK_FINISHED_PRINT', '_PARK_AFTER_PRINT'):
            commands = render('macros.cfg', macro, device, {'SERVICE': 1})
            self.assertTrue(any('MIN_Z=85' in command for command in commands))
        self.assertIn('PARK MIN_Z=85 LIFT=12',
                      render('macros.cfg', 'PURGE_FILAMENT', device))
        device['toolhead']['axis_maximum']['z'] = 84
        with self.assertRaisesRegex(ValueError, 'Z clearance'):
            render('macros.cfg', 'PURGE_FILAMENT', device)

    def test_cancel_park_does_not_move_with_unknown_z(self):
        device = printer('plus', homed='xy')
        commands = render('macros.cfg', 'PARK', device,
                          {'LOCATION': 'HERE', 'MIN_Z': '100', 'LIFT': '10'})
        self.assertEqual(commands, [])

    def test_wastebin_park_refuses_insufficient_z_clearance(self):
        device = printer('plus')
        device['box'] = {}
        device['toolhead'].update(
            position={'z': 348}, axis_maximum={'z': 350})
        device['gcode_move'] = {'gcode_position': {'z': 348}}
        device['configfile']['settings']['box'] = {
            'service_park_lift': 5, 'service_park_z_speed': 600}
        commands = render('macros.cfg', 'PARK', device)
        self.assertNotIn('BOX_GO_TO_WASTEBIN', commands)
        self.assertIn('INFO Insufficient Z clearance to cross the bed',
                      commands)

    def test_manual_exhaust_resets_at_shared_job_boundaries(self):
        reset = 'SET_TEMPERATURE_FAN_MANUAL_SPEED TEMPERATURE_FAN=chamber_fan SPEED=0'
        target = 'SET_TEMPERATURE_FAN_TARGET TEMPERATURE_FAN=chamber_fan TARGET=0'
        for model in ('plus', 'pro'):
            for cartographer in (False, True):
                for cfs in (False, True):
                    with self.subTest(model=model, cartographer=cartographer, cfs=cfs):
                        device = printer(model, cartographer=cartographer)
                        device['fan_generic auxiliary_fan'] = {'speed': 0.8}
                        device['virtual_sdcard']['file_path'] = 'object.gcode'
                        device['box'] = {'boxes': [{}] if cfs else [],
                                         'data_ready': True,
                                         'unload_after_print_enabled': cfs,
                                         'loaded_slot': 1 if cfs else 16,
                                         'slots': [{'index': 1, 'external': False},
                                                   {'index': 16, 'external': True}]}
                        device['heaters'] = {'available_heaters': [
                            'extruder', 'heater_bed', 'heater_generic chamber_heater']}
                        start = render('macros.cfg', 'START_PRINT', device,
                                       {'BED_TEMP': '60', 'EXTRUDER_TEMP': '220'})
                        self.assertEqual(start.count(reset), 1)
                        self.assertLess(start.index(reset), start.index('CFS_READ_PRINT_SETTINGS SOURCE=AUTO'))
                        self.assertLess(start.index(reset), start.index('HOME_FOR_PRINT'))
                        self.assertNotIn(target, start)
                        end = render('macros.cfg', 'END_PRINT', device)
                        cleanup = next(line for line in end if line.startswith('PRINT_CLEANUP '))
                        keep_hot = '1' if cfs else '0'
                        self.assertEqual(cleanup, 'PRINT_CLEANUP KEEP_NOZZLE_HOT=' + keep_hot)
                        self.assertNotIn(reset, end)
                        cleanup_script = render('macros.cfg', 'PRINT_CLEANUP', device,
                                                {'KEEP_NOZZLE_HOT': keep_hot})
                        self.assertEqual(cleanup_script.count(reset), 1)
                        self.assertLess(cleanup_script.index(target), cleanup_script.index(reset))
                        self.assertLess(cleanup_script.index(reset), cleanup_script.index('M107'))
                        for paused in (False, True):
                            device['print_stats']['state'] = 'paused' if paused else 'printing'
                            device['pause_resume']['is_paused'] = paused
                            cancel = render('macros.cfg', 'CANCEL_PRINT', device)
                            self.assertEqual(cancel.count('PRINT_CLEANUP'), 1)
                            self.assertNotIn(reset, cancel)
                        # Error handling uses exactly the same shared cleanup.
                        self.assertEqual(model_config(model)['virtual_sdcard']['on_error_gcode'],
                                         'PRINT_CLEANUP')
                        device['gcode_macro PAUSE'] = dict(nozzle_target=0,
                            part_cooling=0.4, auxiliary_cooling=0.8)
                        self.assertNotIn(reset, render('macros.cfg', 'RESUME', device))
                        device['pause_resume']['is_paused'] = False
                        device['print_stats']['state'] = 'printing'
                        self.assertNotIn(reset, render('macros.cfg', 'PAUSE', device))
                        # A custom profile without the manual floor must still start
                        # and clean up without calling an unregistered fan command.
                        del device['configfile']['settings']['temperature_fan_manual_floor chamber_fan']
                        self.assertNotIn(reset, render('macros.cfg', 'START_PRINT', device,
                                                      {'BED_TEMP': '60', 'EXTRUDER_TEMP': '220'}))
                        cleanup_script = render('macros.cfg', 'PRINT_CLEANUP', device)
                        self.assertNotIn(reset, cleanup_script)
                        self.assertIn(target, cleanup_script)

    def test_terminal_cleanup_clears_excluded_objects_before_motion(self):
        reset = 'EXCLUDE_OBJECT_DEFINE RESET=1'
        for model in ('plus', 'pro'):
            with self.subTest(model=model):
                config = model_config(model)
                self.assertIn('exclude_object', config)
                self.assertEqual(config['virtual_sdcard']['on_error_gcode'],
                                 'PRINT_CLEANUP')
                device = printer(model)
                device['heaters'] = {'available_heaters': ['extruder', 'heater_bed']}
                device['exclude_object'] = {
                    'current_object': 'cube', 'excluded_objects': ['cube']}
                device['box'] = {'unload_after_print_enabled': False,
                                 'data_ready': True}
                for keep_hot in (0, 1):
                    commands = render('macros.cfg', 'PRINT_CLEANUP', device,
                                      {'KEEP_NOZZLE_HOT': keep_hot})
                    self.assertEqual(commands.count(reset), 1)
                    self.assertEqual(commands[0], reset)
                    self.assertLess(commands.index(reset), commands.index('BED_MESH_CLEAR'))
                    self.assertNotIn('SDCARD_RESET_FILE', commands)
                end = render('macros.cfg', 'END_PRINT', device)
                self.assertLess(end.index('PRINT_CLEANUP KEEP_NOZZLE_HOT=0'),
                                end.index('_RETRACT_FINISHED_PRINT'))
                for paused in (False, True):
                    device['print_stats']['state'] = 'paused' if paused else 'printing'
                    device['pause_resume']['is_paused'] = paused
                    cancel = render('macros.cfg', 'CANCEL_PRINT', device)
                    cleanup = cancel.index('PRINT_CLEANUP')
                    self.assertLess(cancel.index('CANCEL_PRINT_BASE'), cleanup)
                    self.assertTrue(cancel[cleanup + 1].startswith('_PARK_AFTER_PRINT'))
                    self.assertNotIn('SDCARD_RESET_FILE', cancel)
                device['gcode_macro PAUSE'] = dict(nozzle_target=0,
                    part_cooling=0.4, auxiliary_cooling=0.8)
                self.assertNotIn(reset, render('macros.cfg', 'RESUME', device))
                device['pause_resume']['is_paused'] = False
                device['print_stats']['state'] = 'printing'
                self.assertNotIn(reset, render('macros.cfg', 'PAUSE', device))
                del device['exclude_object']
                self.assertNotIn(reset, render('macros.cfg', 'PRINT_CLEANUP', device))

    def test_print_end_uses_shared_cleanup_for_both_models(self):
        for model in ('plus', 'pro'):
            device = printer(model)
            device['box'] = {'unload_after_print_enabled': False}
            self.assertEqual(render('macros.cfg', 'END_PRINT', device), [
                'M400', 'PRINT_WATCH_END', 'PRINT_CLEANUP KEEP_NOZZLE_HOT=0',
                '_RETRACT_FINISHED_PRINT',
                '_SEPARATE_FROM_PRINT',
                '_PARK_FINISHED_PRINT SERVICE=1 CLEAN=1'])

    def test_print_end_defers_wipe_until_after_physical_unload(self):
        device = printer('plus')
        device['toolhead'].update(
            position={'z': 10}, axis_maximum={'z': 350})
        device['box'] = {
            'unload_after_print_enabled': True,
            'loaded_slot': 1,
            'slots': [{'index': 1, 'external': False},
                      {'index': 16, 'external': True}],
        }
        self.assertEqual(render('macros.cfg', 'END_PRINT', device), [
            'M400', 'PRINT_WATCH_END', 'PRINT_CLEANUP KEEP_NOZZLE_HOT=1',
            '_RETRACT_FINISHED_PRINT',
            '_SEPARATE_FROM_PRINT',
            '_PARK_FINISHED_PRINT SERVICE=1 CLEAN=0',
            'CFS_ARM_FINISH_UNLOAD'])
        device['extruder']['can_extrude'] = True
        self.assertEqual(render('macros.cfg', '_PARK_AFTER_PRINT', device,
                                {'SERVICE': '0', 'RETRACT': '1'}), [
            'M83', 'G1 E-3 F360.0', 'PARK LOCATION=HERE MIN_Z=100 LIFT=10'])
        device['box']['loaded_slot'] = 16
        commands = render('macros.cfg', 'END_PRINT', device)
        self.assertEqual(commands[-1],
                         '_PARK_FINISHED_PRINT SERVICE=1 CLEAN=1')
        self.assertNotIn('CFS_ARM_FINISH_UNLOAD', commands)

    def test_finish_separation_preserves_park_target_and_clearance(self):
        for model in ('plus', 'pro'):
            profile = configparser.RawConfigParser(
                strict=False, inline_comment_prefixes=('#',))
            profile.read(ROOT / 'models' / ('k2-' + model + '.cfg'))
            maximum = profile['stepper_z'].getfloat('position_max')
            for z in (10., 130., maximum - 10, maximum - 7,
                      maximum - 5, maximum - 1, maximum - 0.25, maximum):
                for loaded in (1, 16):
                    with self.subTest(model=model, z=z, loaded=loaded):
                        device = printer(model)
                        device['toolhead'].update(
                            position={'z': z}, axis_maximum={'z': maximum})
                        device['gcode_move'] = {'gcode_position': {'z': z - 2}}
                        device['extruder']['can_extrude'] = True
                        device['box'] = {
                            'unload_after_print_enabled': True,
                            'loaded_slot': loaded,
                            'slots': [{'index': 1, 'external': False},
                                      {'index': 16, 'external': True}]}
                        finish = render('macros.cfg', 'END_PRINT', device)
                        separation = render(
                            'macros.cfg', '_SEPARATE_FROM_PRINT', device)
                        lift = min(10., maximum - z)
                        expected_separation = []
                        if lift:
                            expected_separation.append('G91')
                            initial = 0.4 if lift >= 0.4 else 0
                            if initial:
                                expected_separation.extend(
                                    ['G1 Z0.4 F600', '_DETACH_FROM_PRINT'])
                            expected_separation.extend(
                                [f'G1 Z{lift - initial} F{1800.0 if model == "plus" else 600.0}', 'M400'])
                        self.assertEqual(separation, expected_separation)
                        self.assertEqual(render('macros.cfg',
                                                '_RETRACT_FINISHED_PRINT',
                                                device),
                                         ['M83', 'G1 E-2 F2700', 'M400'])
                        device['toolhead']['position']['z'] += lift
                        device['gcode_move']['gcode_position']['z'] += lift
                        unload = loaded == 1 and maximum - z >= 10
                        self.assertEqual('CFS_ARM_FINISH_UNLOAD' in finish,
                                         unload)
                        park_after = next(line for line in finish if
                                          line.startswith('_PARK_FINISHED_PRINT'))
                        params = dict(part.split('=') for part
                                      in park_after.split()[1:])
                        helper = render(
                            'macros.cfg', '_PARK_FINISHED_PRINT', device, params)
                        self.assertFalse(any(line.startswith('G1 E')
                                             for line in helper))
                        travel = maximum - z >= 10
                        self.assertEqual('NOZZLE_CLEAN RETURN=0' in helper,
                                         travel and not unload)
                        parks = [line for line in helper
                                 if line.startswith('PARK ')]
                        self.assertEqual(len(parks), 2 if travel else 1)
                        actual_xy = False
                        for park in parks:
                            target_params = dict(part.split('=') for part
                                                 in park.split()[1:])
                            commands = render('macros.cfg', 'PARK', device,
                                              target_params)
                            for command in commands:
                                if command.startswith('G1 Z'):
                                    current = float(command.split()[1][1:]) + 2
                                    self.assertLessEqual(current, maximum)
                                    device['toolhead']['position']['z'] = current
                                    device['gcode_move']['gcode_position']['z'] = current - 2
                                elif command == 'BOX_GO_TO_WASTEBIN':
                                    self.assertAlmostEqual(
                                        device['toolhead']['position']['z'], z + 10)
                                    actual_xy = True
                        self.assertEqual(actual_xy, travel)
                        self.assertAlmostEqual(
                            device['toolhead']['position']['z'],
                            min(maximum, max(z + 10, 100.)))

    def test_finish_detachment_stays_in_ordinary_xy_travel(self):
        for model in ('plus', 'pro'):
            profile = configparser.RawConfigParser(
                strict=False, inline_comment_prefixes=('#',))
            profile.read(ROOT / 'models' / ('k2-' + model + '.cfg'))
            x_max = profile['stepper_x'].getfloat('position_max')
            y_max = profile['extended_zone_transform'].getfloat('standard_y_max')
            for x, y, homed, expected in (
                    (0., 0., 'xyz', 'X5 Y5'),
                    (x_max, y_max, 'xyz', 'X-5 Y-5'),
                    (x_max - 1, 10., 'xyz', 'X-5 Y5'),
                    (20., y_max - 1, 'xyz', 'X5 Y-5'),
                    (-1., 10., 'xyz', None),
                    (20., y_max + 1, 'xyz', None),
                    (20., 10., 'xy', None)):
                with self.subTest(model=model, x=x, y=y, homed=homed):
                    device = printer(model, homed=homed)
                    device['toolhead']['position'] = {'x': x, 'y': y, 'z': 12.}
                    commands = render('macros.cfg', '_DETACH_FROM_PRINT',
                                      device)
                    self.assertEqual(commands,
                                     ['G91', f'G1 {expected} F9000']
                                     if expected else [])

    def test_finish_skips_retraction_when_cold(self):
        device = printer('plus')
        self.assertEqual(render('macros.cfg', '_RETRACT_FINISHED_PRINT',
                                device), [])
        device['toolhead'].update(
            position={'z': 10}, axis_maximum={'z': 350})
        self.assertEqual(render('macros.cfg', '_SEPARATE_FROM_PRINT',
                                device), ['G91', 'G1 Z0.4 F600',
                                          '_DETACH_FROM_PRINT',
                                          'G1 Z9.6 F1800.0', 'M400'])

    def test_finish_separation_skips_unhomed_axes(self):
        device = printer('pro', homed='xy')
        device['toolhead'].update(
            position={'z': 10}, axis_maximum={'z': 300})
        self.assertNotIn('_SEPARATE_FROM_PRINT',
                         render('macros.cfg', 'END_PRINT', device))
        self.assertEqual(render('macros.cfg', '_SEPARATE_FROM_PRINT',
                                device), [])

    def test_manual_purge_requires_safe_wastebin_clearance(self):
        device = printer('pro')
        device['box'] = {}
        device['print_stats']['state'] = 'standby'
        device['extruder']['can_extrude'] = True
        device['filament_switch_sensor filament_sensor'] = {
            'filament_detected': True}
        device['configfile']['settings']['box'] = {
            'manual_purge_max_length': 100}
        device['toolhead'].update(
            position={'z': 5}, axis_maximum={'z': 300})
        commands = render('macros.cfg', 'PURGE_FILAMENT', device)
        self.assertEqual(commands[-2:],
                         ['PARK MIN_Z=100 LIFT=10',
                          'CFS_PURGE_AT_CHUTE LENGTH=25.0'])
        device['toolhead']['position']['z'] = 295
        with self.assertRaisesRegex(ValueError, 'Z clearance'):
            render('macros.cfg', 'PURGE_FILAMENT', device)

    def test_stateful_macros_use_automatic_restoration(self):
        cases = [('macros.cfg', 'PAUSE'),
                 ('macros.cfg', 'PARK'),
                 ('macros.cfg', '_SEPARATE_FROM_PRINT'),
                 ('macros.cfg', '_DETACH_FROM_PRINT'),
                 ('macros.cfg', '_RETRACT_FINISHED_PRINT'),
                 ('cfs.cfg', '_RETRACT_WIPE'),
                 ('cartographer-macros.cfg',
                  '_CARTOGRAPHER_NOZZLE_PREPARE_SCAN'),
                 ('cartographer-macros.cfg',
                  'CARTOGRAPHER_NOZZLE_CALIBRATE')]
        for path, name in cases:
            with self.subTest(name=name):
                config = configparser.RawConfigParser(strict=False)
                config.read(ROOT / path)
                section = config['gcode_macro ' + name]
                self.assertTrue(section.getboolean('preserve_gcode_state'))
                self.assertNotIn('SAVE_GCODE_STATE', section['gcode'])
                self.assertNotIn('RESTORE_GCODE_STATE', section['gcode'])

    def test_runout_dispatch_uses_box_owner_for_every_filament_source(self):
        # The raw switch has just gone false, and loaded can already be
        # cleared by the latest sample. The Box engine owns the last source.
        for model in ('plus', 'pro'):
            for cfs_online in (False, True):
                for external in (False, True):
                    for loaded in (False, True):
                        with self.subTest(model=model, cfs=cfs_online,
                                          external=external, loaded=loaded):
                            device = printer(model)
                            device['box'] = {
                                'slots': [{'external': external,
                                           'loaded': loaded}],
                                'boxes': [{'online': True}]
                                if cfs_online else [],
                            }
                            self.assertEqual(render(
                                'macros.cfg', '_RUNOUT_REFILL', device),
                                ['M400', 'BOX_RUNOUT_CHECK'])
        device = printer('plus')
        device.pop('box', None)
        self.assertEqual(render('macros.cfg', '_RUNOUT_REFILL', device),
                         ['M400', 'RESPOND MSG="Filament ran out. '
                          'Load filament, then resume."'])

    def test_pause_and_cancel_keep_cleanup_order(self):
        device = printer('plus')
        device['extruder'].update(can_extrude=True, target=220)
        paused = render('macros.cfg', 'PAUSE', device)
        self.assertLess(paused.index('PAUSE_BASE'),
                        paused.index('G1 E-2.0 F360.0'))
        self.assertLess(paused.index('G1 E-2.0 F360.0'),
                        paused.index('_SEPARATE_FROM_PRINT'))
        self.assertLess(paused.index('_SEPARATE_FROM_PRINT'),
                        paused.index('PARK LIFT=0'))
        canceled = render('macros.cfg', 'CANCEL_PRINT', device)
        self.assertEqual(canceled, [
            'INFO Canceling the print.', 'CANCEL_PRINT_BASE',
            'TURN_OFF_HEATERS', 'M400', 'PRINT_CLEANUP',
            '_PARK_AFTER_PRINT SERVICE=1 RETRACT=1 SEPARATE=1'])

    def test_pause_completes_machine_clearance_after_parking(self):
        for model in ('plus', 'pro'):
            for cartographer in (False, True):
                for lift in ({}, {'PARK_LIFT': 50}):
                    with self.subTest(model=model, cartographer=cartographer,
                                      lift=lift):
                        device = printer(model, cartographer=cartographer)
                        command = 'ENSURE_PAUSE_SERVICE_CLEARANCE'
                        device['gcode']['commands'][command] = {}
                        paused = render('macros.cfg', 'PAUSE', device, lift)
                        correction = next(line for line in paused
                                          if line.startswith(command))
                        park = next(line for line in paused
                                    if line.startswith('PARK '))
                        self.assertLess(paused.index(park),
                                        paused.index(correction))
                        self.assertLess(paused.index(correction),
                                        paused.index('M107'))
                        del device['gcode']['commands'][command]
                        self.assertFalse(any(line.startswith(command)
                            for line in render('macros.cfg', 'PAUSE',
                                               device, lift)))

    def test_resume_requires_box_filament_status_for_both_models(self):
        for model in ('plus', 'pro'):
            for cfs in (False, True):
                with self.subTest(model=model, cfs=cfs):
                    device = printer(model)
                    device['pause_resume']['is_paused'] = True
                    device['gcode_macro PAUSE'] = dict(
                        nozzle_target=220, part_cooling=0, auxiliary_cooling=0)
                    device['box'] = {'data_ready': False,
                                     'boxes': [1] if cfs else [],
                                     'recovery': {'blocked': False}}
                    with self.assertRaisesRegex(ValueError,
                                                'Wait for filament status'):
                        render('macros.cfg', 'RESUME', device)
                    device['box']['data_ready'] = True
                    commands = render('macros.cfg', 'RESUME', device)
                    self.assertLess(commands.index('_BOX_RESUME_PREPARE'),
                                    commands.index('RESUME_BASE'))
                    device['box']['data_ready'] = False
                    device['box']['recovery']['blocked'] = True
                    commands = render('macros.cfg', 'RESUME', device)
                    self.assertLess(commands.index('_BOX_RESUME_PREPARE'),
                                    commands.index('RESUME_BASE'))
                    # A non-Box configuration still uses the legacy fallback.
                    del device['box']
                    commands = render('macros.cfg', 'RESUME', device)
                    self.assertIn('M109 S220', commands)
                    self.assertNotIn('_BOX_RESUME_PREPARE', commands)

    def test_resume_travel_matches_service_speed_on_both_models(self):
        shared = configparser.RawConfigParser(
            strict=False, inline_comment_prefixes=('#',))
        shared.read(ROOT / 'cfs.cfg')
        travel = shared['box'].getfloat('travel_velocity') / 60.
        for model in ('plus', 'pro'):
            profile = configparser.RawConfigParser(
                strict=False, inline_comment_prefixes=('#',))
            profile.read(ROOT / 'models' / ('k2-' + model + '.cfg'))
            velocity = profile['pause_resume'].getfloat('recover_velocity')
            self.assertEqual(velocity, 300.)
            self.assertEqual(velocity, travel)
            self.assertLessEqual(velocity, profile['printer'].getfloat('max_velocity'))
            self.assertEqual(profile['printer'].getfloat('max_z_velocity'),
                             30. if model == 'plus' else 10.)
            for cfs in (False, True):
                for override in ({}, {'VELOCITY': '150'}):
                    with self.subTest(model=model, cfs=cfs, override=override):
                        device = printer(model)
                        device['pause_resume']['is_paused'] = True
                        device['gcode_macro PAUSE'] = {
                            'nozzle_target': 210., 'part_cooling': 0.5,
                            'auxiliary_cooling': 0.,
                        }
                        device['box'] = {'data_ready': True,
                                         'boxes': [1] if cfs else []}
                        commands = render('macros.cfg', 'RESUME', device, override)
                        setup = '_BOX_RESUME_PREPARE'
                        speed = ' VELOCITY=150' if override else ''
                        self.assertIn(setup, commands)
                        self.assertLess(commands.index(setup), commands.index(
                            'FILAMENT_RETURN_FROM_PAUSE' + speed))
                        self.assertEqual(commands[-3:], [
                            'FILAMENT_RETURN_FROM_PAUSE' + speed,
                            'RESUME_BASE' + speed,
                            '_BOX_RESUME_COMMIT',
                        ])

    def test_cancel_does_not_retract_twice_after_pause(self):
        device = printer('plus')
        device['print_stats']['state'] = 'paused'
        device['pause_resume']['is_paused'] = True
        commands = render('macros.cfg', 'CANCEL_PRINT', device)
        self.assertEqual(commands[-1],
                         '_PARK_AFTER_PRINT SERVICE=1 RETRACT=0 SEPARATE=0')

    def test_cancel_uses_shared_separation_only_for_an_unpaused_print(self):
        for model in ('plus', 'pro'):
            maximum = printer(model)['toolhead']['axis_maximum']['z']
            for state, paused, homed, z in (
                    ('printing', False, 'xyz', 20),
                    ('paused', True, 'xyz', 20),
                    ('printing', True, 'xyz', 20),
                    ('standby', False, 'xyz', 20),
                    ('printing', False, 'xy', 20),
                    ('printing', False, 'xyz', maximum - 2)):
                with self.subTest(model=model, state=state, paused=paused,
                                  homed=homed, z=z):
                    device = printer(model, homed)
                    device['box'] = {}
                    device['print_stats']['state'] = state
                    device['pause_resume']['is_paused'] = paused
                    device['toolhead']['position']['z'] = z
                    cancel = render('macros.cfg', 'CANCEL_PRINT', device)
                    params = dict(part.split('=') for part in
                                  cancel[-1].split()[1:])
                    park = render('macros.cfg', '_PARK_AFTER_PRINT', device,
                                  params)
                    separate = (state == 'printing' and not paused
                                and homed == 'xyz' and z <= maximum - 10)
                    self.assertEqual('_SEPARATE_FROM_PRINT' in park, separate)
                    if separate:
                        self.assertLess(park.index('_SEPARATE_FROM_PRINT'),
                                        park.index('PARK MIN_Z=100 LIFT=0'))
                    elif state in ('printing', 'paused') and paused and homed == 'xyz' and z <= maximum - 10:
                        self.assertIn('PARK MIN_Z=100 LIFT=0', park)
                    self.assertLess(cancel.index('TURN_OFF_HEATERS'),
                                    len(cancel) - 1)

    def test_separation_tuning_is_shared_with_clearance_guards(self):
        device = printer('plus')
        device['box'] = {}
        device['gcode_macro _SEPARATE_FROM_PRINT'].update(
            clearance=12, initial_lift=0.6, diagonal_distance=3,
            initial_speed=720, clearance_speed=1800, diagonal_speed=6000)
        self.assertEqual(render('macros.cfg', '_SEPARATE_FROM_PRINT', device),
                         ['G91', 'G1 Z0.6 F720', '_DETACH_FROM_PRINT',
                          'G1 Z11.4 F1800.0', 'M400'])
        device['configfile']['settings']['extended_zone_transform'] = {
            'standard_y_max': 355}
        device['toolhead']['axis_minimum'] = {'x': -4, 'y': -6}
        self.assertEqual(render('macros.cfg', '_DETACH_FROM_PRINT', device),
                         ['G91', 'G1 X3 Y3 F6000'])
        device['toolhead'].update(position={'z': 339}, axis_maximum={'z': 350})
        self.assertNotIn('_SEPARATE_FROM_PRINT',
                         render('macros.cfg', 'PAUSE', device))
        self.assertIn('_PARK_FINISHED_PRINT SERVICE=0 CLEAN=1',
                      render('macros.cfg', 'END_PRINT', device))
        self.assertEqual(render('macros.cfg', '_PARK_AFTER_PRINT', device,
                                {'SERVICE': '1', 'SEPARATE': '1'}),
                         ['PARK LOCATION=HERE MIN_Z=100 LIFT=12'])

    def test_invalid_separation_tuning_prevents_motion(self):
        for settings in ({'initial_lift': 0}, {'initial_lift': 11},
                         {'diagonal_distance': -1}, {'clearance_speed': 0}):
            with self.subTest(settings=settings):
                device = printer('plus')
                device['gcode_macro _SEPARATE_FROM_PRINT'].update(settings)
                with self.assertRaisesRegex(ValueError, 'separation settings'):
                    render('macros.cfg', '_SEPARATE_FROM_PRINT', device)

    def test_cancel_retracts_and_wipes_only_with_hot_nozzle_and_clearance(self):
        for model in ('plus', 'pro'):
            maximum = printer(model)['toolhead']['axis_maximum']['z']
            for hot, homed, z in ((True, 'xyz', 20), (False, 'xyz', 20),
                                  (True, 'xyz', maximum - 2), (True, 'xy', 20)):
                with self.subTest(model=model, hot=hot, homed=homed, z=z):
                    device = printer(model, homed)
                    device['box'] = {}
                    device['extruder']['can_extrude'] = hot
                    device['toolhead']['position']['z'] = z
                    commands = render('macros.cfg', '_PARK_AFTER_PRINT',
                                      device, {'SERVICE': '1', 'RETRACT': '1',
                                               'SEPARATE': '1'})
                    self.assertEqual('G1 E-3 F360.0' in commands, hot)
                    clear = homed == 'xyz' and z <= maximum - 10
                    park = ('PARK MIN_Z=100 LIFT=0' if clear
                            else 'PARK LOCATION=HERE MIN_Z=100 LIFT=10')
                    self.assertIn(park, commands)
                    self.assertEqual('_SEPARATE_FROM_PRINT' in commands, clear)
                    self.assertEqual('NOZZLE_CLEAN RETURN=0' in commands,
                                     hot and clear)

    def test_pause_parks_after_virtual_sd_was_gated(self):
        device = printer('plus')
        device['print_stats']['state'] = 'paused'
        device['extruder'].update(can_extrude=True, target=220)
        commands = render('macros.cfg', 'PAUSE', device)
        self.assertLess(commands.index('PAUSE_BASE'),
                        commands.index('G1 E-2.0 F360.0'))
        self.assertIn('PARK LIFT=0', commands)

    def test_no_extrusion_pause_requests_extra_clearance_inside_z_travel(self):
        for model in ('plus', 'pro'):
            maximum = printer(model)['toolhead']['axis_maximum']['z']
            for z, expected in (
                    (100., 'PARK LIFT=40.0'),
                    (maximum - 27.5, 'PARK LIFT=17.5'),
                    (maximum - 3.5, 'PARK LOCATION=HERE LIFT=3.5')):
                with self.subTest(model=model, z=z):
                    device = printer(model)
                    device['toolhead']['position']['z'] = z
                    commands = render('macros.cfg', 'PAUSE', device, {'PARK_LIFT': 50})
                    self.assertIn(expected, commands)
                    self.assertEqual('_SEPARATE_FROM_PRINT' in commands,
                                     z <= maximum - 10)

    def test_pause_reuses_finish_separation_without_extra_park_lift(self):
        for model in ('plus', 'pro'):
            maximum = printer(model)['toolhead']['axis_maximum']['z']
            for homed, z in (('xyz', 10), ('xyz', maximum - 2), ('xy', 10)):
                with self.subTest(model=model, homed=homed, z=z):
                    device = printer(model, homed)
                    device['toolhead']['position']['z'] = z
                    pause = render('macros.cfg', 'PAUSE', device)
                    finish = render('macros.cfg', 'END_PRINT', device)
                    clear = homed == 'xyz' and z <= maximum - 10
                    self.assertEqual('_SEPARATE_FROM_PRINT' in pause, clear)
                    if clear:
                        self.assertIn('_SEPARATE_FROM_PRINT', finish)
                        self.assertIn('PARK LIFT=0', pause)
                        self.assertNotIn('PARK', pause)
                    else:
                        self.assertIn('PARK', pause)

    def test_finish_unload_shares_park_and_bed_drop_with_completion(self):
        device = printer('plus')
        device['box'] = {}
        device['extruder']['can_extrude'] = True
        normal = render('macros.cfg', '_PARK_FINISHED_PRINT', device,
                        {'SERVICE': '1', 'CLEAN': '1'})
        unload = render('macros.cfg', '_PARK_FINISHED_PRINT', device,
                        {'SERVICE': '1', 'CLEAN': '0'})
        self.assertEqual(normal[:-1], unload)
        self.assertEqual(unload, ['PARK MIN_Z=0 LIFT=0',
                                  'PARK LOCATION=HERE MIN_Z=100 LIFT=0'])
        self.assertEqual(normal[-1], 'NOZZLE_CLEAN RETURN=0')

    def test_runout_wipe_retracts_only_when_requested(self):
        device = printer('pro')
        device['extruder']['can_extrude'] = True
        no_retract = render('cfs.cfg', '_RETRACT_WIPE', device,
                            {'RETRACT': '0'})
        retract = render('cfs.cfg', '_RETRACT_WIPE', device,
                         {'RETRACT': '5'})
        self.assertNotIn('G1 E-0.0 F1800', no_retract)
        self.assertEqual(retract[-2:], ['G1 E-5.0 F1800', 'NOZZLE_CLEAN'])

if __name__ == '__main__':
    unittest.main()
