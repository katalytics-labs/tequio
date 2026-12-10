"""Active CLI projection keeps full-observation semantics and private state intact."""
import contextlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_lifecycle as fixtures
from tequio.reporting import active_status


class ActiveStatus(unittest.TestCase):
    setUp = fixtures.Lifecycle.setUp
    tearDown = fixtures.Lifecycle.tearDown
    task = fixtures.Lifecycle.task
    add = fixtures.Lifecycle.add

    def cli(self, *flags, project=None):
        return subprocess.run([sys.executable, str(fixtures.ROOT/'bin/tequio'),
                               '--project', str(project or self.root), '--workspace', 'fixture',
                               'status', *flags], capture_output=True, text=True)

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes()
                for p in self.root.rglob('*') if p.is_file()}

    def test_history_counts_order_and_readonly(self):
        self.add(self.task())
        states = ['superseded'] * 400 + ['done'] * 365 + ['draft', 'ready', 'running', 'review', 'blocked', 'future-state']
        with contextlib.closing(sqlite3.connect(self.w.path/'state.sqlite3')) as con:
            body = json.loads(con.execute('SELECT body FROM tasks').fetchone()[0])
            con.execute('DELETE FROM tasks')
            for i, state in enumerate(states):
                task = {**body, 'id': 'H'+str(i), 'title': 'Synthetic historical row '+str(i)}
                con.execute('INSERT INTO tasks(id,body,status,owner,lease) VALUES (?,?,?,?,?)',
                            (task['id'], json.dumps(task), state,
                             'fixture-owner' if state in ('running','review') else None,
                             1 if state in ('running','review') else None))
            con.commit()
        before = self.snapshot()
        full = self.cli(); explicit = self.cli('--all'); selected = self.cli('--active')
        for result in (full, explicit, selected): self.assertEqual(result.returncode, 0, result.stderr)
        full_data = json.loads(full.stdout); all_data = json.loads(explicit.stdout); active = json.loads(selected.stdout)
        self.assertEqual(full_data, all_data)
        self.assertNotIn('selection', full_data)
        self.assertNotIn('task_counts', full_data)
        self.assertEqual(active['selection'], {'mode':'active','total_tasks':771,'returned_tasks':6,'omitted_tasks':765})
        self.assertEqual([t['id'] for t in active['tasks']], ['H'+str(i) for i in range(765,771)])
        self.assertEqual(active['task_counts'], {'draft':1,'ready':1,'running':1,'review':1,'blocked':1,'done':365,'superseded':400,'future-state':1})
        for key in full_data:
            if key != 'tasks': self.assertEqual(active[key], full_data[key], key)
        self.assertEqual(active['workflow']['next']['task'], 'H767')
        full_bytes, active_bytes = len(full.stdout.encode()), len(selected.stdout.encode())
        self.assertLess(active_bytes, full_bytes)
        print('Synthetic 771-row status bytes: full=' + str(full_bytes) + ', active=' + str(active_bytes))
        self.assertEqual(before, self.snapshot())

    def test_empty_and_missing_do_not_initialize(self):
        for root in (self.root,):
            before = self.snapshot(); r=self.cli('--active', project=root)
            self.assertEqual(r.returncode,0,r.stderr)
            d=json.loads(r.stdout);self.assertEqual(d['tasks'],[])
            self.assertEqual(d['selection']['total_tasks'],0)
            self.assertTrue(all(v==0 for v in d['task_counts'].values()))
            self.assertEqual(before,self.snapshot())
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);r=self.cli('--active',project=root)
            self.assertEqual(r.returncode,0,r.stderr);d=json.loads(r.stdout)
            self.assertIsNone(d['workspace']);self.assertEqual(d['selection']['omitted_tasks'],0)
            self.assertEqual(list(root.iterdir()),[])

    def test_selection_conflict_and_other_commands_reject_flags(self):
        self.assertEqual(self.cli('--active','--all').returncode,2)
        for command in ('doctor','hook','resume'):
            r=subprocess.run([sys.executable,str(fixtures.ROOT/'bin/tequio'),'--project',str(self.root),command,'--active'],capture_output=True,text=True)
            self.assertEqual(r.returncode,2)

    def test_projection_preserves_peer_capacity_review_and_integration(self):
        report={'tasks':[{'id':'old','status':'done'}, {'id':'r','status':'review','checks':{'state':'stale'},'waiting_on':['project concurrency capacity occupied']}],
                'workflow':{'next':{'task':'r'},'counts':{'done':1,'review':1}},
                'integration':{'tasks':[{'task':'old','state':'historical'}]},
                'git_isolation':{'lanes':[{'name':'peer'}]},'phases':{'analysis':'stale'}}
        original=json.loads(json.dumps(report));view=active_status(report)
        self.assertEqual(report,original)
        self.assertEqual(view['tasks'],[report['tasks'][1]])
        for key in report:
            if key!='tasks':self.assertEqual(view[key],report[key])

    def test_real_peer_claim_remains_in_capacity_observation(self):
        self.add(self.task())
        peer=fixtures.Workspace.create(self.root,'peer',self.root/'brief.md')
        (peer.path/'analysis/r.md').write_text('Actual peer analysis')
        peer.record('analysis');(peer.path/'plans/p.md').write_text('Actual peer plan');peer.record('plan')
        tasks=[self.task('P'+str(i)) for i in range(3)]
        for task in tasks:task['sources']=['briefs/brief.md','analysis/r.md','plans/p.md']
        from task_review_fixtures import reviewed_import
        path=peer.path/'tasks/p.json';path.write_text(json.dumps(tasks));reviewed_import(peer,path)
        for task in tasks:peer.claim('peer-owner',task['id'])
        full=json.loads(self.cli().stdout);selected=json.loads(self.cli('--active').stdout)
        self.assertEqual(selected['tasks'],full['tasks'])
        self.assertEqual(selected['workflow'],full['workflow'])
        self.assertEqual(selected['task_counts']['ready'],1)
        self.assertEqual(selected['task_counts']['running'],0)
        self.assertFalse(selected['tasks'][0]['dispatchable'])
        self.assertIn('project concurrency capacity occupied', selected['tasks'][0]['waiting_on'])
