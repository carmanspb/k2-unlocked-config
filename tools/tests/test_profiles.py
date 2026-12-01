from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_klipper_config import ROOT, build
from validate_profiles import validate


class ProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, cls.templates = validate(ROOT.parent / 'k2-unlocked-klipper')

    def render(self, name, axes, homed):
        def error(message):
            raise ValueError(message)
        return self.templates['gcode_macro ' + name].render(
            params={'AXIS': axes}, printer=SimpleNamespace(
                toolhead=SimpleNamespace(homed_axes=homed)),
            action_raise_error=error)

    def test_homing_helper_only_requests_missing_axes(self):
        output = self.render('HOME_IF_NEEDED', 'XYZ', 'xy')
        self.assertEqual(output.strip(), 'G28 Z')
        self.assertEqual(self.render('HOME_IF_NEEDED', 'XY', 'xyz').strip(), '')
        with self.assertRaisesRegex(ValueError, 'AXIS'):
            self.render('HOME_IF_NEEDED', 'XYE', '')

    def test_homing_helper_deduplicates_axes_and_accepts_lowercase(self):
        self.assertEqual(self.render('HOME_IF_NEEDED', 'zzxyx', 'y').strip(),
                         'G28 Z X')

    def test_cartographer_keeps_nozzle_homing_and_accepts_local_overrides(self):
        from configfile import ConfigFileReader

        with TemporaryDirectory() as directory:
            root = Path(directory)
            overrides = root / 'local.cfg'
            overrides.write_text(
                '[bed_mesh]\nmesh_min: 20, 25\n[printer]\nmax_velocity: 90\n')
            workflow = root / 'workflow.cfg'
            workflow.write_text('[gcode_macro _SCAN_FIXTURE]\ngcode: M400\n')
            output = root / 'bundle'
            build(output, 'k2-plus', 'cartographer', overrides, workflow)
            self.assertEqual({p.name for p in output.iterdir()},
                             {'printer.cfg', 'printer-overrides.cfg', 'prtouch.cfg',
                              'cfs.cfg', 'macros.cfg', 'dxc2.cfg',
                              'micro-swiss-flowtech.cfg', 'cartographer.cfg'})
            reader = ConfigFileReader()
            path = str(output / 'printer.cfg')
            config = reader.build_fileconfig_with_includes(
                reader.read_config_file(path), path)
        self.assertTrue(config.getboolean('prtouch', 'register_as_probe'))
        self.assertFalse(config.getboolean('cartographer', 'register_as_probe'))
        self.assertEqual(config.get('stepper_z', 'endstop_pin'), 'probe:z_virtual_endstop')
        self.assertEqual(config.get('bed_mesh', 'mesh_pps'), '0, 0')
        self.assertEqual(config.get('bed_mesh', 'mesh_min'), '20, 25')
        self.assertEqual(config.getint('printer', 'max_velocity'), 90)

    def test_stock_and_optional_hardware_load_in_order(self):
        from configfile import ConfigFileReader

        self.assertFalse(self.config.has_section('cartographer'))
        self.assertEqual(self.config.getint('box', 'retract_length'), 30)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            local = root / 'local.cfg'
            local.write_text('[extruder]\nmax_temp: 320\n')
            output = root / 'bundle'
            build(output, 'k2-plus', 'cartographer', local,
                  extruder='dxc2', hotend='micro-swiss-flowtech')
            reader = ConfigFileReader()
            path = str(output / 'printer.cfg')
            config = reader.build_fileconfig_with_includes(
                reader.read_config_file(path), path)
            self.assertTrue(config.has_section('gcode_macro CARTOGRAPHER_NOZZLE_CALIBRATE'))
            self.assertEqual(config.getint('box', 'retract_length'), 40)
            self.assertEqual(config.getint('extruder', 'max_temp'), 320)

    def test_build_keeps_existing_install_and_rejects_unknown_model(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            existing = root / 'printer.cfg'
            existing.write_text('#*# Measured calibration\n')
            with self.assertRaises(FileExistsError):
                build(root, 'k2-plus', 'prtouch')
            self.assertEqual(existing.read_text(), '#*# Measured calibration\n')
            with self.assertRaisesRegex(ValueError, 'no complete model config'):
                build(root / 'unknown', 'unknown', 'prtouch')
            self.assertFalse((root / 'unknown').exists())

    def test_all_models_resolve_with_their_board_geometry(self):
        for model, xmax, ymax, zmax in (
                ('k2', 262, 262, 270),
                ('k2-pro', 302, 302, 302.5),
                ('k2-plus', 352.5, 352, 352.5)):
            with self.subTest(model=model):
                config, _ = validate(ROOT.parent / 'k2-unlocked-klipper', model)
                for axis, maximum in zip('xyz', (xmax, ymax, zmax)):
                    self.assertEqual(config.getfloat('stepper_' + axis, 'position_max'),
                                     maximum)

    def test_start_print_prepares_the_mesh_before_heating_the_nozzle(self):
        def error(message):
            raise ValueError(message)

        settings = {
            'heater_bed': {'max_temp': 120},
            'extruder': {'min_extrude_temp': 170, 'max_temp': 350},
            'z_tilt': {},
        }
        template = self.templates['gcode_macro START_PRINT']
        printer = SimpleNamespace(configfile=SimpleNamespace(settings=settings))
        params = {'BED_TEMP': '60', 'EXTRUDER_TEMP': '220'}
        lines = template.render(params=params, printer=printer,
                                action_raise_error=error).splitlines()
        commands = [line.strip() for line in lines if line.strip()]
        self.assertLess(commands.index('M140 S60.0'), commands.index('G28'))
        self.assertLess(commands.index('M190 S60.0'), commands.index('Z_TILT_ADJUST'))
        self.assertLess(commands.index('G28 Z'), commands.index('BED_MESH_CALIBRATE'))
        self.assertLess(commands.index('BED_MESH_CALIBRATE'), commands.index('M109 S220.0'))
        with self.assertRaisesRegex(ValueError, 'EXTRUDER_TEMP'):
            template.render(params={'BED_TEMP': '60', 'EXTRUDER_TEMP': '400'},
                            printer=printer, action_raise_error=error)

    def test_chamber_macros_coordinate_heating_and_exhaust(self):
        def error(message):
            raise ValueError(message)

        printer = SimpleNamespace(configfile=SimpleNamespace(settings=self.config))
        set_chamber = self.templates['gcode_macro M141'].render
        wait_chamber = self.templates['gcode_macro M191'].render

        default = set_chamber(params={'S': '0'}, printer=printer)
        self.assertIn('TEMPERATURE_FAN=chamber_exhaust_fans TARGET=35', default)
        self.assertIn('HEATER=chamber_heater TARGET=0', default)
        heat = set_chamber(params={'S': '50'}, printer=printer)
        self.assertIn('TEMPERATURE_FAN=chamber_exhaust_fans TARGET=52.0', heat)
        self.assertIn('HEATER=chamber_heater TARGET=50.0', heat)
        wait = wait_chamber(params={'S': '50'}, printer=printer)
        self.assertIn('TEMPERATURE_WAIT SENSOR=chamber_heater MINIMUM=50.0', wait)
        vent = wait_chamber(params={'S': '40'}, printer=printer)
        self.assertNotIn('TEMPERATURE_WAIT', vent)
        with self.assertRaisesRegex(ValueError, 'M141'):
            set_chamber(params={'S': '61'}, printer=printer, action_raise_error=error)

    def test_cold_retraction_is_rejected_before_commands(self):
        template = self.templates['gcode_macro _RETRACT_WIPE']
        def error(message):
            raise ValueError(message)
        with self.assertRaisesRegex(ValueError, 'Heat the extruder'):
            template.render(params={'RETRACT': '10'}, printer=SimpleNamespace(
                extruder=SimpleNamespace(can_extrude=False)),
                action_raise_error=error)
        output = template.render(params={'RETRACT': '10'},
            printer=SimpleNamespace(extruder=SimpleNamespace(can_extrude=True)),
            action_raise_error=error)
        self.assertIn('G1 E-10.0 F1800', output)
        self.assertIn('NOZZLE_CLEAN', output)

    def test_runout_only_dispatches_for_online_cfs_and_internal_spools(self):
        runout = self.templates['gcode_macro _RUNOUT_REFILL'].render
        for box, dispatch in (
                (None, False),
                ({'boxes': [], 'slots': []}, False),
                ({'boxes': [{'online': False}], 'slots': []}, False),
                ({'boxes': [{'online': True}],
                  'slots': [{'external': True, 'loaded': True}]}, False),
                ({'boxes': [{'online': True}], 'slots': []}, True)):
            printer = {} if box is None else {'box': box}
            output = runout(printer=printer).strip()
            self.assertTrue(output.startswith('M400'))
            self.assertEqual('BOX_RUNOUT_CHECK' in output, dispatch)
            self.assertEqual('Load filament, then resume' in output, not dispatch)

    def test_sensor_and_fan_policies_match_declared_objects(self):
        config = self.config
        self.assertTrue(config.getboolean(
            'filament_switch_sensor filament_sensor', 'pause_on_runout'))
        self.assertEqual(config.get(
            'filament_switch_sensor filament_sensor', 'runout_gcode').strip(),
            '_RUNOUT_REFILL')
        objects = config.get('fan_feedback', 'fan_objects').split(',')
        for name in objects:
            # The chamber module intentionally exposes a heater_fan alias.
            if name.strip() == 'heater_fan chamber_heater_fan':
                name = 'chamber_heater_circulation_fan chamber_heater_fan'
            self.assertTrue(config.has_section(name.strip()), name)


if __name__ == '__main__':
    unittest.main()
