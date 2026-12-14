"""Render the installed macro scripts with Klipper's Jinja delimiters."""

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
        'rawparams': '',
        'action_raise_error': lambda message: (_ for _ in ()).throw(
            ValueError(message)),
    }
    script = ENV.from_string(macro(path, name)).render(context)
    return [line.strip() for line in script.splitlines()
            if line.strip() and not line.lstrip().startswith('#')]


def printer(model, homed='xyz', cartographer=False):
    settings = {
        'k2_homing_sequence': {'probe_max_temperature': 150},
        'k2_print_warmup': {'max_chamber_target': 60},
        'heater_bed': {'max_temp': 120},
        'extruder': {'min_extrude_temp': 170, 'max_temp': 300},
    }
    if model == 'plus':
        settings['z_tilt'] = {}
    if cartographer:
        settings['cartographer'] = {}
    return {
        'configfile': {'settings': settings},
        'toolhead': {'homed_axes': homed},
        'extruder': {'temperature': 25, 'target': 0},
        'virtual_sdcard': {'file_path': ''},
        'cartographer': {'mcu': {'data_error': None}},
    }


class MacroRenderingTests(unittest.TestCase):
    def test_shared_z_sequence_on_both_models(self):
        for model in ('plus', 'pro'):
            for homed in ('xy', 'xyz'):
                with self.subTest(model=model, homed=homed):
                    commands = render('macros.cfg', 'PREPARE_Z',
                                      printer(model, homed))
                    self.assertEqual(commands[:2],
                                     ['BED_MESH_CLEAR',
                                      'HOME_IF_NEEDED AXIS=XYZ'])
                    self.assertEqual(commands[-1], 'HOME_Z_PRECISE CLEAN=0')
                    self.assertEqual(commands.count('NOZZLE_CLEAN RETURN=1'),
                                     1 if homed == 'xyz' else 0)
                    tilt = [command for command in commands
                            if command.startswith('Z_TILT_ADJUST_BASE')]
                    self.assertEqual(tilt,
                                     ['Z_TILT_ADJUST_BASE SAMPLES=3']
                                     if model == 'plus' else [])

    def test_print_start_prepares_z_once_before_mesh(self):
        params = {'BED_TEMP': '70', 'EXTRUDER_TEMP': '220',
                  'CHAMBER_TEMP': '45'}
        for model in ('plus', 'pro'):
            for scanner in (False, True):
                with self.subTest(model=model, scanner=scanner):
                    commands = render('macros.cfg', 'START_PRINT',
                                      printer(model, cartographer=scanner),
                                      params)
                    self.assertEqual(commands.count('PREPARE_Z'), 1)
                    self.assertLess(commands.index('PRINT_WARMUP BED_TEMP=70.0 CHAMBER_TEMP=45.0'),
                                    commands.index('PREPARE_Z'))
                    mesh = ('BED_MESH_CALIBRATE Z_PREPARED=1' if scanner
                            else 'BED_MESH_CALIBRATE')
                    self.assertEqual(commands[commands.index('PREPARE_Z') + 1],
                                     mesh)

    def test_scanner_prepares_standalone_z_only(self):
        device = printer('plus', cartographer=True)
        standalone = render('cartographer-macros.cfg',
                            'BED_MESH_CALIBRATE', device)
        prepared = render('cartographer-macros.cfg',
                          'BED_MESH_CALIBRATE', device,
                          {'Z_PREPARED': '1'})
        self.assertEqual(standalone,
                         ['PREPARE_Z', '_CARTOGRAPHER_NOZZLE_PREPARE_SCAN',
                          '_CARTOGRAPHER_MESH_BASE'])
        self.assertEqual(prepared,
                         ['_CARTOGRAPHER_NOZZLE_PREPARE_SCAN',
                          '_CARTOGRAPHER_MESH_BASE'])

    def test_park_lifts_in_gcode_coordinates_with_z_offset(self):
        device = printer('plus')
        device['box'] = {}
        device['toolhead'].update(
            position={'z': 344}, axis_maximum={'z': 350})
        device['gcode_move'] = {'gcode_position': {'z': 342}}
        device['configfile']['settings']['box'] = {
            'service_park_lift': 5, 'service_park_z_speed': 600}
        commands = render('macros.cfg', 'PARK', device)
        self.assertIn('G1 Z347 F600', commands)
        self.assertLess(commands.index('G90'),
                        commands.index('BOX_GO_TO_WASTEBIN'))


if __name__ == '__main__':
    unittest.main()
