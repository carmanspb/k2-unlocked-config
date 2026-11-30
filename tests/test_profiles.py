from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from validate_profiles import ROOT, validate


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

    def test_sensor_and_fan_policies_match_declared_objects(self):
        config = self.config
        self.assertFalse(config.getboolean(
            'filament_switch_sensor filament_sensor', 'pause_on_runout'))
        objects = config.get('fan_feedback', 'fan_objects').split(',')
        for name in objects:
            # The chamber module intentionally exposes a heater_fan alias.
            if name.strip() == 'heater_fan chamber_heater_fan':
                name = 'chamber_heater_circulation_fan chamber_heater_fan'
            self.assertTrue(config.has_section(name.strip()), name)


if __name__ == '__main__':
    unittest.main()
