"""Exercise the parked capture and its delayed callback with Klipper delimiters."""

import ast
import configparser
import unittest

from test_macro_rendering import ENV, ROOT, printer


class TimelapsePauseTests(unittest.TestCase):
    def setUp(self):
        self.config = configparser.RawConfigParser(strict=False)
        self.config.read(ROOT / 'timelapse.cfg')
        self.config.read(ROOT / 'macros.cfg')
        self.capture = 'gcode_macro TIMELAPSE_TAKE_FRAME'
        self.wait = 'delayed_gcode _WAIT_TIMELAPSE_TAKE_FRAME'
        self.tl = {key.removeprefix('variable_'): ast.literal_eval(value)
                   for key, value in self.config[self.capture].items()
                   if key.startswith('variable_')}
        self.tl.update(enable=True, macro={'pause': 'PAUSE_BASE', 'resume': 'RESUME_BASE'})
        self.tl['park']['enable'] = True
        self.device = printer('plus')
        self.device[self.capture] = self.tl
        self.device['gcode_macro HYPERLAPSE'] = {'run': True}
        self.device['toolhead'].update(extruder='extruder', position={'z': 20}, axis_maximum={'z': 350})
        self.device['extruder']['can_extrude'] = True
        self.device['gcode_move'] = dict(speed_factor=1, extrude_factor=1, speed=1000,
                                         absolute_coordinates=True, absolute_extrude=True,
                                         gcode_position={'z': 20, 'e': 10})

    def commands(self, section, **params):
        return ENV.from_string(self.config[section]['gcode']).render(
            printer=self.device, params=params, action_respond_info=lambda message: '',
            **self.tl).strip()

    def test_existing_pause_blocks_parked_capture(self):
        self.device['pause_resume']['is_paused'] = True
        for timer in (True, False):
            self.device['gcode_macro HYPERLAPSE']['run'] = timer
            self.assertEqual(self.commands(self.capture, HYPERLAPSE=str(timer)), '')

    def test_resume_requires_capture_ownership_and_live_pause(self):
        for owner, paused in ((False, True), (True, False), (False, False)):
            self.tl.update(is_paused=owner, takingframe=False)
            self.device['pause_resume']['is_paused'] = paused
            commands = self.commands(self.wait)
            self.assertNotIn('RESUME_BASE', commands)
            self.assertNotIn('G0 ', commands)

    def test_capture_waits_then_resumes_once(self):
        start = self.commands(self.capture, HYPERLAPSE='True')
        self.assertLess(start.index('PAUSE_BASE'), start.index('VARIABLE=is_paused VALUE=True'))
        self.tl.update(is_paused=True, takingframe=True)
        self.device['pause_resume']['is_paused'] = True
        self.assertIn('UPDATE_DELAYED_GCODE', self.commands(self.wait))
        self.assertNotIn('RESUME_BASE', self.commands(self.wait))
        self.tl['takingframe'] = False
        finished = self.commands(self.wait)
        self.assertEqual(finished.count('RESUME_BASE'), 1)
        self.assertIn('VARIABLE=is_paused VALUE=False', finished)
        self.assertIn('_TIMELAPSE_RESTORE', finished)

    def test_takeover_retains_cleanup_until_manual_resume(self):
        self.device['pause_resume']['is_paused'] = True
        self.device['gcode_macro PAUSE'] = dict(nozzle_target=0, part_cooling=0)
        self.tl.update(is_paused=True, takingframe=True, restore_pending=True)
        self.assertNotIn('VARIABLE=restore_pending VALUE=False', self.commands('gcode_macro PAUSE'))
        self.tl['is_paused'] = False
        callback = self.commands(self.wait)
        self.assertNotIn('VARIABLE=restore_pending VALUE=False', callback)
        self.assertNotIn('RESUME_BASE', callback)
        self.assertIn('VARIABLE=restore_pending VALUE=False', self.commands('gcode_macro CANCEL_PRINT'))
        resume = self.commands('gcode_macro RESUME')
        self.assertLess(resume.index('RESUME_BASE'), resume.index('_TIMELAPSE_RESTORE'))
        helper = 'gcode_macro _TIMELAPSE_RESTORE'
        self.assertEqual(self.commands(helper), '')
        self.device['pause_resume']['is_paused'] = False
        self.tl['restore'].update(retracted=True, e=123)
        for hot in (True, False):
            self.device['extruder']['can_extrude'] = hot
            cleanup = self.commands(helper)
            self.assertEqual('G0 E' in cleanup, hot)
            self.assertIn('M82', cleanup)
            self.assertIn('G92 E123', cleanup)
            self.assertIn('VARIABLE=restore_pending VALUE=False', cleanup)
        self.tl['restore']['absolute']['extrude'] = False
        self.assertNotIn('M82', self.commands(helper))
        self.tl['restore_pending'] = False
        self.assertEqual(self.commands(helper), '')

    def test_operator_pause_cancels_automatic_resume(self):
        self.device['pause_resume']['is_paused'] = True
        self.tl.update(is_paused=True, takingframe=True)
        commands = self.commands('gcode_macro PAUSE')
        self.assertIn('VARIABLE=is_paused VALUE=False', commands)
        self.assertNotIn('RESUME_BASE', commands)
        self.assertNotIn('PAUSE_BASE', commands)
        self.assertIn('VARIABLE=nozzle_target', commands)
        self.assertNotIn('G1 E', commands)

    def test_cancel_and_manual_resume_revoke_ownership(self):
        self.device['pause_resume']['is_paused'] = True
        self.tl.update(is_paused=True, takingframe=True)
        self.device['gcode_macro PAUSE'] = dict(nozzle_target=0, part_cooling=0)
        for name in ('CANCEL_PRINT', 'RESUME'):
            commands = self.commands('gcode_macro ' + name)
            self.assertLess(commands.index('VARIABLE=is_paused VALUE=False'),
                            commands.index(name + '_BASE'))

    def test_unparked_capture_does_not_take_pause_ownership(self):
        self.device['pause_resume']['is_paused'] = True
        self.tl['park']['enable'] = False
        commands = self.commands(self.capture, HYPERLAPSE='True')
        self.assertIn('_TIMELAPSE_NEW_FRAME', commands)
        self.assertNotIn('PAUSE_BASE', commands)
