"""Synthetic direct-API observation checks; no live reviewer claims."""
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from tequio.core import Workspace, Error, digest
from tequio.reporting import active_status
from tequio.specialists import Factory
from tequio.task_review import TaskReview


class Backend(unittest.TestCase):
    def setUp(self):
        local=Path(__file__).resolve().parents[1]/'.tequio/tmp/backend-fixtures'
        local.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=local)
        self.base=Path(self.temp.name)
        self.root=self.base/'workspace';self.root.mkdir()
        brief=self.root/'brief.md';brief.write_text('Synthetic bounded workspace requirements.')
        self.w=Workspace.create(self.root,'fixture',brief)
        (self.w.path/'analysis/guide.md').write_text('Synthetic analysis of actual fixture behavior.')
        (self.w.path/'plans/guide.md').write_text('Synthetic delivery plan and acceptance boundaries.')
        self.w.record('analysis');self.w.record('plan')

    def tearDown(self):
        self.temp.cleanup()

    def task(self,tid='Task-A',deps=()):
        return {'id':tid,'title':'Synthetic observation task','stage':'ready','risk':'normal',
                'sources':['analysis/guide.md'],'specialists':[],'depends_on':list(deps),
                'reads':[],'writes':['src/'+tid+'.py'],'checks':[[sys.executable,'-c','assert True']],
                'documentation':{'mode':'not-needed','paths':[],'reason':'Fixture only; no changed user-facing documentation.'},
                'security_assessment':{'surfaces':[],'reason':'Synthetic bounded fixture without security surface changes.'},
                'freshness':{'mode':'scoped-v1','independent':True,'shared_contracts':[],
                             'config':[],'mandatory_context':[]}}

    def put(self,t,state='ready',**fields):
        body={**t,'inputs':self.w.task_inputs(t),'specialist_bindings':{}}
        with self.w.transaction() as con:
            con.execute('INSERT INTO tasks(id,body,status,owner,lease) VALUES (?,?,?,?,?)',
                        (t['id'],json.dumps(body),state,fields.get('owner'),fields.get('lease')))
        return body

    def bytes(self):
        return {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_active_parity_capacity_unknown_and_readonly(self):
        self.put(self.task('Old'),'done');self.put(self.task('Other'),'superseded')
        self.put(self.task('Task-A'))
        self.put(self.task('Future'),'future-state')
        self.put(self.task('Running'),'running',owner='synthetic-owner',lease=1)
        before=self.bytes()
        full=self.w.status(); selected=self.w.status(active=True)
        self.assertEqual(selected,active_status(full))
        self.assertEqual(selected['workflow']['next']['task'],'Running')
        self.assertEqual(selected['task_counts']['future-state'],1)
        with patch.object(self.w,'peer_claims',return_value=[{'status':'running'}]*3):
            selected=self.w.status(active=True)
            a=next(t for t in selected['tasks'] if t['id']=='Task-A')
            self.assertFalse(a['dispatchable'])
            self.assertIn('project concurrency capacity occupied',a['waiting_on'])
        self.assertEqual(before,self.bytes())
        with patch('tequio.integration.Journal.status',return_value={'state':'invalid','tasks':[]}):
            self.assertEqual(self.w.status(active=True),active_status(self.w.status()))
        attempt=self.w.path/'verification/Running.json';attempt.parent.mkdir(exist_ok=True);attempt.write_text('damaged')
        self.assertEqual(self.w.status(active=True),active_status(self.w.status()))
        print('active parity: orientation, unknown state, peer capacity and read-only bytes asserted')

    def test_benchmark_histories(self):
        for count in (100,1000):
            with self.w.transaction() as con:con.execute('DELETE FROM tasks')
            t=self.task('Old')
            with self.w.transaction() as con:
                for i in range(count):
                    x={**t,'id':'History-'+str(i)}
                    con.execute('INSERT INTO tasks(id,body,status) VALUES (?,?,?)',
                                (x['id'],json.dumps(x),'done' if i%2 else 'superseded'))
            self.put(self.task('Task-A'))
            samples=[]
            for _ in range(3):
                with patch.object(self.w,'verification_status',wraps=self.w.verification_status) as observe:
                    at=time.perf_counter();full=self.w.status();elapsed=time.perf_counter()-at
                    full_calls=observe.call_count
                with patch.object(self.w,'verification_status',wraps=self.w.verification_status) as observe:
                    at=time.perf_counter();active=self.w.status(active=True);active_elapsed=time.perf_counter()-at
                    active_calls=observe.call_count
                self.assertEqual(active,active_status(full));self.assertEqual(full_calls,count+1)
                self.assertEqual(active_calls,1)
                samples.append({'full_bytes':len(json.dumps(full).encode()),'active_bytes':len(json.dumps(active).encode()),
                                'full_seconds':round(elapsed,6),'active_seconds':round(active_elapsed,6),
                                'full_observers':full_calls,'active_observers':active_calls})
            print('bounded benchmark '+str(count)+': '+json.dumps(samples))
        print('terminal optimization: three samples at both sizes preserve parity and reduce observer calls')

    def test_completed_shared_prerequisite_still_fails_closed(self):
        a=self.task('Task-A');p=self.root/'src/Task-A.py';p.parent.mkdir();p.write_text('accepted')
        body=self.put(a,'done');body['result_hash']=self.w.resource_hash(a['writes'])
        body['result_snapshot']=self.w.task_snapshot(body)
        with self.w.transaction() as con:con.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(body),a['id']))
        for tid in ('Task-B','Task-C'):self.put(self.task(tid,['Task-A']))
        self.assertEqual(self.w.status(active=True),active_status(self.w.status()))
        samples=[]
        for _ in range(3):
            at=time.perf_counter(); full=self.w.status();full_time=time.perf_counter()-at
            at=time.perf_counter(); active=self.w.status(active=True);active_time=time.perf_counter()-at
            self.assertEqual(active,active_status(full))
            samples.append({'full_bytes':len(json.dumps(full).encode()),'active_bytes':len(json.dumps(active).encode()),'full_seconds':round(full_time,6),'active_seconds':round(active_time,6)})
        print('shared-DAG benchmark: '+json.dumps(samples))
        p.write_text('changed')
        for observed in (self.w.status(),self.w.status(active=True)):
            for t in observed['tasks']:
                if t['id'] in ('Task-B','Task-C'):
                    self.assertFalse(t['dispatchable']);self.assertTrue(any('owned outputs changed' in x for x in t['waiting_on']))
        d=self.w.task_diagnostics(self.task('Task-B',['Task-A']))
        self.assertIn('dependency-output-changed',[x['category'] for x in d['issues']])
        print('shared prerequisite: both consumers reject changed completed output in full and active paths')

    def specialist(self):
        (self.root/'src').mkdir(exist_ok=True);(self.root/'src/app.py').write_text('original')
        package=self.root/'package';package.mkdir()
        (package/'SKILL.md').write_text('---\nname: specialist-x\ndescription: Synthetic bounded fixture\n---\n'+('Synthetic guidance without real expertise claims. '*4))
        (package/'source.md').write_text('Synthetic source notes; these test schema behavior and do not assert real documentation retrieval or expertise.')
        spec={'schema_version':1,'id':'specialist-x','mode':'implementation','technologies':[{'name':'synthetic','version':'1','selection':'selected'}],
              'capabilities':['Synthetic behavior'],'exclusions':['Other behavior'],'triggers':['Synthetic request'],
              'acceptance':['Real bounded fixture assertion'],'context':['analysis/guide.md'],'project_context':['./src/app.py'],
              'sources':[{'url':'https://example.org/reference','kind':'primary','accessed':'2026-01-01','locator':'Synthetic fixture only','artifact':'source.md'}],
              'checks':[[sys.executable,'-c',"from pathlib import Path; assert Path('app.py').read_text() == 'fixture'"]]}
        (package/'specialist.json').write_text(json.dumps(spec))
        f=Factory(self.w);f.register(package,'synthetic-author');f.validate('specialist-x')
        fixture=self.base/'exercise';fixture.mkdir();(fixture/'app.py').write_text('fixture')
        self.assertTrue(f.exercise('specialist-x',fixture)['passed'])
        entry=json.loads(f.index.read_text())['specialists']['specialist-x'];ref=entry['exercise']
        receipt=json.loads((f.root/ref['path']).read_text())
        report={'schema_version':1,'reviewer':'synthetic-reviewer','revision':entry['revision'],'exercise_sha256':ref['sha256'],
                'fixture_snapshot':receipt['snapshot'],'coverage':['Synthetic gate fixture only, no actual independent review claimed.'],
                'source_checks':['Synthetic source declarations only.'],'limitations':['No technology competence established.'],'findings':[]}
        (self.w.path/'reviews/synthetic.json').write_text(json.dumps(report));f.qualify('specialist-x','synthetic-reviewer','reviews/synthetic.json')
        return f

    def test_overlap_pins_drift_and_tampering(self):
        f=self.specialist();t=self.task();t['specialists']=['specialist-x']
        t['writes']=['src'];before=self.bytes();d=TaskReview(self.w).diagnostics([t])
        overlaps=[x for x in d['issues'] if x['category']=='context-write-overlap']
        self.assertEqual(overlaps,[{'task':'Task-A','specialist':'specialist-x','category':'context-write-overlap','context':'src/app.py','write':'src'}])
        self.assertEqual(before,self.bytes());self.assertEqual(f.diagnostics('specialist-x')['state'],'current')
        self.assertIn('specialist-binding-changed',[x['category'] for x in self.w.task_diagnostics(t)['issues']])
        t['writes']=['src/other.py'];self.assertEqual(TaskReview(self.w).diagnostics([t])['state'],'clear')
        t['writes']=['./src/app.py'];self.assertTrue(any(x['category']=='context-write-overlap' for x in TaskReview(self.w).diagnostics([t])['issues']))
        (self.root/'src/app.py').write_text('changed')
        self.assertEqual(f.diagnostics('specialist-x')['state'],'context-changed')
        with self.assertRaises(Error):f.resolve('specialist-x')
        self.assertIn('specialist-context-changed',[x['category'] for x in self.w.task_diagnostics(t)['issues']])
        (self.root/'src/app.py').write_text('original')
        entry=json.loads(f.index.read_text())['specialists']['specialist-x'];skill=f.package(entry)/'SKILL.md'
        original=skill.read_text();skill.write_text(original+'Additional synthetic guidance.')
        self.assertEqual(f.diagnostics('specialist-x')['state'],'package-changed');skill.write_text(original)
        (self.w.path/'reviews/synthetic.json').write_text('tampered private report')
        self.assertEqual(f.diagnostics('specialist-x')['state'],'unavailable')
        (self.root/'src/app.py').unlink();self.assertEqual(f.diagnostics('specialist-x')['state'],'unavailable')
        entry=json.loads(f.index.read_text())['specialists']['specialist-x'];(f.package(entry)/'SKILL.md').write_text('tampered')
        self.assertEqual(f.diagnostics('specialist-x')['state'],'unavailable')
        print('overlap diagnostics: normalized ancestry/disjoint, context drift, missing pin and package tampering asserted')

    def test_causal_input_context_and_invalid_diagnostics(self):
        resource=self.root/'config.txt';resource.write_text('original')
        t=self.task();t['reads']=['config.txt']
        body=self.put(t,'done');body['result_hash']=self.w.resource_hash(t['writes'])
        body['result_snapshot']=self.w.task_snapshot(body)
        with self.w.transaction() as con:con.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(body),t['id']))
        consumer=self.put(self.task('Task-B',['Task-A']))
        resource.write_text('changed')
        self.assertIn('task-context-changed',[x['category'] for x in self.w.task_diagnostics(body)['issues']])
        d=self.w.task_diagnostics(consumer)
        self.assertIn('dependency-context-changed',[x['category'] for x in d['issues']])
        (self.w.path/'analysis/guide.md').write_text('Changed governing input.')
        self.assertIn('task-inputs-changed',[x['category'] for x in self.w.task_diagnostics(body)['issues']])
        self.assertIn('dependency-inputs-changed',[x['category'] for x in self.w.task_diagnostics(consumer)['issues']])
        for invalid in (None, [None], [{'id':'Task-A','writes':'src'}]):
            with self.assertRaises(Error):TaskReview(self.w).diagnostics(invalid)
        print('causal diagnostics: governing input, own/recursive context drift and malformed request refusal asserted')

    def test_terminal_shape_and_verification_path_refusals(self):
        body=self.put(self.task('Old'),'done')
        target=self.root/'safe-target';target.write_text('{}')
        directory=self.w.path/'verification';directory.mkdir()
        before=self.bytes()
        for suffix in ('.json','.lock'):
            unsafe=directory/('Old'+suffix);unsafe.symlink_to(target)
            for active in (False,True):
                with self.assertRaises(Error):self.w.status(active=active)
            unsafe.unlink()
        lock=directory/'Old.lock';lock.mkdir()
        for active in (False,True):
            with self.assertRaises(IsADirectoryError):self.w.status(active=active)
        lock.rmdir()
        self.assertEqual(before,self.bytes())
        (self.w.path/'analysis/guide.md').write_text('Changed phase input.')
        for invalid in (None,[],42):
            malformed={**body,'freshness':invalid}
            with self.w.transaction() as con:con.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(malformed),'Old'))
            for active in (False,True):
                with self.assertRaises(AttributeError):self.w.status(active=active)
        print('terminal refusal parity: malformed freshness and metadata/lock symlink/directory cases asserted')

    def test_terminal_malformed_row_differential_matrix(self):
        original=self.put(self.task('Old'),'done')
        variants=[None,[],42,{},
                  {k:v for k,v in original.items() if k!='id'},
                  {k:v for k,v in original.items() if k!='title'}]
        for key in ('freshness','documentation','documentation_receipt','writes','specialists','title','id'):
            variants.extend({**original,key:value} for value in (None,[],42,{}))
        def outcome(active):
            try:
                self.w.status(active=active)
                return 'returned'
            except Exception as exc:
                return type(exc).__name__
        for state in ('done','superseded'):
            self.w.record('analysis');self.w.record('plan')
            for stale in (False,True):
                if stale:(self.w.path/'analysis/guide.md').write_text('Changed phase input: '+state)
                for body in variants:
                    for lease in (None,0,1,'invalid'):
                        with self.w.transaction() as con:
                            con.execute('UPDATE tasks SET body=?,lease=?,status=? WHERE id=?',(json.dumps(body),lease,state,'Old'))
                        self.assertEqual(outcome(False),outcome(True),repr((state,stale,body,lease)))
        # Numeric metadata is not inherently trusted merely because it parses.
        with self.w.transaction() as con:con.execute('UPDATE tasks SET body=?,lease=NULL WHERE id=?',(json.dumps(original),'Old'))
        directory=self.w.path/'verification';directory.mkdir(exist_ok=True)
        (directory/'Old.json').write_text(json.dumps({'version':1,'state':'completed','process_group':10**50}))
        self.assertEqual(outcome(False),outcome(True))
        print('malformed-row differential: terminal body fields and leases match full refusal categories under current/stale phases')

    def test_missing_registry_and_corrupt_history(self):
        t=self.task();t['specialists']=['specialist-x'];before=self.bytes()
        self.assertEqual(TaskReview(self.w).diagnostics([t])['issues'][0]['category'],'specialist-unavailable')
        self.assertEqual(before,self.bytes());self.assertFalse(Factory(self.w).root.exists())
        self.put(self.task('Broken'),'done')
        with self.w.transaction() as con:con.execute("UPDATE tasks SET body='not json'")
        for active in (False,True):
            with self.assertRaises(ValueError):self.w.status(active=active)
        with self.w.transaction() as con:con.execute('UPDATE tasks SET body=?,id=?',(json.dumps(self.task()),'bad/id'))
        for active in (False,True):
            with self.assertRaises(Error):self.w.status(active=active)
        print('invalid evidence: missing registry stays unavailable and corrupt historical body refuses both paths')


if __name__=='__main__':unittest.main()
