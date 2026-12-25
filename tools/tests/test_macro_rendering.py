"""Render the installed macro scripts with Klipper's Jinja delimiters."""

import ast
import configparser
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


def printer(model, homed='xyz', cartographer=False):
    config = configparser.RawConfigParser(strict=False)
    config.read(ROOT / 'macros.cfg')
    separation = {
        name.removeprefix('variable_'): ast.literal_eval(value)
        for name, value in config['gcode_macro _SEPARATE_FROM_PRINT'].items()
        if name.startswith('variable_')
    }
    settings = {
        'k2_homing_sequence': {'probe_max_temperature': 150, 'xy_service_speed': 120},
        'printer': {'max_z_velocity': 30 if model == 'plus' else 10},
        'z_align': {'rise_slow_speed': 10 if model == 'plus' else 5},
        'resonance_tester': {'probe_points': ((175., 175., 100.),)},
        'k2_print_warmup': {'max_chamber_target': 60},
        'heater_bed': {'max_temp': 120},
        'extruder': {'min_extrude_temp': 170, 'max_temp': 300},
        'box': {'pause_retract_length': 2,
                'pause_retract_speed': 1800,
                'pause_standby_temperature': 150},
    }
    if model == 'plus':
        settings['z_tilt'] = {}
    if cartographer:
        settings['cartographer'] = {}
    return {
        'gcode': {'commands': {'PREPARE_PRINT_Z': {}}},
        'configfile': {'settings': settings},
        'toolhead': {'homed_axes': homed,
                     'position': {'x': 175, 'y': 175, 'z': 10},
                     'axis_maximum': {'x': 352.5, 'y': 355, 'z': 352.5}},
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
                                 ['G90', f'G0 Z100.0 F{1800 if model == "plus" else 600}', 'SHAPER_CALIBRATE'])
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
                    'PREPARE_PRINT_Z BED_TEMP=70.0 CHAMBER_TEMP=0.0'), 1)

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
                                 'PREPARE_PRINT_Z BED_TEMP=70.0 CHAMBER_TEMP=0.0')
                self.assertFalse(any(line.startswith((
                    'HOME_IF_NEEDED ', 'G28', 'PRINT_WARMUP ', 'PREPARE_Z',
                    'TEMPERATURE_WAIT ')) for line in commands))
                self.assertEqual(commands[-1], 'REPORT_PRINTING')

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
                        self.assertLess(commands.index('M104 S0'), home)
                        self.assertLess(commands.index('M140 S70.0'), home)
                        self.assertEqual(commands[home + 1],
                                         'PREPARE_PRINT_Z BED_TEMP=70.0 CHAMBER_TEMP=0.0')
                        self.assertFalse(any(line.startswith((
                            'TEMPERATURE_WAIT ', 'HOME_IF_NEEDED ', 'G28'))
                            for line in commands))

    def _check_print_start(self, model, scanner, homed, params):
        device = printer(model, homed, cartographer=scanner)
        device['box'] = {}
        commands = render('macros.cfg', 'START_PRINT', device, params)
        prepare = 'PREPARE_PRINT_Z BED_TEMP=70.0 CHAMBER_TEMP=45.0'
        self.assertEqual(commands.count(prepare), 1)
        self.assertFalse(any(line.startswith('PRINT_WARMUP')
                             for line in commands))
        self.assertEqual(commands[commands.index('HOME_FOR_PRINT') + 1],
                         prepare)
        mesh = '_PREPARE_PRINT_MESH'
        self.assertEqual(commands[commands.index(prepare) + 1], mesh)
        self.assertEqual(commands[commands.index(mesh) + 1:][:2],
                         ['PARK', 'M109 S220.0'])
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
        bounds = (15, 30, 75, 100)
        baseline = {'default': {'mesh_params': {
            'min_x': 5., 'min_y': 5., 'max_x': 295., 'max_y': 295.,
        }}}
        for scanner in (False, True):
            device = printer('pro', cartographer=scanner)
            device['configfile']['settings']['bed_mesh'] = {
                'mesh_min': (5., 5.), 'mesh_max': (295., 295.),
                'probe_count': (11, 11),
            }
            full = 'BED_MESH_CALIBRATE' + (' Z_PREPARED=1' if scanner else '')
            partial = (
                full +
                ' MESH_MIN=10.0,25.0 MESH_MAX=80.0,105.0 PROBE_COUNT=4,4 SAVE_PROFILE=0'
            )
            narrow = (
                full +
                ' MESH_MIN=10.0,25.0 MESH_MAX=21.0,285.0 PROBE_COUNT=4,10 SAVE_PROFILE=0'
            )
            for calibrate, profiles, area, expected in (
                (False, baseline, None, 'BED_MESH_PROFILE LOAD=default'),
                (True, baseline, bounds, partial),
                (True, baseline, (15, 30, 16, 280), narrow),
                (False, {}, None, full),
                (True, {}, bounds, full),
                (True, baseline, None, full),
                (True, baseline, (400, 400, 450, 450), full),
            ):
                with self.subTest(scanner=scanner, calibrate=calibrate, area=area):
                    device['bed_mesh'] = {'profiles': profiles}
                    device['virtual_sdcard'].update(calibrate=calibrate, print_bounds=area)
                    self.assertEqual(
                        render('macros.cfg', '_PREPARE_PRINT_MESH', device), [expected]
                    )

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
            ref = size // 2
            device['configfile']['settings']['bed_mesh'] = {
                'zero_reference_position': (ref, ref), 'horizontal_move_z': 5}
            commands = render('cartographer-macros.cfg',
                              'CARTOGRAPHER_NOZZLE_CALIBRATE', device)
            self.assertEqual(commands[commands.index('G28 X Y Z') + 1:-1], [
                f'G1 Z5 F{600 if model == "plus" else 300}', f'G1 X{ref} Y{ref} F7200',
                'HOME_Z_PRECISE CURRENT_XY=1 CLEAN=1 SCAN_REFERENCE=1',
                'CARTOGRAPHER_SCAN_CALIBRATE METHOD=reference'])
            self.assertEqual(render('cartographer-macros.cfg',
                                    'BED_MESH_CALIBRATE', device,
                                    {'METHOD': 'tap'}),
                             ['_RUN_CARTOGRAPHER_MESH METHOD=tap'])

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
                    position={'z': 5}, axis_maximum={'z': 350})
                device['gcode_move'] = {'gcode_position': {'z': 3}}
                device['configfile']['settings']['box'] = {
                    'service_park_lift': 5, 'service_park_z_speed': 600}
                commands = render('macros.cfg', 'PARK', device,
                                  {'LOCATION': 'HERE', 'MIN_Z': '100',
                                   'LIFT': '10'})
                self.assertEqual(commands, ['G90', 'G1 Z13.0 F600', f'G1 Z98.0 F{1800 if model == "plus" else 600}', 'M400'])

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
        self.assertIn('G0 Z100.0 F300',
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

    def test_print_end_uses_shared_cleanup_for_both_models(self):
        for model in ('plus', 'pro'):
            device = printer(model)
            device['box'] = {'unload_after_print_enabled': False}
            device['toolhead'].update(
                position={'z': 10}, axis_maximum={'z': 350})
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
            'M83', 'G1 E-3 F1800', 'PARK LOCATION=HERE MIN_Z=100 LIFT=10'])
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
                        device['configfile']['settings']['box'].update(
                            service_park_lift=5, service_park_z_speed=300,
                            pause_retract_speed=360)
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
                                [f'G1 Z{lift - initial} F{1800 if model == "plus" else 600}', 'M400'])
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
                    device['toolhead'].update(
                        position={'x': x, 'y': y, 'z': 12.},
                        axis_minimum={'x': -4., 'y': -6.},
                        axis_maximum={'x': x_max, 'y': y_max})
                    device['configfile']['settings']['extended_zone_transform'] = {
                        'standard_y_max': y_max}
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
                                          'G1 Z9.6 F1800', 'M400'])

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

    def test_pause_and_cancel_keep_cleanup_order(self):
        device = printer('plus')
        device['extruder'].update(can_extrude=True, target=220)
        paused = render('macros.cfg', 'PAUSE', device)
        self.assertLess(paused.index('PAUSE_BASE'),
                        paused.index('G1 E-2 F1800'))
        self.assertLess(paused.index('G1 E-2 F1800'),
                        paused.index('_SEPARATE_FROM_PRINT'))
        self.assertLess(paused.index('_SEPARATE_FROM_PRINT'),
                        paused.index('PARK LIFT=0'))
        canceled = render('macros.cfg', 'CANCEL_PRINT', device)
        self.assertEqual(canceled, [
            'INFO Canceling the print.', 'CANCEL_PRINT_BASE',
            'TURN_OFF_HEATERS', 'M400', 'PRINT_CLEANUP',
            '_PARK_AFTER_PRINT SERVICE=1 RETRACT=1 SEPARATE=1'])

    def test_cancel_does_not_retract_twice_after_pause(self):
        device = printer('plus')
        device['print_stats']['state'] = 'paused'
        device['pause_resume']['is_paused'] = True
        commands = render('macros.cfg', 'CANCEL_PRINT', device)
        self.assertEqual(commands[-1],
                         '_PARK_AFTER_PRINT SERVICE=1 RETRACT=0 SEPARATE=0')

    def test_cancel_uses_shared_separation_only_for_an_unpaused_print(self):
        for model in ('plus', 'pro'):
            for state, paused, homed, z in (
                    ('printing', False, 'xyz', 20),
                    ('paused', True, 'xyz', 20),
                    ('printing', True, 'xyz', 20),
                    ('standby', False, 'xyz', 20),
                    ('printing', False, 'xy', 20),
                    ('printing', False, 'xyz', 348)):
                with self.subTest(model=model, state=state, paused=paused,
                                  homed=homed, z=z):
                    device = printer(model, homed)
                    device['box'] = {}
                    device['print_stats']['state'] = state
                    device['pause_resume']['is_paused'] = paused
                    device['toolhead'].update(position={'z': z},
                                              axis_maximum={'z': 350})
                    cancel = render('macros.cfg', 'CANCEL_PRINT', device)
                    params = dict(part.split('=') for part in
                                  cancel[-1].split()[1:])
                    park = render('macros.cfg', '_PARK_AFTER_PRINT', device,
                                  params)
                    separate = (state == 'printing' and not paused
                                and homed == 'xyz' and z <= 340)
                    self.assertEqual('_SEPARATE_FROM_PRINT' in park, separate)
                    if separate:
                        self.assertLess(park.index('_SEPARATE_FROM_PRINT'),
                                        park.index('PARK MIN_Z=100 LIFT=0'))
                    elif state in ('printing', 'paused') and paused and homed == 'xyz' and z <= 340:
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
                          'G1 Z11.4 F1800', 'M400'])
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
            for hot, homed, z in ((True, 'xyz', 20), (False, 'xyz', 20),
                                  (True, 'xyz', 348), (True, 'xy', 20)):
                with self.subTest(model=model, hot=hot, homed=homed, z=z):
                    device = printer(model, homed)
                    device['box'] = {}
                    device['extruder']['can_extrude'] = hot
                    device['toolhead'].update(
                        position={'z': z}, axis_maximum={'z': 350})
                    commands = render('macros.cfg', '_PARK_AFTER_PRINT',
                                      device, {'SERVICE': '1', 'RETRACT': '1',
                                               'SEPARATE': '1'})
                    self.assertEqual('G1 E-3 F1800' in commands, hot)
                    clear = homed == 'xyz' and z <= 340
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
                        commands.index('G1 E-2 F1800'))
        self.assertIn('PARK LIFT=0', commands)

    def test_no_extrusion_pause_requests_extra_clearance_inside_z_travel(self):
        for z, expected in ((100., "PARK LIFT=40.0"), (325., "PARK LIFT=17.5"),
                            (349., "PARK LOCATION=HERE LIFT=3.5")):
            with self.subTest(z=z):
                device = printer('plus')
                device['toolhead']['position']['z'] = z
                commands = render('macros.cfg', 'PAUSE', device, {'PARK_LIFT': 50})
                self.assertIn(expected, commands)
                self.assertEqual('_SEPARATE_FROM_PRINT' in commands, z <= 342.5)

    def test_pause_reuses_finish_separation_without_extra_park_lift(self):
        for model in ('plus', 'pro'):
            for homed, z in (('xyz', 10), ('xyz', 348), ('xy', 10)):
                with self.subTest(model=model, homed=homed, z=z):
                    device = printer(model, homed)
                    device['toolhead'].update(position={'z': z},
                                              axis_maximum={'z': 350})
                    pause = render('macros.cfg', 'PAUSE', device)
                    finish = render('macros.cfg', 'END_PRINT', device)
                    clear = homed == 'xyz' and z <= 340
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
