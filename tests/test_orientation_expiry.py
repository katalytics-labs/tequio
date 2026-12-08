"""Inspection-only target selection with real claimed rows and passive CLI reads."""
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import unittest

import test_lifecycle as fixtures
from tequio.orientation import orient


class OrientationExpiry(unittest.TestCase):
    setUp = fixtures.Lifecycle.setUp
    tearDown = fixtures.Lifecycle.tearDown
    task = fixtures.Lifecycle.task
    add = fixtures.Lifecycle.add

    def row(self, tid, expired=False, status='running', operation=None):
        return {'id': tid, 'status': status, 'lease_expired': expired,
                'verification': operation or {}, 'dispatchable': status == 'ready',
                'documentation_policy_valid': True, 'security': {'state': 'not-applicable'}}

    def assert_inspection(self, result, tid):
        self.assertEqual(result['stage'], 'reconcile-active-work')
        self.assertEqual(result['next']['skill'], 'tequio-pickup')
        self.assertEqual(result['next']['task'], tid)
        self.assertTrue(result['next']['reason'].startswith('Inspect'))
        self.assertIn('not a product-readiness or release authorization', result['scope'])

    def test_first_expired_active_row_matrix_including_phase_drift_and_review(self):
        current = {'analysis': 'current', 'plan': 'current'}
        for statuses in (('running', 'review'), ('review', 'running')):
            for expired, expected in (((False, True), 'B'), ((True, False), 'A'), ((True, True), 'A')):
                for drift in (False, True):
                    with self.subTest(statuses=statuses, expired=expired, drift=drift):
                        rows = [self.row(tid, exp, status) for tid, exp, status in zip(('A', 'B'), expired, statuses)]
                        phases = dict(current, plan='stale') if drift else current
                        self.assert_inspection(orient(phases, rows), expected)
                        if all(expired):
                            self.assert_inspection(orient(phases, list(reversed(rows))), 'B')

    def test_observed_operation_precedes_expired_row_and_keeps_input_order(self):
        phases = {'analysis': 'stale', 'plan': 'current'}
        operations = ({'lock_held': True}, {'observed_group_live': True},
                      *({'attempt': {'state': state}} for state in
                        ('preparing', 'launching', 'running', 'stopped', 'unknown')))
        for operation in operations:
            with self.subTest(operation=operation):
                rows = [self.row('A', True), self.row('B', False, 'review', operation)]
                self.assert_inspection(orient(phases, rows), 'B')
                rows[0]['verification'] = operation
                self.assert_inspection(orient(phases, rows), 'A')

    def test_phase_only_neither_expired_and_inactive_cases_keep_normal_routing(self):
        current = {'analysis': 'current', 'plan': 'current'}
        rows = [self.row('A'), self.row('B')]
        result = orient(current, rows)
        self.assertEqual((result['stage'], result['next']['skill'], result['next']['task']),
                         ('implementation', 'tequio-build', 'A'))
        self.assert_inspection(orient(dict(current, analysis='stale'), rows), 'A')
        self.assert_inspection(orient(dict(current, plan='stale'), list(reversed(rows))), 'B')
        inactive = [self.row('DONE', True, 'done'), self.row('SUPERSEDED', True, 'superseded'),
                    self.row('READY', True, 'ready')]
        result = orient(current, inactive)
        self.assertEqual((result['stage'], result['next']['task']), ('ready-to-implement', 'READY'))
        result = orient(dict(current, analysis='stale'), [])
        self.assertEqual((result['stage'], result['next']['skill'], result['next']['task']),
                         ('analysis', 'tequio-redirect', None))
        result = orient(current, [])
        self.assertEqual(result['stage'], 'todo-preparation')

    def image(self):
        result = {}
        for p in sorted(self.root.rglob('*')):
            key = str(p.relative_to(self.root))
            if p.is_symlink():
                result[key] = ('link', os.readlink(p), p.lstat().st_mode & 0o777)
            elif p.is_dir():
                result[key] = ('directory', p.stat().st_mode & 0o777)
            else:
                result[key] = ('file', p.read_bytes(), p.stat().st_mode & 0o777)
        return result

    def observe_cli(self, *args):
        before = self.image()
        p = subprocess.run([sys.executable, '-B', str(fixtures.ROOT / 'bin/tequio'),
                            '--project', str(self.root), '--workspace', 'fixture', *args],
                           capture_output=True, text=True,
                           env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
        self.assertEqual(self.image(), before)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout), p.stdout

    def test_actual_status_and_compact_resume_target_only_expired_claim_readonly(self):
        a, b = self.task('A'), self.task('B')
        a['scope'] = b['scope'] = 'PRIVATE_TASK_BODY_SENTINEL'
        self.add(a, b)
        claims = [self.w.claim('owner-a', 'A'), self.w.claim('owner-b', 'B')]
        self.w.checkpoint('PRIVATE_CHECKPOINT_SENTINEL', 'PRIVATE_NEXT_SENTINEL')
        with contextlib.closing(sqlite3.connect(self.w.path / 'state.sqlite3')) as con:
            con.execute('UPDATE tasks SET lease=? WHERE id=?', (time.time() - 1, 'B'))
            con.commit()
        status, raw_status = self.observe_cli('status')
        self.assertEqual([(t['id'], t['status'], t['owner'], t['lease_expired']) for t in status['tasks']],
                         [('A', 'running', 'owner-a', False), ('B', 'running', 'owner-b', True)])
        self.assert_inspection(status['workflow'], 'B')
        compact, raw_compact = self.observe_cli('resume', '--summary')
        self.assertEqual(set(compact), {'schema_version', 'workspace', 'workflow', 'counts', 'changes',
                                       'context', 'checkpoint', 'focus', 'active', 'execution_checkpoints', 'usage'})
        self.assertEqual(compact['schema_version'], 1)
        self.assertEqual(compact['workspace'], 'fixture')
        self.assertEqual(compact['workflow']['stage'], 'reconcile-active-work')
        self.assertEqual(compact['workflow']['next']['skill'], 'tequio-pickup')
        self.assertEqual(compact['workflow']['next']['task'], 'B')
        self.assertEqual(compact['focus']['task'], 'B')
        self.assertEqual(compact['counts'], {'running': 2})
        self.assertEqual(compact['active']['count'], 2)
        for claim in claims:
            self.assertNotIn(claim['token'], raw_status)
            self.assertNotIn(claim['token'], raw_compact)
        self.assertNotIn('PRIVATE_', raw_compact)
        self.assertNotIn('tasks', compact)


if __name__ == '__main__':
    unittest.main()
