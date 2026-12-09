"""Generic behavioral controls for prospective acceptance integrity."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from tequio import acceptance
from tequio.core import Error
from tequio.reporting import proof
import test_lifecycle as fixtures


class AcceptanceIntegrity(unittest.TestCase):
    setUp = fixtures.Lifecycle.setUp
    tearDown = fixtures.Lifecycle.tearDown
    task = fixtures.Lifecycle.task
    add = fixtures.Lifecycle.add
    docs = fixtures.Lifecycle.docs

    def prepare(self, *, forms=None, risk='normal'):
        task = self.task(risk=risk)
        task['acceptance_evidence'] = {'version': 1, 'permits': [forms or ['executed']]}
        self.add(task)
        c = self.w.claim('writer')
        self.assertTrue(self.w.verify('A', c['token'])['passed'])
        self.docs(c)
        return c

    def report(self, *, disposition='supported', evidence=None, findings=None, kind='correctness'):
        with self.w.transaction() as con:
            row = con.execute('SELECT * FROM tasks WHERE id=?', ('A',)).fetchone()
        task = json.loads(row['body'])
        data = {'version':1, 'task':'A', 'checks_hash':json.loads(row['checks'])['hash'],
                'docs_hash':task['documentation_receipt']['hash'],
                'summary':'Independent inspection of the declared criterion and the exact current candidate and observations.',
                'findings':findings or []}
        if kind == 'correctness':
            data['decisions'] = [{'clause':1, 'disposition':disposition, 'observation':'Observed the declared check output at the required boundary.',
                                  'evidence': evidence if evidence is not None else [{'form':'executed','check':1,'stream':'stdout','witness':'actual check','assertion':'The subprocess emitted its required outcome.'}]}]
        relative = 'reviews/acceptance-' + kind + '.json'
        (self.w.path/relative).write_text(json.dumps(data))
        return relative, data

    def record(self, c, **kwargs):
        p, _ = self.report(**kwargs)
        return self.w.review('A', c['token'], 'independent', 'correctness', p)

    def test_supported_clause_completes_with_current_binding(self):
        c = self.prepare(); self.record(c)
        self.assertEqual(self.w.complete('A', c['token'], 'Qualified current clause'), {'completed':'A'})
        p = proof(self.root,'fixture','A')['tasks'][0]
        self.assertEqual(p['acceptance']['state'], 'supported')
        self.assertNotIn('actual check', json.dumps(p))

    def test_open_clause_with_empty_findings_blocks_completion(self):
        c = self.prepare(); self.record(c, disposition='missing-proof', evidence=[])
        with self.assertRaisesRegex(Error,'Acceptance clauses'):
            self.w.complete('A', c['token'], 'Cannot close a gap')
        self.assertEqual(proof(self.root,'fixture','A')['tasks'][0]['acceptance']['state'], 'open')

    def test_supplied_empty_findings_cannot_hide_report_findings(self):
        c = self.prepare(); p,_ = self.report(findings=['Required outcome remains unverified'])
        with self.assertRaisesRegex(Error,'findings conflict'):
            self.w.review('A',c['token'],'independent','correctness',p,[])
        self.w.review('A',c['token'],'independent','correctness',p)
        with self.assertRaises(Error):self.w.complete('A',c['token'],'No approval')

    def test_green_exit_without_witness_does_not_support_execution(self):
        c=self.prepare()
        for evidence in ([],[{'form':'executed','check':1,'stream':'stdout','witness':'not present','assertion':'Must actually occur'}],
                         [{'form':'executed','check':2,'stream':'stdout','witness':'actual check','assertion':'Must actually occur'}]):
            with self.subTest(evidence=evidence),self.assertRaises(Error):self.record(c,evidence=evidence)

    def test_wrong_receipt_duplicate_and_missing_decisions_refuse(self):
        c=self.prepare()
        for field,value in [('checks_hash','0'*64),('decisions',[]),('decisions',[{'clause':True,'disposition':'missing-proof','observation':'Not observed','evidence':[]}])]:
            p,data=self.report();data[field]=value;(self.w.path/p).write_text(json.dumps(data))
            with self.subTest(field=field),self.assertRaises(Error):self.w.review('A',c['token'],'independent','correctness',p)
        p,_=self.report();(self.w.path/p).write_text('{"version":1,"version":1}')
        with self.assertRaisesRegex(Error,'duplicate'):self.w.review('A',c['token'],'independent','correctness',p)

    def test_declared_static_clause_and_stronger_form_boundary(self):
        c=self.prepare(forms=['inspected'])
        (self.root/'a.txt').write_text('A bounded inspectable source contract')
        # Source changed since verify: refresh normally before review.
        self.w.verify('A',c['token']);self.docs(c)
        evidence=[{'form':'inspected','path':'a.txt','sha256':hashlib.sha256((self.root/'a.txt').read_bytes()).hexdigest(),'locator':'whole bounded artifact'}]
        self.record(c,evidence=evidence)
        self.w.complete('A',c['token'],'Source clause qualified')

    def test_private_observation_drift_blocks_completed_prerequisite(self):
        task=self.task();task['acceptance_evidence']={'version':1,'permits':[['observed']]}
        self.add(task,self.task('B',writes=['b.txt'],depends=['A']))
        c=self.w.claim('writer','A');self.w.verify('A',c['token']);self.docs(c)
        p=self.w.path/'evidence/observations/result.bin';p.parent.mkdir();p.write_bytes(b'bounded direct observation')
        e=[{'form':'observed','path':'evidence/observations/result.bin','sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'locator':'Observed current candidate effect'}]
        self.record(c,evidence=e);self.w.complete('A',c['token'],'Observed current result')
        with self.w.transaction() as con:
            b=json.loads(con.execute('SELECT body FROM tasks WHERE id="B"').fetchone()[0])
            self.assertTrue(self.w.dependencies_current(con,b))
        p.write_bytes(b'changed private observation')
        with self.assertRaises(Error):self.w.claim('next','B')
        self.assertEqual(proof(self.root,'fixture','A')['tasks'][0]['acceptance']['state'],'stale')

    def test_unsafe_artifact_and_report_paths_refuse(self):
        c=self.prepare(forms=['observed'])
        real=self.w.path/'evidence/observations';real.mkdir()
        (real/'linked').symlink_to(self.root/'brief.md')
        for path in ('evidence/observations/linked','evidence/observations/../x','reviews/outside'):
            with self.subTest(path=path),self.assertRaises(Error):
                self.record(c,evidence=[{'form':'observed','path':path,'sha256':'0'*64,'locator':'must be safe'}])
        p,_=self.report();(self.w.path/'reviews/alias.json').symlink_to(self.w.path/p)
        with self.assertRaises(Error):self.w.review('A',c['token'],'independent','correctness','reviews/alias.json')

    def test_policy_malformed_never_falls_back(self):
        for p in (None,{}, {'version':True,'permits':[['executed']]},{'version':1,'permits':[]},{'version':1,'permits':[['unknown']]},{'version':1,'permits':[['executed','executed']]}):
            t=self.task();t['acceptance_evidence']=p
            with self.subTest(policy=p),self.assertRaises(Error):self.w.validate_task(t)

    def test_actual_distinct_security_actor_and_authoritative_findings(self):
        c=self.prepare(risk='security');self.record(c)
        p,_=self.report(kind='security')
        with self.assertRaises(Error):self.w.review('A',c['token'],'independent','security',p)
        self.w.review('A',c['token'],'adversary','security',p)
        self.w.complete('A',c['token'],'Both current reviews exist')

    def test_reverification_and_docs_republication_clear_reviews(self):
        c=self.prepare();self.record(c);self.w.verify('A',c['token']);self.docs(c)
        with self.assertRaises(Error):self.w.complete('A',c['token'],'Old approval cannot survive')

    def test_oversized_and_nonregular_report_refuse(self):
        c=self.prepare();p=self.w.path/'reviews/large.json';p.write_bytes(b' '* (acceptance.REPORT_LIMIT+1))
        with self.assertRaises(Error):self.w.review('A',c['token'],'independent','correctness','reviews/large.json')
        os.mkfifo(self.w.path/'reviews/pipe')
        with self.assertRaises(Error):self.w.review('A',c['token'],'independent','correctness','reviews/pipe')

    def test_reference_total_budget_is_enforced(self):
        from unittest.mock import patch
        c=self.prepare(forms=['observed'])
        p=self.w.path/'evidence/observations/value';p.parent.mkdir();p.write_bytes(b'oversized')
        with patch.object(acceptance,'FILE_LIMIT',4),self.assertRaisesRegex(Error,'size limit'):
            self.record(c,evidence=[{'form':'observed','path':'evidence/observations/value','sha256':'0'*64,'locator':'bounded observation'}])

    def test_report_hash_binds_the_validated_bytes(self):
        from unittest.mock import patch
        c=self.prepare();relative,original=self.report()
        old=acceptance.report_bytes
        def swap(w,path):
            result=old(w,path)
            data=copy.deepcopy(original);data['findings']=['Changed after read']
            (w.path/path).write_text(json.dumps(data))
            return result
        with patch.object(acceptance,'report_bytes',swap):
            record=self.w.review('A',c['token'],'independent','correctness',relative)
        self.assertNotEqual(record['hash'],hashlib.sha256((self.w.path/relative).read_bytes()).hexdigest())
        with self.assertRaises(Error):self.w.complete('A',c['token'],'Changed report refuses')

    def test_release_gap_is_authoritative_and_not_a_prose_waiver(self):
        from tequio.security import COVERAGE
        t=self.task(risk='security',reads=['candidate']);t.update(kind='release',candidate_paths=['candidate'],acceptance_evidence={'version':1,'permits':[['executed']]})
        (self.root/'candidate').mkdir();(self.root/'candidate/value').write_text('Bounded current candidate')
        self.add(t);c=self.w.claim('writer');self.w.verify('A',c['token']);self.docs(c);self.record(c)
        p,data=self.report(kind='security')
        data.update(candidate_paths=['candidate'],gaps=['A required boundary remains unobserved'],coverage={a:{'disposition':'reviewed','reason':'Inspected the current bounded candidate and declared evidence.', 'evidence':['candidate']} for a in COVERAGE})
        (self.w.path/p).write_text(json.dumps(data))
        with self.assertRaisesRegex(Error,'gaps must be findings'):self.w.review('A',c['token'],'security','security',p)
        data['findings']=data['gaps'];(self.w.path/p).write_text(json.dumps(data))
        self.w.review('A',c['token'],'security','security',p)
        with self.assertRaises(Error):self.w.complete('A',c['token'],'Open gap is not complete')

    def test_mapped_revision_cannot_drop_enhanced_policy(self):
        from tequio.revision import Revision
        a=self.task();a['acceptance_evidence']={'version':1,'permits':[['executed']]};self.add(a)
        proposal={'version':1,'reason':'Refine the bounded outcome with an explicit replacement.', 'supersede':['A'],'replacements':{'A':['B']},'tasks':[self.task('B')],'rebindings':[]}
        path=self.w.path/'tasks/revision.json';path.write_text(json.dumps(proposal))
        with self.assertRaisesRegex(Error,'cannot be dropped'):Revision(self.w).preview('tasks/revision.json')
        proposal['tasks'][0]['acceptance_evidence']={'version':1,'permits':[['executed']]};path.write_text(json.dumps(proposal))
        self.assertEqual(Revision(self.w).preview('tasks/revision.json')['acceptance'],{'enhanced':1,'legacy':0})

    def test_declared_resource_nested_reserved_paths_refuse(self):
        t=self.task(writes=['src']);t['acceptance_evidence']={'version':1,'permits':[['inspected']]};self.add(t)
        target=self.root/'src/.tequio/private';target.parent.mkdir(parents=True);target.write_text('Must never become inspection evidence')
        c=self.w.claim('writer');self.w.verify('A',c['token']);self.docs(c)
        with self.assertRaisesRegex(Error,'reserved'):self.record(c,evidence=[{'form':'inspected','path':'src/.tequio/private','sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'locator':'not a public contract'}])

    def test_legacy_tasks_explicitly_unassessed(self):
        self.add(self.task());c=self.w.claim('writer');self.w.verify('A',c['token']);self.docs(c)
        path=self.w.path/'reviews/legacy.md';path.write_text('Independent legacy report inspects the bounded declared behavior and current proof. No unresolved findings remain in this fixture.')
        self.w.review('A',c['token'],'independent','correctness','reviews/legacy.md')
        self.w.complete('A',c['token'],'Legacy behavior preserved')
        self.assertEqual(proof(self.root,'fixture','A')['tasks'][0]['acceptance']['state'],'legacy-unassessed')

    def test_invalid_unicode_and_nul_are_fixed_refusals(self):
        c = self.prepare()
        for bad in ('\ud800', '\x00'):
            with self.subTest(kind='report-path', bad=repr(bad)):
                with self.assertRaisesRegex(Error, '^Acceptance evidence invalid$'):
                    self.w.review('A', c['token'], 'independent', 'correctness', 'reviews/' + bad + '.json')
            p, data = self.report()
            data['decisions'][0]['evidence'][0]['witness'] = bad
            (self.w.path / p).write_text(json.dumps(data))
            with self.subTest(kind='witness', bad=repr(bad)):
                with self.assertRaisesRegex(Error, '^Acceptance execution witness invalid$'):
                    self.w.review('A', c['token'], 'independent', 'correctness', p)
            observed = [{'form':'observed', 'path':'evidence/observations/' + bad,
                         'sha256':'0'*64, 'locator':'bounded observation'}]
            p, _ = self.report(evidence=observed)
            with self.subTest(kind='artifact-path', bad=repr(bad)):
                with self.assertRaisesRegex(Error, '^Acceptance evidence invalid$'):
                    self.w.review('A', c['token'], 'independent', 'correctness', p)
