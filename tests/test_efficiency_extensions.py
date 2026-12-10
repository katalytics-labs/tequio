"""Compose real provenance/acknowledgment APIs with explicitly synthetic actors."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_efficiency_baseline as baseline
from tequio.core import Error
from tequio.execution_progress import progress
from tequio.reporting import proof
from tequio.revision import binding


class CombinedExtensions(unittest.TestCase):
    def setUp(self):
        local = Path(__file__).resolve().parents[1] / '.tequio/tmp/combined-fixtures'
        local.mkdir(parents=True, exist_ok=True)
        # Compose a fixture instance; importing its class into module scope or
        # subclassing it would accidentally rerun the whole provenance suite.
        self.fixture = baseline.Provenance('runTest')
        with patch.object(tempfile, 'tempdir', str(local)):
            self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.w = self.fixture.w
        self.root = self.fixture.root

    def configure(self, version):
        policy = {'mode': 'next-chunk', 'scope': 'Synthetic combined API observation only.',
                  'tasks': ['Task-A', 'Task-B'], 'integration_branch': None,
                  'allow_local_commits': False, 'allow_local_merges': False,
                  'allow_push': False, 'parallel_writers': 1,
                  'execution_checkpoints': {'version': version, 'wall_minutes': 30,
                                            'max_verifications_per_task': 2}}
        (self.w.path / 'run-policy.json').write_text(json.dumps(policy))

    def start(self, version=2):
        self.configure(version)
        self.fixture.source()
        before = (self.root / 'docs/guide.md').read_bytes()
        saved = self.w.checkpoint('Observe genuine source capture before replacement',
                                  'Qualify a reviewed replacement against current behavior')
        self.fixture.inherit()
        self.assertEqual(binding(self.w, self.fixture.body('Task-B'))['version'], 2)
        claim = self.w.claim('synthetic-combined-worker', 'Task-B')
        self.assertTrue(self.w.verify('Task-B', claim['token'])['passed'])
        return claim, saved, before

    def finish(self, claim):
        with self.assertRaises(Error):
            self.w.complete('Task-B', claim['token'], 'Acknowledgment cannot replace documentation and review.')
        self.fixture.document(claim)
        with self.assertRaises(Error):
            self.w.complete('Task-B', claim['token'], 'Fresh checks and documentation do not replace review.')
        report = 'reviews/combined-current.md'
        (self.w.path / report).write_text(
            'Synthetic deterministic fixture review exercises current receipt guards only. '
            'It is not actual independent semantic review or model behavior evidence. '
            'The replacement uses new checks and documentation, never source approval.')
        self.w.review('Task-B', claim['token'], 'synthetic-current-reviewer',
                      'correctness', report, [])
        self.w.complete('Task-B', claim['token'], 'Current fixture acceptance with fresh evidence.')

    def test_inheritance_new_target_counts_and_acknowledgment(self):
        claim, saved, before = self.start()
        self.assertEqual(saved['context']['task_ids'], ['Task-A'])
        self.assertEqual(saved['execution_acknowledgment']['baseline'], {'Task-A': 0})
        current = progress(self.root, 'fixture', 'Task-B')
        self.assertEqual(current['execution_checkpoints']['acknowledgment']['state'], 'current')
        self.assertEqual(current['tasks'][0]['published_verifications'], 1)
        self.assertEqual(current['tasks'][0]['verifications_since_acknowledgment'], 1)
        with self.w.transaction() as con:
            con.execute("UPDATE events SET at=? WHERE seq=(SELECT MAX(seq) FROM events WHERE kind='verified')",
                        (saved['at'] - 100,))
        self.assertEqual(progress(self.root, 'fixture', 'Task-B')['tasks'][0]
                         ['verifications_since_acknowledgment'], 1)
        app = self.root / 'src/app.py'
        app.write_text('denied fixture behavior')
        self.assertFalse(self.w.verify('Task-B', claim['token'])['passed'])
        app.write_text('accepted fixture behavior')
        self.assertTrue(self.w.verify('Task-B', claim['token'])['passed'])
        current = progress(self.root, 'fixture', 'Task-B')
        self.assertEqual(current['tasks'][0]['published_verifications'], 3)
        self.assertEqual(current['tasks'][0]['successful_verifications'], 2)
        self.assertEqual(current['tasks'][0]['verifications_since_acknowledgment'], 3)
        self.assertTrue(current['execution_checkpoints']['checkpoint_required'])
        self.w.checkpoint('Acknowledge the actual replacement correction history',
                          'Documentation and real required review remain outstanding')
        acknowledged = progress(self.root, 'fixture', 'Task-B')
        self.assertEqual(acknowledged['tasks'][0]['published_verifications'], 3)
        self.assertEqual(acknowledged['tasks'][0]['verifications_since_acknowledgment'], 0)
        self.assertIn({'reason': 'verification-threshold-acknowledged', 'task': 'Task-B'},
                      acknowledged['execution_checkpoints']['acknowledged_thresholds'])
        self.assertFalse(acknowledged['execution_checkpoints']['checkpoint_required'])
        self.finish(claim)
        self.assertEqual((self.root / 'docs/guide.md').read_bytes(), before)
        self.assertEqual(proof(self.root, 'fixture', 'Task-B')['tasks'][0]['evidence'], 'current')
        self.assertFalse(progress(self.root, 'fixture', 'Task-B')
                         ['execution_checkpoints']['checkpoint_required'])
        print('combined acceptance: genuine inherited docs unchanged, new-target publications, failure correction, acknowledgment and fresh target gates asserted')

    def test_capture_event_tamper_breaks_acceptance_and_global_acknowledgment(self):
        claim, saved, before = self.start()
        self.finish(claim)
        self.assertEqual(proof(self.root, 'fixture', 'Task-B')['tasks'][0]['evidence'], 'current')
        capture = self.fixture.meta('documentation-capture:Task-A')
        with self.w.transaction() as con:
            row = tuple(con.execute('SELECT seq,at,kind,data FROM events WHERE seq=?',
                                    (capture['event'],)).fetchone())
            self.assertLessEqual(row[0], saved['execution_acknowledgment']['barrier'])
            con.execute('UPDATE events SET at=? WHERE seq=?', (row[1] + 1, row[0]))
        self.assertNotEqual(proof(self.root, 'fixture', 'Task-B')['tasks'][0]['evidence'], 'current')
        observed = progress(self.root, 'fixture', 'Task-B')
        self.assertEqual(observed['execution_checkpoints']['acknowledgment']['state'], 'unknown')
        self.assertIsNone(observed['tasks'][0]['verifications_since_acknowledgment'])
        self.assertTrue(observed['execution_checkpoints']['checkpoint_required'])
        with self.w.transaction() as con:
            con.execute('UPDATE events SET at=?,kind=?,data=? WHERE seq=?',
                        (row[1], row[2], row[3], row[0]))
        self.assertEqual(proof(self.root, 'fixture', 'Task-B')['tasks'][0]['evidence'], 'current')
        self.assertEqual(progress(self.root, 'fixture', 'Task-B')
                         ['execution_checkpoints']['acknowledgment']['state'], 'current')
        self.fixture.meta('documentation-capture:Task-A', None)
        self.assertNotEqual(proof(self.root, 'fixture', 'Task-B')['tasks'][0]['evidence'], 'current')
        # Event advice counts publications; it does not certify current acceptance.
        self.assertEqual(progress(self.root, 'fixture', 'Task-B')
                         ['execution_checkpoints']['acknowledgment']['state'], 'current')
        self.assertEqual((self.root / 'docs/guide.md').read_bytes(), before)
        print('combined corruption: original capture-event tampering invalidates target proof and filtered global anchor; metadata-only loss remains an acceptance failure')

    def test_version_one_still_uses_cumulative_unfinished_threshold(self):
        claim, saved, before = self.start(version=1)
        self.assertNotIn('execution_acknowledgment', saved)
        self.assertTrue(self.w.verify('Task-B', claim['token'])['passed'])
        self.w.checkpoint('Legacy checkpoint retains cumulative correction observations',
                          'Required target acceptance remains open')
        observed = progress(self.root, 'fixture', 'Task-B')
        self.assertEqual(observed['schema_version'], 1)
        self.assertNotIn('acknowledgment', observed['execution_checkpoints'])
        self.assertNotIn('verifications_since_acknowledgment', observed['tasks'][0])
        self.assertEqual(observed['tasks'][0]['published_verifications'], 2)
        self.assertTrue(observed['execution_checkpoints']['checkpoint_required'])
        self.finish(claim)
        self.assertEqual((self.root / 'docs/guide.md').read_bytes(), before)
        print('combined legacy: v1 checkpoints keep cumulative unfinished warnings while v2 provenance still requires fresh target acceptance')
