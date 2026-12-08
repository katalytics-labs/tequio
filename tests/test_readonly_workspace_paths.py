"""Real SQLite path selection and passive observation of enclosing filesystems."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import test_lifecycle as fixtures
from tequio.core import Error, Workspace
from tequio.freshness import snapshot
from tequio.install import install
from task_review_fixtures import reviewed_import


class ReadonlyWorkspacePaths(unittest.TestCase):
    task = fixtures.Lifecycle.task
    add = fixtures.Lifecycle.add
    report = fixtures.Lifecycle.report
    docs = fixtures.Lifecycle.docs
    finish = fixtures.Lifecycle.finish

    def project(self, name):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        parent = Path(temp.name).resolve()
        root = parent / name
        root.mkdir()
        (parent / 'owner-sentinel').write_bytes(b'Owner bytes\x00\xff\n')
        (root / 'brief.md').write_text('An isolated path selection fixture.\n')
        return parent, root

    def prepared(self, root, workspace='fixture'):
        w = Workspace.create(root, workspace, root / 'brief.md')
        (w.path / 'analysis/requirements.md').write_text('Preserve selected database identity.\n')
        w.record('analysis')
        (w.path / 'plans/delivery.md').write_text('Exercise real claims and current evidence.\n')
        w.record('plan')
        return w

    def image(self, parent):
        result = {}
        for p in sorted(parent.rglob('*')):
            key = str(p.relative_to(parent))
            if p.is_symlink():
                result[key] = ('symlink', os.readlink(p))
            elif p.is_dir():
                result[key] = ('directory',)
            elif p.is_file():
                result[key] = ('file', hashlib.sha256(p.read_bytes()).hexdigest())
            else:
                result[key] = ('other',)
        return result

    def passive(self, parent, operation):
        before = self.image(parent)
        try:
            return operation()
        finally:
            self.assertEqual(before, self.image(parent), 'Passive read changed enclosing tree')

    def cli(self, root, *args, launcher=None, workspace='fixture'):
        return subprocess.run(
            [sys.executable, str(launcher or fixtures.ROOT / 'bin/tequio'),
             '--project', str(root), '--workspace', workspace, *args],
            capture_output=True, text=True, env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})

    def read_cli(self, parent, root, *args, launcher=None, workspace='fixture', code=0):
        p = self.passive(parent, lambda: self.cli(root, *args, launcher=launcher, workspace=workspace))
        self.assertEqual(p.returncode, code, p.stderr)
        return json.loads(p.stdout) if code == 0 else p

    def assert_empty(self, value, root):
        self.assertEqual(value['workspace'], str(root / '.tequio/workspaces/fixture'))
        self.assertEqual(value['workflow']['stage'], 'analysis')
        self.assertEqual(value['workflow']['next']['skill'], 'tequio-explore')
        self.assertEqual(value['tasks'], [])

    def test_source_cli_matrix_and_literal_percent_identity(self):
        for name in ('Ordinary', 'My Project', 'Café', 'Project 50%',
                     'Client #2', 'Ready? Yes', 'Sprint %23'):
            with self.subTest(name=name):
                parent, root = self.project(name)
                created = self.cli(root, 'workspace', '--brief', str(root / 'brief.md'))
                self.assertEqual(created.returncode, 0, created.stderr)
                if name == 'Sprint %23':
                    decoy = parent / 'Sprint #'
                    decoy.mkdir()
                    (decoy / 'brief.md').write_text('Distinct decoded sibling')
                    self.prepared(decoy)
                self.assert_empty(self.read_cli(parent, root, 'status'), root)
                proof = self.read_cli(parent, root, 'proof')
                self.assertEqual(proof['tasks'], [])
                if name == 'Sprint %23':
                    self.assertEqual(self.read_cli(parent, decoy, 'status')['phases'], {'analysis': 'current', 'plan': 'current'})

    def test_normally_installed_launcher_reopens_preexisting_workspace(self):
        target = tempfile.TemporaryDirectory()
        self.addCleanup(target.cleanup)
        # Workspaces exist before the copied runtime is installed and executed.
        cases = []
        for name in ('Ordinary', 'Client #2', 'Ready? Yes', 'Sprint %23'):
            parent, root = self.project(name)
            p = self.cli(root, 'workspace', '--brief', str(root / 'brief.md'))
            self.assertEqual(p.returncode, 0, p.stderr)
            cases.append((parent, root))
        install(fixtures.ROOT, Path(target.name))
        launcher = Path(target.name) / 'bin/tequio'
        self.assertIn('.tequio/runtime', launcher.read_text())
        for parent, root in cases:
            with self.subTest(root=root.name):
                self.assert_empty(self.read_cli(parent, root, 'status', launcher=launcher), root)
                self.assertEqual(self.read_cli(parent, root, 'proof', launcher=launcher)['tasks'], [])
        for name in ('Ordinary', 'Client #2', 'Ready? Yes', 'Sprint %23'):
            with self.subTest(created_by_installed=name):
                parent, root = self.project(name)
                p = self.cli(root, 'workspace', '--brief', str(root / 'brief.md'), launcher=launcher)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assert_empty(self.read_cli(parent, root, 'status', launcher=launcher), root)

    def test_missing_and_corrupt_selected_database_fail_without_writes(self):
        parent, root = self.project('Ready? Yes')
        self.assertEqual(self.read_cli(parent, root, 'status')['workflow']['stage'], 'intake')
        self.assertFalse((root / '.tequio').exists())
        w = Workspace.create(root, 'fixture', root / 'brief.md')
        missing = self.read_cli(parent, root, 'status', workspace='absent')
        self.assertEqual(missing['workflow']['stage'], 'select-workspace')
        (w.path / 'state.sqlite3').write_bytes(b'not an SQLite database\x00')
        p = self.read_cli(parent, root, 'status', code=2)
        self.assertIn('file is not a database', p.stderr)

    def test_peer_conflict_disjoint_claim_and_owner_preservation(self):
        for name in ('Ordinary', 'Client #2', 'Ready? Yes', 'Sprint %23'):
            with self.subTest(name=name):
                parent, self.root = self.project(name)
                self.w = self.prepared(self.root)
                peer = self.prepared(self.root, 'peer')
                path = peer.path / 'tasks/import.json'
                path.write_text(json.dumps([self.task('PEER', ['shared'])]))
                reviewed_import(peer, path)
                self.add(self.task('OVERLAP', ['shared/item.txt']), self.task('DISJOINT', ['separate.txt']))
                active = peer.claim('peer-owner', 'PEER')
                state = self.passive(parent, self.w.status)
                rows = {x['id']: x for x in state['tasks']}
                self.assertFalse(rows['OVERLAP']['dispatchable'])
                self.assertTrue(rows['DISJOINT']['dispatchable'])
                peer_bytes = (peer.path / 'state.sqlite3').read_bytes()
                with self.assertRaisesRegex(Error, 'No ready nonconflicting task'):
                    self.w.claim('requester', 'OVERLAP')
                self.assertEqual(peer_bytes, (peer.path / 'state.sqlite3').read_bytes())
                with contextlib.closing(sqlite3.connect(peer.path / 'state.sqlite3')) as con:
                    row = con.execute('SELECT owner,status,token FROM tasks WHERE id="PEER"').fetchone()
                self.assertEqual(row, ('peer-owner', 'running', active['token']))
                self.assertEqual(self.w.claim('requester', 'DISJOINT')['id'], 'DISJOINT')

    def test_corrupt_peer_refuses_claim_but_peer_without_database_is_ignored(self):
        parent, self.root = self.project('Client #2')
        self.w = self.prepared(self.root)
        self.add(self.task())
        empty = self.w.path.parent / 'empty'
        empty.mkdir()
        self.assertTrue(self.passive(parent, self.w.status)['tasks'][0]['dispatchable'])
        peer = self.prepared(self.root, 'peer')
        (peer.path / 'state.sqlite3').write_bytes(b'corrupt peer')
        with self.assertRaises(sqlite3.DatabaseError):
            self.w.claim('requester', 'A')
        with contextlib.closing(sqlite3.connect(self.w.path / 'state.sqlite3')) as con:
            self.assertEqual(con.execute('SELECT status,owner,token FROM tasks WHERE id="A"').fetchone(), ('ready', None, None))

    def test_actual_scoped_dependency_and_active_output_drift(self):
        parent, self.root = self.project('Sprint %23')
        self.w = self.prepared(self.root)
        producer, consumer = self.task('PRODUCER'), self.task('CONSUMER', depends=['PRODUCER'])
        for task in (producer, consumer):
            task['freshness'] = {'mode': 'scoped-v1', 'independent': True,
                                 'shared_contracts': [], 'config': [], 'mandatory_context': []}
        self.add(producer, consumer)
        (self.root / 'producer.txt').write_text('Accepted producer output')
        self.finish(self.w.claim('producer-owner', 'PRODUCER'))
        current = self.passive(parent, self.w.status)
        self.assertTrue(next(t for t in current['tasks'] if t['id'] == 'CONSUMER')['dispatchable'])
        claim = self.w.claim('consumer-owner', 'CONSUMER')
        (self.root / 'producer.txt').write_text('Changed after consumer claim')
        with self.assertRaisesRegex(Error, '^Dependency evidence stale or incomplete$'):
            self.w.verify('CONSUMER', claim['token'])
        with contextlib.closing(sqlite3.connect(self.w.path / 'state.sqlite3')) as con:
            con.row_factory = sqlite3.Row
            task = json.loads(con.execute('SELECT body FROM tasks WHERE id="CONSUMER"').fetchone()[0])
            issue = self.passive(parent, lambda: self.w.dependency_issue(con, task))
        self.assertEqual(issue, 'dependency PRODUCER owned outputs changed')
        absent = dict(consumer, id='ABSENT-CONSUMER', depends_on=['MISSING'])
        with self.assertRaisesRegex(Error, '^Missing freshness dependency$'):
            self.passive(parent, lambda: snapshot(self.w, absent))

    def test_compact_resume_privacy_and_missing_checkpoint_unknown(self):
        parent, root = self.project('Ready? Yes')
        w = Workspace.create(root, 'fixture', root / 'brief.md')
        missing = self.read_cli(parent, root, 'resume', '--summary')
        self.assertEqual(missing['schema_version'], 1)
        self.assertEqual(missing['workspace'], 'fixture')
        self.assertEqual(missing['workflow']['stage'], 'analysis')
        self.assertEqual(missing['checkpoint']['state'], 'missing')
        self.assertTrue(missing['changes']['context_unknown'])
        self.assertEqual(missing['counts'], {})
        w.checkpoint('PRIVATE_SUMMARY_SENTINEL', 'PRIVATE_NEXT_SENTINEL')
        compact = self.read_cli(parent, root, 'resume', '--summary')
        self.assertEqual(set(compact), {'schema_version', 'workspace', 'workflow', 'counts', 'changes',
                                       'context', 'checkpoint', 'focus', 'active', 'execution_checkpoints', 'usage'})
        self.assertEqual(compact['workflow']['next']['skill'], 'tequio-explore')
        self.assertEqual(compact['counts'], {})
        self.assertEqual(compact['checkpoint']['state'], 'available')
        encoded = json.dumps(compact)
        self.assertNotIn('PRIVATE_', encoded)
        self.assertNotIn('tasks', compact)
        self.assertNotIn('task_ids', compact['context'])
        # Imported task prose is private too; fixture review actors are test data.
        (w.path / 'analysis/requirements.md').write_text('Private fixture requirements')
        w.record('analysis')
        (w.path / 'plans/delivery.md').write_text('Private fixture plan')
        w.record('plan')
        self.root, self.w = root, w
        task = self.task()
        task['scope'] = 'PRIVATE_TASK_BODY_SENTINEL'
        self.add(task)
        w.checkpoint('PRIVATE_SUMMARY_SENTINEL', 'PRIVATE_NEXT_SENTINEL')
        with_task = self.read_cli(parent, root, 'resume', '--summary')
        self.assertEqual(with_task['counts'], {'ready': 1})
        self.assertNotIn('PRIVATE_', json.dumps(with_task))
        self.assertNotIn('tasks', with_task)
