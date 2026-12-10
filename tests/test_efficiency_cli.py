"""Synthetic operator CLI tests; fixture records are not actual review evidence."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_efficiency_backend as fixtures
from tequio.cli import main
from tequio.core import Error, write
from tequio.observations import compact_checkpoint, revision_preflight, task_preflight

ROOT=Path(__file__).resolve().parents[1]


class Inspection(unittest.TestCase):
    setUp=fixtures.Backend.setUp
    tearDown=fixtures.Backend.tearDown
    task=fixtures.Backend.task
    put=fixtures.Backend.put
    bytes=fixtures.Backend.bytes
    specialist=fixtures.Backend.specialist
    def cli(self,*args,project=None):
        return subprocess.run([sys.executable,'-B',str(ROOT/'bin/tequio'),'--project',str(project or self.root),
                               '--workspace','fixture',*args],capture_output=True,text=True,
                              env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})

    def data(self,*args):
        r=self.cli(*args);self.assertEqual(r.returncode,0,r.stderr);return json.loads(r.stdout)

    def full_task(self,tid='Task-A',draft=False):
        t=self.task(tid)
        t.update(outcome='Synthetic observable outcome',scope='Synthetic bounded task scope',
                 exclusions='No real product or external effects.',acceptance=['Actual fixture behavior remains observable.'],
                 handoff='Return exact synthetic observations and genuine limitations.')
        if draft:
            t['stage']='draft';t['specialists']=['specialist-x'];t['draft']={'version':1,'category':'unresolved-product-decision',
                'reason':'Synthetic fixture owner must select the requested behavior.',
                'next_action':'Ask the synthetic fixture owner to select the actual behavior.',
                'source':t['sources'][0]}
        return t

    def revision(self):
        self.put(self.full_task('Task-A'))
        for i in range(30):self.put(self.full_task('History-'+str(i)),'done')
        p={'version':1,'reason':'Replace a synthetic unfinished producer with fresh reviewed work.',
           'supersede':['Task-A'],'replacements':{'Task-A':['Task-X']},
           'tasks':[self.full_task('Task-X')],'rebindings':[]}
        path=self.w.path/'tasks/revision.json';path.write_text(json.dumps(p));return 'tasks/revision.json'

    def test_status_compact_and_show_privacy_readonly(self):
        body=self.put(self.full_task())
        self.put(self.full_task('History'),'done')
        with self.w.transaction() as con:
            body['unknown_secret_field']='HIDDEN-TOKEN'
            body['documentation']['unknown_secret_field']='HIDDEN-REPORT'
            con.execute('UPDATE tasks SET body=?,token=?,reason=? WHERE id=?',
                        (json.dumps(body),'HIDDEN-CLAIM','HIDDEN-REASON','Task-A'))
        before=self.bytes();full=self.data('status');active=self.data('status','--active')
        self.assertEqual(active['selection'],{'mode':'active','total_tasks':2,'returned_tasks':1,'omitted_tasks':1})
        self.assertEqual(active['workflow'],full['workflow']);self.assertEqual(len(active['tasks']),1)
        shown=self.data('show','Task-A')
        self.assertEqual(shown['effective_dependencies'],[])
        self.assertEqual(shown['definition']['checks'],body['checks'])
        self.assertEqual(shown['checks']['state'],'missing')
        for secret in ('HIDDEN-TOKEN','HIDDEN-REPORT','HIDDEN-CLAIM','HIDDEN-REASON'):
            self.assertNotIn(secret,json.dumps(shown))
        self.assertEqual(before,self.bytes())
        for task in ('unknown','../bad'):
            self.assertEqual(self.cli('show',task).returncode,2)
        empty=self.base/'empty';empty.mkdir();missing=self.cli('show','Task-A',project=empty)
        self.assertEqual(missing.returncode,0);self.assertIsNone(json.loads(missing.stdout)['workspace']);self.assertEqual(list(empty.iterdir()),[])
        print('CLI observation: active backend totals, one-task allowlists, missing state and read-only bytes asserted')

    def test_show_malformed_and_effective_dependencies(self):
        self.put(self.full_task())
        b=self.full_task('Task-B');b['depends_on']=['Task-A'];self.put(b)
        shown=self.data('show','Task-B');self.assertEqual(shown['effective_dependencies'],['Task-A'])
        self.assertEqual(shown['dependencies'][0]['state'],'stale')
        with self.w.transaction() as con:
            malformed={**b,'checks':[{'token':'HIDDEN-CHECK'}]}
            con.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(malformed),'Task-B'))
        r=self.cli('show','Task-B');self.assertEqual(r.returncode,2);self.assertNotIn('HIDDEN-CHECK',r.stdout+r.stderr)
        print('show integrity: actual dependency state and malformed nested definition refusal asserted')

    def test_show_routes_registered_lane_and_refuses_unsafe_database(self):
        self.put(self.full_task())
        lane=self.base/'lane';(lane/'.tequio').mkdir(parents=True)
        (lane/'.tequio/git-isolation-origin.json').write_text(json.dumps({'controller':str(self.root)}))
        state={'version':1,'enabled':False,'controller':str(self.root),'lanes':[
            {'lane':'synthetic-lane','path':str(lane),'branch':'synthetic','worktree':str(lane),'base_commit':'a'*40}]}
        (self.root/'.tequio/git-isolation.json').write_text(json.dumps(state))
        before=self.bytes();shown=self.cli('show','Task-A',project=lane)
        self.assertEqual(shown.returncode,0,shown.stderr);self.assertEqual(json.loads(shown.stdout)['task'],'Task-A')
        self.assertEqual(before,self.bytes())
        db=self.w.path/'state.sqlite3';target=self.root/'saved-state.sqlite3';db.rename(target);db.symlink_to(target)
        r=self.cli('show','Task-A');self.assertEqual(r.returncode,2);self.assertEqual(r.stdout,'')
        print('show routing: registered lane follows original controller and symlink database refuses without output')

    def test_checkpoint_exact_publication_and_failure(self):
        for i in range(40):self.put(self.full_task('History-'+str(i)),'done')
        full=self.data('checkpoint','--summary','PRIVATE-SUMMARY café','--next','PRIVATE-NEXT')
        self.assertEqual(json.loads((self.w.path/'checkpoint.json').read_bytes()),full)
        compact=self.data('checkpoint','--summary','PRIVATE-SUMMARY café','--next','PRIVATE-NEXT','--compact')
        raw=(self.w.path/'checkpoint.json').read_bytes();saved=json.loads(raw)
        self.assertEqual(compact['checkpoint']['hash'],hashlib.sha256(raw).hexdigest())
        self.assertEqual(compact['at'],saved['at']);self.assertEqual(compact['total_tasks'],40)
        self.assertNotIn('PRIVATE-SUMMARY',json.dumps(compact));self.assertNotIn('PRIVATE-NEXT',json.dumps(compact))
        self.assertLess(len(json.dumps(compact)),len(raw))
        # Rendering must use the returned publication even if its mutable path moves.
        original=self.w.checkpoint('original','next')
        write(self.w.path/'checkpoint.json',{'replacement':'OTHER'})
        with patch.object(Path,'read_bytes',side_effect=AssertionError('No second read')):
            rendered=compact_checkpoint(original)
        expected=(json.dumps(original,indent=2,ensure_ascii=False)+'\n').encode()
        self.assertEqual(rendered['checkpoint']['hash'],hashlib.sha256(expected).hexdigest())
        # Emulate a different default text codec without changing host locale.
        non_ascii={**original,'summary':'café'}
        text_writer=io.TextIOWrapper
        def alternate_default(buffer,**kwargs):
            self.assertIsNone(kwargs['encoding'])
            return text_writer(buffer,encoding='latin-1',newline=kwargs['newline'])
        with patch('tequio.observations.io.TextIOWrapper',side_effect=alternate_default):
            alternate=compact_checkpoint(non_ascii)
        encoded=(json.dumps(non_ascii,indent=2,ensure_ascii=False)+'\n').encode('latin-1')
        self.assertEqual(alternate['checkpoint']['hash'],hashlib.sha256(encoded).hexdigest())
        with patch('tequio.core.write',side_effect=OSError('synthetic publication failure')):
            with contextlib.redirect_stderr(io.StringIO()),contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['--project',str(self.root),'--workspace','fixture','checkpoint','--summary','x','--next','y','--compact']),2)
        print('checkpoint identity: exact saved bytes/hash/time, bounded projection, replacement-race and write-failure behavior asserted')

    def test_revision_compact_identity_and_optin_diagnostics(self):
        proposal=self.revision();before=self.bytes()
        full=self.data('revise','preview','--proposal',proposal)
        compact=self.data('revise','preview','--proposal',proposal,'--compact','--diagnostics')
        self.assertEqual(full['revision'],compact['revision'])
        self.assertEqual(compact['unaffected'],{'total':30,'returned':0,'omitted':30})
        self.assertEqual(compact['diagnostics']['state'],'clear');self.assertNotIn('diagnostics',full)
        self.assertEqual(before,self.bytes())
        prepared=self.data('revise','prepare','--proposal',proposal,'--author','synthetic-author','--compact')
        self.assertEqual(prepared['revision'],full['revision'])
        self.assertEqual(prepared['reference']['key'],'revision-intent:'+full['revision'])
        plain=self.data('revise','prepare','--proposal',proposal,'--author','synthetic-author')
        self.assertEqual(plain['revision'],prepared['revision']);self.assertEqual(len(plain['unaffected']),30)
        path=self.w.path/proposal;path.write_text(path.read_text()+' ')
        with self.assertRaises(Error):revision_preflight(self.w,proposal,full)
        print('revision compact: unchanged identity, exact unaffected omissions, read-only preview, retained prepare and stale-diagnostic refusal asserted')

    def test_revision_positional_apply_preserves_required_reviews(self):
        from tequio.task_review import AREAS
        proposal=self.revision()
        prepared=self.data('revise','prepare','--proposal',proposal,'--author','synthetic-author')
        rid=prepared['revision']
        self.assertEqual(self.cli('revise','apply',rid).returncode,2)
        for kind,areas in AREAS.items():
            report={'operation':'revision','revision':rid,
                    'summary':'Synthetic gate-mechanics fixture only; these records do not claim genuine independent semantic assessment or actual reviewer identity.',
                    'coverage':{area:'Synthetic fixture coverage only for '+area+'; real engineering review remains required.' for area in areas},'findings':[]}
            relative='reviews/synthetic-'+kind+'.json';(self.w.path/relative).write_text(json.dumps(report))
            self.data('revise','review',rid,'--actor','synthetic-'+kind,'--kind',kind,'--report',relative)
        applied=self.data('revise','apply',rid);self.assertIn('Task-X',applied['imported'])
        repeated=self.data('revise','apply','--revision',rid);self.assertTrue(repeated['already_applied'])
        print('revision alias acceptance: both forms use genuine CLI gate mechanics and refuse before required fixture reviews')

    def test_prepare_diagnostics_and_existing_refusals(self):
        t=self.full_task(draft=True);path=self.w.path/'tasks/batch.json';path.write_text(json.dumps([t]))
        full=self.data('prepare-tasks',str(path),'--author','synthetic-author')
        selected=self.data('prepare-tasks',str(path),'--author','synthetic-author','--diagnostics')
        self.assertEqual(full['batch'],selected['batch']);self.assertNotIn('diagnostics',full)
        self.assertEqual(selected['diagnostics']['issues'][0]['category'],'specialist-unavailable')
        self.assertFalse((self.root/'.tequio/project-specialists').exists())
        self.specialist()
        ready=self.full_task('Task-X');ready['specialists']=['specialist-x'];ready['writes']=['src']
        pinned=self.w.path/'tasks/pinned.json';pinned.write_text(json.dumps([ready]))
        overlapped=self.data('prepare-tasks',str(pinned),'--author','synthetic-author','--diagnostics')
        self.assertTrue(any(item['category']=='context-write-overlap' and item['context']=='src/app.py' and item['write']=='src' for item in overlapped['diagnostics']['issues']))
        t['title']='Changed declared title';path.write_text(json.dumps([t]))
        with self.assertRaises(Error):task_preflight(self.w,path,full)
        t['stage']='ready';t.pop('draft');t['specialists']=['missing-specialist'];path.write_text(json.dumps([t]))
        r=self.cli('prepare-tasks',str(path),'--author','synthetic-author','--diagnostics');self.assertEqual(r.returncode,2)
        print('preflight binding: opt-in exact batch identity, unavailable specialist, no registry creation and ready refusal asserted')

    def test_aliases_ambiguity_and_existing_flags(self):
        self.put(self.full_task())
        claimed=self.data('claim','Task-A','--owner','synthetic-owner')
        self.assertEqual(claimed['id'],'Task-A')
        self.data('release','Task-A','--token',claimed['token'],'--reason','Synthetic alias comparison')
        flagged=self.data('claim','--task','Task-A','--owner','synthetic-owner')
        self.assertEqual(flagged['id'],'Task-A')
        for args in [('claim','Task-A','--task','Task-A','--owner','synthetic-owner'),
                     ('revise','apply','a'*64,'--revision','a'*64),('revise','apply')]:
            self.assertEqual(self.cli(*args).returncode,2)
        positional=self.cli('revise','apply','a'*64);flag=self.cli('revise','apply','--revision','a'*64)
        self.assertEqual(positional.returncode,2);self.assertEqual(positional.stderr,flag.stderr)
        self.assertEqual(self.cli('verify','Task-A','--token','not-owner','--summary').returncode,2)
        self.data('release','Task-A','--token',flagged['token'],'--reason','Synthetic auto selection')
        automatic=self.data('claim','--owner','synthetic-owner');self.assertEqual(automatic['id'],'Task-A')
        print('CLI aliases: positional/flag/automatic claim, revision dispatch, duplicate identity and wrong-token refusal asserted')


if __name__=='__main__':unittest.main()
