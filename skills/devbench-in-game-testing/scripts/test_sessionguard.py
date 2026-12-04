"""Offline tests: no game, OBS, network or real profile operations."""
import tempfile
import unittest
from pathlib import Path

from sessionguard import (AttemptBudget, CleanupSteps, Deadline, DeadlineExceeded, ProcessOwner, Refusal,
                          require_frame, require_game_capture, require_papyrus_call, require_result)


class Clock:
    def __init__(self):
        self.t = 0

    def monotonic(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


class Guards(unittest.TestCase):
    def test_reserve_and_restart(self):
        clock = Clock()
        deadline = Deadline(20, 4, clock).start()
        clock.t = 15.5
        with self.assertRaises(DeadlineExceeded):
            deadline.cap(8, "blocking call")
        self.assertEqual(deadline.cap(8, "fractional call", floor=0), 0.5)
        with self.assertRaises(DeadlineExceeded):
            deadline.nap(8, "settle")
        self.assertEqual(clock.t, 16)
        self.assertEqual(deadline.remaining(), 4)
        with self.assertRaises(Refusal):
            deadline.start()

    def test_invalid_deadlines(self):
        for budget, reserve in ((0, 0), (4, 4), (4, -1), (float('nan'), 0),
                                (float('inf'), 0)):
            with self.subTest(budget=budget, reserve=reserve), self.assertRaises(ValueError):
                Deadline(budget, reserve)
        with self.assertRaises(Refusal):
            Deadline(20, 4).cap(2, "unstarted")

    def test_failed_attempt_counts_and_prevents_retry(self):
        attempts = AttemptBudget(1)
        launches = []
        def launch():
            attempts.consume()
            launches.append('attempted')
            raise OSError('startup failed')
        with self.assertRaises(OSError):
            launch()
        with self.assertRaises(Refusal):
            launch()
        self.assertEqual(launches, ['attempted'])
        self.assertEqual(attempts.used, 1)

    def test_embedded_health_failure_is_not_success(self):
        health = {'ok': True, 'devbenchVersion': {'CALL-FAILED': 'main-thread timeout'}}
        self.assertIs(require_result(health, 'transport'), health)
        with self.assertRaisesRegex(Refusal, 'main-thread timeout'):
            require_result(health['devbenchVersion'], 'required state')

    def test_distinct_tasks_do_not_share_attempts(self):
        startup = AttemptBudget(3, used=2)
        camera = AttemptBudget(3, used=1)
        self.assertEqual(camera.consume('verify camera'), 2)
        self.assertEqual(camera.consume('verify camera'), 3)
        with self.assertRaises(Refusal):
            camera.consume('verify camera')
        self.assertEqual(startup.consume('establish readiness'), 3)
        capture = AttemptBudget(3)
        self.assertEqual(capture.consume('capture baseline'), 1)

    def test_resumed_task_keeps_its_exhausted_allowance(self):
        first = AttemptBudget(3, used=2)
        first.consume('verify camera')
        resumed = AttemptBudget(3, used=first.used)
        with self.assertRaises(Refusal):
            resumed.consume('verify camera in a new client')
        for used in (-1, True, 1.5, '2'):
            with self.subTest(used=used), self.assertRaises(ValueError):
                AttemptBudget(3, used=used)

    def test_papyrus_successful_void_and_required_values(self):
        # Actual successful SetAngle payload: null is the declared return, not missing data.
        void = {'called': True, 'returned': None, 'returnedType': 'none'}
        self.assertIs(require_papyrus_call(void, 'SetAngle', returns_void=True), void)
        for returned, kind in ((False, 'bool'), (0.0, 'float')):
            value = {'called': True, 'returned': returned, 'returnedType': kind}
            self.assertIs(require_papyrus_call(value, 'required query'), value)
        with self.assertRaises(Refusal):
            require_papyrus_call(void, 'required query')

    def test_papyrus_void_does_not_mask_missing_metadata_or_errors(self):
        for result in ({'called': True}, {'called': False, 'returned': None, 'returnedType': 'none'},
                       {'called': True, 'returned': None},
                       {'called': True, 'returned': None, 'returnedType': 'bool'},
                       {'called': True, 'returned': False, 'returnedType': 'none'},
                       {'error': 'VM failed'}, {'_httpError': 504}):
            with self.subTest(result=result), self.assertRaises(Refusal):
                require_papyrus_call(result, 'SetAngle', returns_void=True)
        for result in ({'called': True, 'returned': False},
                       {'called': True, 'returned': False, 'returnedType': 'none'}):
            with self.subTest(result=result), self.assertRaises(Refusal):
                require_papyrus_call(result, 'required query')

    def test_capture_mode_and_missing_evidence(self):
        for result in ({}, {'mode': 'display'}, {'mode': 'none'},
                       {'mode': 'game', 'CALL-FAILED': 'failure'}):
            with self.subTest(result=result), self.assertRaises(Refusal):
                require_game_capture(result)
        good = {'mode': 'game'}
        self.assertIs(require_game_capture(good), good)

    def test_frames_need_file_counter_and_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'frame.png'
            path.write_bytes(b'not a decoded image; structural validation only')
            good = {'path': str(path), 'frame': 9}
            self.assertIs(require_frame(good, previous=8), good)
            for frame in (None, 8, 7, -1, True, '9', float('nan')):
                with self.subTest(frame=frame), self.assertRaises(Refusal):
                    require_frame(dict(good, frame=frame), previous=8)
            for value in ({'frame': 10}, {'path': str(path)},
                          dict(good, path=tmp), dict(good, path=str(path) + '.missing'),
                          dict(good, _httpError='capture failed')):
                with self.subTest(value=value), self.assertRaises(Refusal):
                    require_frame(value)

    def test_cleanup_continues_after_action_and_logging_errors(self):
        actions = []
        def broken_log(row):
            raise OSError('disk full')
        def broken_stop():
            actions.append('stop')
            raise RuntimeError('stop failed')
        cleanup = CleanupSteps(emit=broken_log)
        cleanup.step('stop', broken_stop)
        cleanup.step('restore', lambda: actions.append('restore') or {'restored': True})
        self.assertEqual(actions, ['stop', 'restore'])
        self.assertIn('stop failed', cleanup.rows[0]['error'])
        self.assertIn('disk full', cleanup.rows[0]['log_error'])
        self.assertTrue(cleanup.rows[1]['result']['restored'])

    def test_recording_owner_is_not_inherited(self):
        pid = [12]
        owner = ProcessOwner(getpid=lambda: pid[0])
        owner.check()
        pid[0] = 14
        with self.assertRaisesRegex(Refusal, 'belongs to driver pid 12'):
            owner.check()


if __name__ == '__main__':
    unittest.main()
