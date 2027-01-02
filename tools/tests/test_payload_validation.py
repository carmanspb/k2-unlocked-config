"""Exercise protected printer state and installed profile contracts."""

import configparser
import io
import os
from pathlib import Path
import re
import sys
import tempfile
import tarfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
FEED = Path(os.environ.get('K2_FEED_CHECKOUT', ROOT / '.feed-validation'))
sys.path.insert(0, str(ROOT / 'tools'))
import validate_payload


class FeedRevisionTests(unittest.TestCase):
    def test_release_uses_the_layout_validated_by_ci(self):
        def feed_ref(path):
            text = (ROOT / path).read_text()
            refs = re.findall(
                r'(?m)^ +repository: carmanspb/k2-unlocked-package-feed\n +ref: ([a-f0-9]{40})$',
                text)
            self.assertEqual(len(refs), 1, f'Expected one pinned Feed checkout in {path}')
            return refs[0]

        self.assertEqual(feed_ref('.github/actions/prepare-candidate-payload/action.yml'),
                         feed_ref('.github/workflows/config-ci.yml'))


class PayloadValidationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        archive = self.root / 'config.tar.gz'
        with tarfile.open(archive, 'w:gz') as output:
            output.add(ROOT / 'printer', arcname='printer')
            output.add(ROOT / 'LICENSE', arcname='LICENSE')
        builder = validate_payload.load(FEED / 'scripts/build_feed.py')
        layout = validate_payload.printer_layout(FEED)
        self.payload = self.root / 'installed'
        builder.install_payload(archive, self.payload, layout)
        self.klipper = self.payload / 'etc/k2-unlocked/defaults/klipper'

    def test_actual_profiles_pass_installed_layout_checks(self):
        validate_payload.validate_archive(self.root / 'config.tar.gz')
        validate_payload.validate_installed(self.payload)

    def test_side_panel_reader_is_enabled_by_both_model_defaults(self):
        for name in ('K2Plus.cfg', 'K2Pro.cfg'):
            with self.subTest(model=name):
                config = configparser.ConfigParser(interpolation=None,
                                                   strict=False)
                config.read(self.klipper / name)
                self.assertTrue(config.has_section('external_rfid_reader'))
                self.assertTrue(config.getboolean('external_rfid_reader',
                                                  'enabled', fallback=True))

    def test_native_beeper_is_loaded_by_both_model_defaults(self):
        for name in ('K2Plus.cfg', 'K2Pro.cfg'):
            with self.subTest(model=name):
                config = configparser.ConfigParser(interpolation=None, strict=False)
                config.read(self.klipper / name)
                self.assertTrue(config.has_section('beeper'))
                self.assertEqual(dict(config['beeper']), {})

    def test_ptc_feedback_uses_one_native_tachometer_on_both_models(self):
        for name in ('K2Plus.cfg', 'K2Pro.cfg'):
            with self.subTest(model=name):
                profile = configparser.ConfigParser(
                    interpolation=None, strict=False,
                    inline_comment_prefixes=('#',))
                profile.read(self.klipper / name)
                fan = profile['chamber_heater_circulation_fan chamber_heater_fan']
                self.assertEqual(fan['pin'], '!PB14')
                self.assertEqual(fan['enable_pin'], 'PB2')
                self.assertEqual(fan['tachometer_pin'], 'PC6')
                self.assertNotIn('tachometer_pins', fan)
                self.assertEqual(fan.getint('tachometer_ppr'), 2)
                self.assertEqual(fan.getfloat('tachometer_poll_interval'), .0005)
                self.assertIn('heater_fan chamber_heater_fan',
                              profile['fan_feedback']['shutdown_fans'])

    def test_nozzle_shake_is_disabled_by_each_model_after_install(self):
        for name in ('K2Plus.cfg', 'K2Pro.cfg'):
            with self.subTest(model=name):
                profile = configparser.ConfigParser(
                    interpolation=None, strict=False,
                    inline_comment_prefixes=('#',))
                profile.read(self.klipper / name)
                self.assertIn('include cfs.cfg', profile.sections())
                self.assertFalse(profile.getboolean('box', 'clean_shake'))
                profile.clear()
                profile.read(self.klipper / 'cfs.cfg')
                self.assertNotIn('clean_shake', profile['box'])
                self.assertNotIn('clean_shake_accel', profile['box'])
                self.assertNotIn('clean_shake_right_x', profile['box'])

    def test_purge_cooling_uses_shared_five_second_dwell(self):
        for name in ('K2Plus.cfg', 'K2Pro.cfg'):
            with self.subTest(model=name):
                profile = configparser.ConfigParser(
                    interpolation=None, strict=False,
                    inline_comment_prefixes=('#',))
                profile.read(self.klipper / name)
                self.assertIn('include cfs.cfg', profile.sections())
                self.assertNotIn('snap_fan_dwell_ms', profile['box'])
                self.assertNotIn('snap_fan_speed', profile['box'])
                profile.read(self.klipper / 'cfs.cfg')
                self.assertEqual(profile['box'].getint('snap_fan_dwell_ms'),
                                 5000)
                self.assertEqual(profile['box'].getfloat('snap_fan_speed'), 1.)
                self.assertNotIn('intermediate_release_dwell_ms', profile['box'])

    def test_slow_rise_starts_at_head_centering_stop(self):
        for name in ('K2Plus.cfg', 'K2Pro.cfg'):
            with self.subTest(model=name):
                profile = configparser.ConfigParser(
                    interpolation=None, strict=False, inline_comment_prefixes=('#',))
                profile.read(self.klipper / name)
                center = profile['k2_homing_sequence'].getfloat('rise_center_z')
                self.assertEqual(center, 30.)
                self.assertEqual(profile['k2_homing_sequence'].getfloat(
                    'service_clearance'), 10.)
                self.assertNotIn('home_travel_speed', profile['prtouch'])
                self.assertNotIn('rise_slow_start_z', profile['z_align'])

    def test_bottom_alignment_speeds_match_model_drivetrain(self):
        for name, quick, slow, travel in (
                ('K2Plus.cfg', 30., 10., 30.),
                ('K2Pro.cfg', 15., 6.2, 10.)):
            with self.subTest(model=name):
                profile = configparser.ConfigParser(
                    interpolation=None, strict=False, inline_comment_prefixes=('#',))
                profile.read(self.klipper / name)
                align = profile['z_align']
                self.assertEqual(align.getfloat('quick_speed'), quick)
                self.assertEqual(align.getfloat('slow_speed'), slow)
                self.assertEqual(profile['printer'].getfloat('max_z_velocity'), travel)
                self.assertEqual(align.getfloat('blow_bed_start_z'), 60.)
                self.assertEqual(align.getfloat('rise_end_z'), 10.)
                self.assertNotIn('rise_distance', align)

    def test_stock_nozzle_curves_and_limits(self):
        models = {
            'K2Plus': (350, [(25, 260000), (220, 738), (350, 98)]),
            'K2Pro': (300, [(25, 98633), (220, 377), (320, 73)]),
        }
        for model, (limit, points) in models.items():
            with self.subTest(model=model):
                profile = configparser.ConfigParser(interpolation=None, strict=False)
                profile.read(self.klipper / (model + '.cfg'))
                heater = profile['extruder']
                sensor = profile['thermistor ' + heater['sensor_type']]
                self.assertEqual(heater.getfloat('max_temp'), limit)
                for i, (temperature, resistance) in enumerate(points, 1):
                    self.assertEqual(sensor.getfloat(f'temperature{i}'), temperature)
                    self.assertEqual(sensor.getfloat(f'resistance{i}'), resistance)

    def test_native_nozzle_thermal_adjustment_for_both_models(self):
        for model, stock_max, stock_adjust in (
                ('K2Plus', 350., .049956), ('K2Pro', 300., .040)):
            for flowtech in (False, True):
                for cartographer in (False, True):
                    for dxc2 in (False, True):
                        with self.subTest(model=model, flowtech=flowtech,
                                          cartographer=cartographer, dxc2=dxc2):
                            profile = configparser.ConfigParser(
                                interpolation=None, strict=False,
                                inline_comment_prefixes=('#',))
                            files = [self.klipper / (model + '.cfg'),
                                     self.klipper / 'prtouch.cfg',
                                     self.klipper / 'cfs.cfg']
                            if dxc2:
                                files.append(self.klipper / 'dxc2.cfg')
                            if flowtech:
                                files.append(self.klipper / 'micro-swiss-flowtech.cfg')
                            if cartographer:
                                files.extend((
                                    self.klipper / ('cartographer-' + model + '.cfg'),
                                    self.klipper / 'cartographer-macros.cfg'))
                            self.assertEqual(profile.read(files), [str(f) for f in files])

                            thermal = profile['z_thermal_adjust']
                            self.assertEqual(thermal['sensor_type'], 'temperature_combined')
                            self.assertEqual(thermal['sensor_list'], 'extruder')
                            self.assertEqual(thermal['combination_method'], 'mean')
                            self.assertEqual(thermal.getfloat('maximum_deviation'), 1.)
                            self.assertEqual(thermal.getfloat('min_temp'), -30.)
                            self.assertEqual(thermal.getfloat('max_temp'), 350.)
                            coeff = thermal.getfloat('temp_coeff')
                            expected_adjust = .030 if flowtech else stock_adjust
                            self.assertAlmostEqual(-coeff * (220. - 140.),
                                                   expected_adjust, places=8)
                            self.assertEqual(thermal.getfloat('max_z_adjustment'), 0.10)

                            heater = profile['extruder']
                            self.assertEqual(heater['sensor_type'], 'nozzle_thermistor')
                            self.assertEqual(heater.getfloat('min_temp'), -30.)
                            self.assertEqual(heater.getfloat('max_temp'),
                                             350. if flowtech else stock_max)
                            self.assertLessEqual(thermal.getfloat('min_temp'),
                                                 heater.getfloat('min_temp'))
                            self.assertGreaterEqual(thermal.getfloat('max_temp'),
                                                    heater.getfloat('max_temp'))

    def test_macro_names_survive_klipper_command_parsing(self):
        command_parts = re.compile(r'([A-Z_]+|[A-Z*])')
        for path in self.klipper.glob('*.cfg'):
            config = configparser.ConfigParser(interpolation=None,
                                               strict=False)
            config.read(path)
            for section in config.sections():
                if not section.startswith('gcode_macro '):
                    continue
                name = section.removeprefix('gcode_macro ').upper()
                parsed = ''.join(command_parts.split(name)[:3]).strip()
                with self.subTest(path=path.name, macro=name):
                    self.assertEqual(parsed, name)

    def test_native_slicer_fan_aliases_and_owner_override_order(self):
        command_parts = re.compile(r'([A-Z_]+|[A-Z*])')
        for name in ('K2Plus.cfg', 'K2Pro.cfg'):
            with self.subTest(model=name):
                profile = configparser.RawConfigParser(strict=False)
                profile.read(self.klipper / name)
                includes = [section.removeprefix('include ')
                            for section in profile.sections()
                            if section.startswith('include ')]
                self.assertIn('macros.cfg', includes)
                self.assertEqual(includes[-1], 'printer-overrides.cfg')
                profile.read(self.klipper / 'macros.cfg')
                for macro in ('M106', 'M107'):
                    alias = profile['gcode_macro ' + macro]['rename_existing']
                    self.assertRegex(alias, r'^M[0-9]+(?:\.[0-9]+)?$')
                    self.assertEqual(''.join(command_parts.split(alias)[:3]).strip(), alias)
                # An explicitly customized local macro still wins over defaults.
                profile.read_string('[gcode_macro M106]\nrename_existing: M106.9\ngcode: M106.9 S100\n')
                self.assertEqual(profile['gcode_macro M106']['rename_existing'], 'M106.9')
                self.assertEqual(profile['gcode_macro M106']['gcode'], 'M106.9 S100')

    def test_models_share_probe_detector_settings(self):
        def detector(model):
            profile = configparser.ConfigParser(interpolation=None, strict=False)
            profile.read(self.klipper / (model + '.cfg'))
            probe = profile['prtouch']
            return (float(probe['pres_ded_tkms']), probe['pres_tri_hold'],
                    probe['pres_tri_fter'])

        self.assertEqual(detector('K2Plus'), detector('K2Pro'))
        self.assertEqual(detector('K2Plus')[0], 128.0)

    def test_installed_auto_scrub_centers_and_reference_rows(self):
        for model, centers in [('K2Plus', (198, 152)), ('K2Pro', (170, 130))]:
            config = configparser.RawConfigParser(
                strict=False, inline_comment_prefixes=('#',))
            config.read(self.klipper / (model + '.cfg'))
            probe = config['prtouch']
            self.assertTrue(probe.getboolean('auto_scrub'))
            zone = config['extended_zone_transform']
            center = (probe.getfloat('scrub_x_start')
                      + probe.getfloat('scrub_x_end')) / 2
            width = 2 * float(probe['home_xy'].split(',')[0])
            self.assertEqual((center, width - center), centers)
            for x in centers:
                self.assertTrue(zone.getfloat('safe_x_min') < x
                                < zone.getfloat('safe_x_max'))
            y = (probe.getfloat('scrub_y_min')
                 + probe.getfloat('scrub_y_max')) / 2
            self.assertLess(y, zone.getfloat('extended_y_max'))
            for scanner in (False, True):
                if scanner:
                    config.read(self.klipper / ('cartographer-' + model + '.cfg'))
                mesh = config['bed_mesh']
                self.assertEqual(mesh['zero_reference_position'], probe['home_xy'])
                near = float(mesh['mesh_max'].split(',')[1])
                front = float(mesh['mesh_min'].split(',')[1])
                self.assertTrue(front < 2 * near - y < near < width)

    def test_models_share_one_z_preparation_path(self):
        shared = configparser.ConfigParser(interpolation=None, strict=False)
        shared.read(ROOT / 'printer/klipper/macros.cfg')
        start = shared['gcode_macro START_PRINT']['gcode']
        self.assertNotIn('gcode_macro PREPARE_Z', shared)
        self.assertNotIn('PREPARE_Z', start)
        self.assertEqual(start.count('HOME_FOR_PRINT'), 1)
        self.assertEqual(start.count('PREPARE_PRINT_Z BED_TEMP='), 1)
        self.assertNotIn('NOZZLE_CLEAN', start)
        for model in ('k2-plus', 'k2-pro'):
            profile = configparser.ConfigParser(interpolation=None, strict=False)
            profile.read(ROOT / ('printer/klipper/models/' + model + '.cfg'))
            with self.subTest(model=model):
                if model == 'k2-plus':
                    self.assertIn(
                        'PREPARE_Z TILT=1 {rawparams}',
                        profile['gcode_macro Z_TILT_ADJUST']['gcode'])
                else:
                    self.assertNotIn('gcode_macro Z_TILT_ADJUST', profile)

    def test_xy_homing_speed_and_retraction(self):
        for model in ('K2Plus', 'K2Pro'):
            profile = configparser.ConfigParser(
                interpolation=None, strict=False, inline_comment_prefixes=('#',))
            profile.read(self.klipper / (model + '.cfg'))
            for key in ('xy_service_speed', 'z_service_speed'):
                self.assertNotIn(key, profile['k2_homing_sequence'])
            self.assertEqual(profile.getfloat('k2_homing_sequence',
                                              'xy_backoff_speed'), 60)
            self.assertEqual(profile.getfloat('k2_homing_sequence',
                                              'xy_backoff'), 10)
            for axis in ('stepper_x', 'stepper_y'):
                with self.subTest(model=model, axis=axis):
                    rail = profile[axis]
                    speed = rail.getfloat('homing_speed')
                    self.assertEqual(speed, 120)
                    self.assertEqual(rail.getfloat('homing_retract_speed',
                                                   fallback=speed), 100)
                    self.assertNotIn('homing_retract_dist', rail)
                    self.assertEqual(rail.getfloat('second_homing_speed'), 50)
            self.assertEqual(profile.getfloat('stepper_z', 'homing_speed'), 5)

    def test_cartographer_profiles_install_and_inherit_model_reference(self):
        shared = self.klipper / 'cartographer-macros.cfg'
        self.assertTrue(shared.is_file())
        for model in ['K2Plus', 'K2Pro']:
            profile = self.klipper / ('cartographer-' + model + '.cfg')
            local = configparser.ConfigParser(
                interpolation=None, inline_comment_prefixes=('#',))
            local.read(profile)
            self.assertIn('include cartographer-macros.cfg', local.sections())
            self.assertFalse(any(s.startswith('gcode_macro ') for s in local.sections()))
            self.assertNotIn('zero_reference_position', local['bed_mesh'])
            self.assertEqual(local['cartographer scan']['mesh_direction'], 'x')
            self.assertEqual(local['cartographer scan']['mesh_path'], 'snake')
            self.assertEqual(local['cartographer']['register_as_probe'].lower(), 'false')
            self.assertEqual(local['mcu cartographer']['serial'], '/dev/k2-cartographer')
            self.assertNotIn('serial', local['cartographer'])
            merged = configparser.ConfigParser(
                interpolation=None, strict=False, inline_comment_prefixes=('#',))
            merged.read(self.klipper / (model + '.cfg'))
            reference = merged['bed_mesh']['zero_reference_position']
            merged.read([profile, shared])
            self.assertEqual(merged['bed_mesh']['zero_reference_position'], reference)
            self.assertEqual(merged['gcode_macro BED_MESH_CALIBRATE']['rename_existing'],
                             '_CARTOGRAPHER_MESH_BASE')
        self.assertFalse((self.klipper / 'cartographer.cfg').exists())

    def test_pro_single_switch_clearance(self):
        profile = configparser.ConfigParser(
            interpolation=None, strict=False, inline_comment_prefixes=('#',))
        profile.read(self.klipper / 'K2Pro.cfg')
        self.assertNotIn('stepper_z1', profile)
        self.assertEqual(profile['stepper_z']['gear_ratio'], '64:20')
        self.assertEqual(profile['z_align']['endstop_pin_z'], 'PA15')
        self.assertEqual(profile['z_align'].getint('zes_untrig', fallback=1), 1)
        axes = profile['motor_control']['motor_axes'].split(',')
        self.assertEqual([axis.strip() for axis in axes], ['x', 'y'])

    def test_pro_motor_stalls_and_homing_endstops(self):
        profile = configparser.ConfigParser(interpolation=None, strict=False)
        profile.read(self.klipper / 'K2Pro.cfg')
        for axis, step, stall, endstop in (('x', 'PB8', 'PB12', 'PB11'),
                                           ('y', 'PB10', 'PB11', 'PB12')):
            with self.subTest(axis=axis):
                rail = profile['stepper_' + axis]
                self.assertEqual(rail['step_pin'], step)
                self.assertEqual(profile['motor_control'][f'motor_{axis}_stall'], stall)
                self.assertEqual(rail['endstop_pin'], endstop)

    def test_archive_rejects_service_definitions_scripts_and_executables(self):
        for name, content, mode in [
            ('printer/klipper/camera.service', b'[Service]\n', 0o644),
            ('printer/klipper/service.cfg', b'[Unit]\n[Service]\n', 0o644),
            ('printer/klipper/start.cfg', b'#!/bin/sh\n', 0o644),
            ('printer/klipper/native-screen.cfg', b'configuration', 0o755),
        ]:
            with self.subTest(name=name, mode=mode):
                archive = self.root / 'invalid.tar.gz'
                with tarfile.open(archive, 'w:gz') as stream:
                    for filename, payload, permissions in [('LICENSE', b'license', 0o644), (name, content, mode)]:
                        member = tarfile.TarInfo(filename)
                        member.size = len(payload)
                        member.mode = permissions
                        stream.addfile(member, io.BytesIO(payload))
                with self.assertRaisesRegex(ValueError, 'Non-configuration|service definition'):
                    validate_payload.validate_archive(archive)

    def test_archive_rejects_application_defaults(self):
        archive = self.root / 'application.tar.gz'
        with tarfile.open(archive, 'w:gz') as stream:
            for filename in ('LICENSE', 'printer/camera/camera.json'):
                payload = b'{}'
                member = tarfile.TarInfo(filename)
                member.size = len(payload)
                stream.addfile(member, io.BytesIO(payload))
        with self.assertRaisesRegex(ValueError, 'Unexpected printer configuration location'):
            validate_payload.validate_archive(archive)

    def test_archive_rejects_symlink_even_with_config_suffix(self):
        archive = self.root / 'invalid.tar.gz'
        with tarfile.open(archive, 'w:gz') as stream:
            link = tarfile.TarInfo('printer/klipper/link.cfg')
            link.type = tarfile.SYMTYPE
            link.linkname = 'elsewhere'
            stream.addfile(link)
        with self.assertRaisesRegex(ValueError, 'Non-configuration'):
            validate_payload.validate_archive(archive)

    def test_runtime_database_is_protected(self):
        path = self.payload / 'etc/apk/world'
        path.parent.mkdir(parents=True)
        path.write_text('unexpected package state')
        with self.assertRaisesRegex(ValueError, 'protected runtime'):
            validate_payload.validate_installed(self.payload)

    def test_model_include_must_resolve_after_installation(self):
        (self.klipper / 'prtouch.cfg').unlink()
        with self.assertRaisesRegex(ValueError, 'includes do not resolve'):
            validate_payload.validate_installed(self.payload)

    def test_saved_calibration_and_active_overrides_are_rejected(self):
        profile = self.klipper / 'K2Plus.cfg'
        profile.write_text(profile.read_text() + '\n#*# [bed_mesh default]\n#*# points = 0.1\n')
        with self.assertRaisesRegex(ValueError, 'calibration must remain local'):
            validate_payload.validate_installed(self.payload)
        profile.write_text(profile.read_text().split('\n#*#')[0])
        (self.klipper / 'printer-overrides.cfg').write_text('[mcu]\nserial: installation-specific\n')
        with self.assertRaisesRegex(ValueError, 'empty template'):
            validate_payload.validate_installed(self.payload)

    def test_application_defaults_are_not_config_payload(self):
        path = self.payload / 'etc/k2-unlocked/defaults/camera/camera.json'
        path.parent.mkdir(parents=True)
        path.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'protected runtime'):
            validate_payload.validate_installed(self.payload)


if __name__ == '__main__':
    unittest.main()
