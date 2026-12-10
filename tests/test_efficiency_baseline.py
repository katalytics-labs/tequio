"""Synthetic provenance fixtures exercise mechanics, not actual independent reviews."""
import contextlib
import copy
import json
from pathlib import Path
import sqlite3
import sys
import unittest

import test_lifecycle as fixtures
from tequio.core import Error, digest
from tequio.revision import Revision, AREAS, binding, _hash
from tequio.reporting import proof
from tequio.observations import compact_revision


class Provenance(unittest.TestCase):
    setUp=fixtures.Lifecycle.setUp
    tearDown=fixtures.Lifecycle.tearDown
    add=fixtures.Lifecycle.add

    def task(self,tid='Task-A'):
        t=fixtures.Lifecycle.task(self,tid,writes=['src/app.py','docs/guide.md'])
        t['documentation']={'mode':'update','paths':['docs/guide.md'],'reason':'Document the actual bounded application behavior and its denied paths.'}
        t['checks']=[[sys.executable,'-c',"from pathlib import Path; assert Path('src/app.py').read_text()=='accepted fixture behavior'; assert len(Path('docs/guide.md').read_text().strip())>=40; print('current application and document presence asserted')"]]
        t['freshness']={'mode':'scoped-v1','independent':True,'shared_contracts':[],'config':[],'mandatory_context':[]}
        return t

    def body(self,tid):
        with self.w.transaction() as c:return json.loads(c.execute('SELECT body FROM tasks WHERE id=?',(tid,)).fetchone()[0])

    def meta(self,key,value=...):
        with self.w.transaction() as c:
            if value is ...:
                row=c.execute('SELECT value FROM meta WHERE key=?',(key,)).fetchone();return json.loads(row[0]) if row else None
            if value is None:c.execute('DELETE FROM meta WHERE key=?',(key,))
            else:c.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',(key,json.dumps(value)))

    def source(self,*,absent=False,supplied=False,directory=False):
        (self.root/'docs').mkdir();(self.root/'src').mkdir();(self.root/'src/app.py').write_text('accepted fixture behavior')
        doc=self.root/'docs/guide.md'
        if directory:doc.mkdir()
        elif not absent:doc.write_text('Original documentation covers the bounded application behavior.')
        t=self.task()
        if supplied:t['documentation_baseline']={'docs/guide.md':'0'*64}
        self.add(t);claim=self.w.claim('synthetic-author','Task-A')
        if directory:doc.rmdir()
        doc.write_text('The updated documentation covers actual application behavior and its relevant failure paths.')
        self.w.release('Task-A',claim['token'],'Synthetic source author deliberately releases for reviewed replacement.')
        return t

    def proposal(self,source='Task-A',target='Task-B',**changes):
        t=self.task(target)
        p={'version':2,'reason':'Retain a real observed documentation baseline in an identical-contract replacement.',
           'supersede':[source],'replacements':{source:[target]},'tasks':[t],'rebindings':[],
           'documentation_inheritance':{target:source}}
        p.update(changes)
        rel='tasks/proposal-'+target+'.json';(self.w.path/rel).write_text(json.dumps(p))
        return p,rel

    def accept(self,rel):
        engine=Revision(self.w);rid=engine.prepare(rel,'synthetic-author')['revision']
        for kind,areas in AREAS.items():
            report={'operation':'revision','revision':rid,'summary':'Synthetic deterministic revision gate fixture, not actual independent semantic assessment; tests precise state and byte bindings only.',
                    'coverage':{a:'Synthetic declared fixture coverage for '+a+'; actual independent engineering judgment is outside this test.' for a in areas},'findings':[]}
            path='reviews/'+rid+'-'+kind+'.json';(self.w.path/path).write_text(json.dumps(report))
            engine.review(rid,'synthetic-'+kind,kind,path)
        return engine,rid

    def inherit(self,source='Task-A',target='Task-B'):
        _,rel=self.proposal(source,target);engine,rid=self.accept(rel);engine.apply(rid)
        return engine,rid

    def document(self,claim):
        task=self.body(claim['id']);report={'summary':'Synthetic fixture reconciles every declared source with actual current implementation and real carried-forward documentation content.','deviations':[],
            'reconciliation':[{'source':s,'actual':['src/app.py'],'docs':['docs/guide.md'],'disposition':'implemented','notes':'Current fixture documentation describes the implemented bounded application behavior; no historical acceptance receipt is transferred.'} for s in task['sources']]}
        path='reviews/'+claim['id']+'-docs.json';(self.w.path/path).write_text(json.dumps(report));return self.w.document(claim['id'],claim['token'],path)

    def test_genuine_capture_inheritance_and_fresh_acceptance(self):
        self.source();old=self.body('Task-A');capture=self.meta('documentation-capture:Task-A');self.assertIsNotNone(capture)
        before=(self.root/'docs/guide.md').read_bytes();engine,rid=self.inherit()
        self.assertEqual(self.body('Task-A'),old)
        with self.w.transaction() as c:
            row=c.execute('SELECT checks,reviews FROM tasks WHERE id=?',('Task-B',)).fetchone();self.assertEqual(tuple(row),(None,None))
        b=self.body('Task-B');self.assertEqual(b['documentation_baseline'],old['documentation_baseline']);self.assertEqual(binding(self.w,b)['version'],2)
        claim=self.w.claim('synthetic-worker','Task-B')
        with self.assertRaises(Error):self.w.complete('Task-B',claim['token'],'No old proof can close this task.')
        self.assertTrue(self.w.verify('Task-B',claim['token'])['passed']);self.document(claim)
        with self.assertRaises(Error):self.w.complete('Task-B',claim['token'],'Fresh review remains required.')
        report='reviews/current-task-review.md';(self.w.path/report).write_text('Synthetic fixture report checks actual current task and new verification/documentation evidence, with no transferred historical approval. These actor labels test mechanics, not actual independence.')
        self.w.review('Task-B',claim['token'],'synthetic-reviewer','correctness',report,[])
        self.w.complete('Task-B',claim['token'],'Current checks, docs and fixture review accepted actual behavior.')
        self.assertEqual(before,(self.root/'docs/guide.md').read_bytes());self.assertTrue(engine.apply(rid)['already_applied'])
        print('provenance acceptance: genuine first capture, identical-contract inheritance, unchanged doc bytes and fresh checks/docs/review asserted')

    def test_supplied_legacy_nonregular_and_absence(self):
        self.source(supplied=True);self.assertIsNone(self.meta('documentation-capture:Task-A'))
        _,rel=self.proposal()
        with self.assertRaises(Error):Revision(self.w).preview(rel)
        print('capture eligibility: supplied baseline never receives authentic capture or inheritance')

    def test_legacy_capture_missing_cannot_be_recaptured(self):
        self.source();self.meta('documentation-capture:Task-A',None)
        claim=self.w.claim('synthetic-reclaimer','Task-A');self.w.release('Task-A',claim['token'],'Retain legacy baseline without retroactive authentication.')
        self.assertIsNone(self.meta('documentation-capture:Task-A'))
        _,rel=self.proposal()
        with self.assertRaises(Error):Revision(self.w).preview(rel)
        print('legacy eligibility: same-task reclaim preserves unproven baseline without silently authenticating it')

    def test_absent_file_null_is_genuine_and_missing_key_refuses(self):
        self.source(absent=True);capture=self.meta('documentation-capture:Task-A');self.assertEqual(capture['baseline'],{'docs/guide.md':None})
        self.inherit();b=self.body('Task-B');self.assertEqual(b['documentation_baseline'],{'docs/guide.md':None})
        with self.w.transaction() as c:
            b['documentation_baseline']={};c.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(b),'Task-B'))
        with self.assertRaises(Error):binding(self.w,b)
        print('baseline absence: genuine absent-file null differs from missing baseline keys')

    def test_nonregular_directory_never_gains_capture(self):
        self.source(directory=True);self.assertIsNone(self.meta('documentation-capture:Task-A'))
        _,rel=self.proposal()
        with self.assertRaises(Error):Revision(self.w).preview(rel)
        print('nonregular capture: existing directory cannot masquerade as absent-file null')

    def test_strict_grammar_contract_and_prepared_docs(self):
        self.source()
        p,rel=self.proposal();original=copy.deepcopy(p)
        variants=[]
        q=copy.deepcopy(p);q['documentation_inheritance']['Task-B']={'baseline':'0'*64};variants.append(q)
        for field in ('documentation_baseline','documentation_provenance','inputs','result_hash'):
            q=copy.deepcopy(p);q['tasks'][0][field]={};variants.append(q)
        for field in ('acceptance','writes','sources','documentation'):
            q=copy.deepcopy(p);q['tasks'][0][field]=(['changed'] if field!='documentation' else {'mode':'not-needed','paths':[],'reason':'Different documentation contract is outside inheritance scope.'});variants.append(q)
        for q in variants:
            (self.w.path/rel).write_text(json.dumps(q))
            with self.assertRaises(Error):Revision(self.w).preview(rel)
        (self.w.path/rel).write_text(json.dumps(original));engine,rid=self.accept(rel)
        compact=compact_revision(engine.preview(rel));self.assertEqual(compact['documentation_inheritance'],{'Task-B':'Task-A'});self.assertNotIn('baseline',json.dumps(compact))
        (self.root/'docs/guide.md').write_text('Updated documentation changed after exact independent revision fixture reviews.')
        with self.assertRaises(Error):engine.apply(rid)
        self.assertIsNone(self.meta('revision-application:'+rid))
        print('revision eligibility: identity-only grammar, injected runtime fields, contract drift and prepared doc changes refuse')

    def test_live_and_unknown_source_operations_refuse(self):
        self.source();_,rel=self.proposal()
        claim=self.w.claim('synthetic-owner','Task-A')
        with self.assertRaises(Error):Revision(self.w).preview(rel)
        self.w.release('Task-A',claim['token'],'Inspect source operation before replacement.')
        from tequio.verification import guard
        with guard(self.w,'Task-A'):
            self.assertTrue(Revision(self.w).preview(rel)['blockers'])
            with self.assertRaises(Error):Revision(self.w).prepare(rel,'synthetic-author')
        operation=self.w.path/'verification/Task-A.json';operation.parent.mkdir(exist_ok=True);operation.write_text('damaged')
        view=Revision(self.w).preview(rel);self.assertTrue(view['blockers'])
        with self.assertRaises(Error):Revision(self.w).prepare(rel,'synthetic-author')
        print('operation guards: active source ownership and unknown verification state prevent inheritance')

    def test_tamper_matrix_relevance_and_release(self):
        self.source();engine,rid=self.inherit();target=self.body('Task-B')
        current='revision-binding:Task-B';value=self.meta(current)
        keys=['documentation-capture:Task-A','documentation-provenance:Task-B',current,'revision-binding-history:'+rid+':Task-B','revision-application:'+rid]
        for key in keys:
            original=self.meta(key);self.meta(key,None)
            with self.assertRaises(Error):binding(self.w,target)
            with self.assertRaises(Error):self.w.claim('synthetic-owner','Task-B')
            self.meta(key,original)
            changed=copy.deepcopy(original)
            if key.startswith('documentation-capture'):changed['baseline']['docs/guide.md']='0'*64
            elif key.startswith('revision-application'):changed['hash']='0'*64
            elif key.startswith('documentation-provenance'):changed['definition']='0'*64
            else:changed['inputs']='0'*64
            self.meta(key,changed)
            with self.assertRaises(Error):binding(self.w,target)
            self.meta(key,original)
        capture=self.meta('documentation-capture:Task-A')
        with self.w.transaction() as c:
            event=c.execute('SELECT data FROM events WHERE seq=?',(capture['event'],)).fetchone()[0]
            c.execute('UPDATE events SET data=? WHERE seq=?',('{}',capture['event']))
        with self.assertRaises(Error):binding(self.w,target)
        with self.w.transaction() as c:
            c.execute('UPDATE events SET data=? WHERE seq=?',(event,capture['event']))
            stored=tuple(c.execute('SELECT seq,at,kind,data FROM events WHERE seq=?',(capture['event'],)).fetchone())
            c.execute('DELETE FROM events WHERE seq=?',(capture['event'],))
        with self.assertRaises(Error):binding(self.w,target)
        with self.w.transaction() as c:c.execute('INSERT INTO events(seq,at,kind,data) VALUES (?,?,?,?)',stored)
        source=self.body('Task-A')
        with self.w.transaction() as c:
            changed={**source,'documentation_baseline':{'docs/guide.md':'0'*64}}
            c.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(changed),'Task-A'))
        with self.assertRaises(Error):binding(self.w,target)
        with self.w.transaction() as c:c.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(source),'Task-A'))
        application=self.meta('revision-application:'+rid);report=self.w.path/application['reviews']['correctness']['report'];raw=report.read_bytes();report.write_text('altered report')
        with self.assertRaises(Error):binding(self.w,target)
        report.write_bytes(raw);report.unlink()
        with self.assertRaises(Error):binding(self.w,target)
        report.write_bytes(raw)
        self.meta('revision-version',1)
        with self.assertRaises(Error):binding(self.w,target)
        self.meta('revision-version',2)
        for reference in (None,{'version':1,'origin':rid,'hash':'0'*64}):
            changed=copy.deepcopy(target)
            if reference is None:changed.pop('documentation_provenance')
            else:changed['documentation_provenance']=reference
            with self.w.transaction() as c:c.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(changed),'Task-B'))
            with self.assertRaises(Error):binding(self.w,changed)
            with self.assertRaises(Error):engine.apply(rid)
        with self.w.transaction() as c:c.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(target),'Task-B'))
        claim=self.w.claim('synthetic-owner','Task-B');self.meta(current,None)
        self.w.release('Task-B',claim['token'],'Stale provenance does not trap task ownership.')
        item=proof(self.root,'fixture','Task-B')['tasks'][0];self.assertEqual(item['evidence'],'invalid')
        self.meta(current,value)
        print('provenance integrity: capture/event/history/app/review/pointer/capability tampering refuses current reliance; release remains possible')

    def test_v2_atomic_failure_and_unchanged_docs_refusal(self):
        self.source();_,rel=self.proposal();engine,rid=self.accept(rel)
        from unittest.mock import patch
        with patch.object(self.w,'event',side_effect=RuntimeError('synthetic transaction failure')):
            with self.assertRaises(RuntimeError):engine.apply(rid)
        self.assertIsNone(self.meta('revision-application:'+rid));self.assertIsNone(self.meta('documentation-provenance:Task-B'))
        with self.w.transaction() as c:
            self.assertIsNone(c.execute('SELECT id FROM tasks WHERE id=?',('Task-B',)).fetchone())
            self.assertEqual(c.execute('SELECT status FROM tasks WHERE id=?',('Task-A',)).fetchone()[0],'ready')
        engine.apply(rid)
        before=self.meta('documentation-capture:Task-A')['baseline']['docs/guide.md']
        original='Original documentation covers the bounded application behavior.'
        self.assertEqual(digest(original.encode()),before)
        (self.root/'docs/guide.md').write_text(original)
        claim=self.w.claim('synthetic-owner','Task-B')
        # Green behavior checks cannot waive the baseline's actual-change guard.
        self.assertTrue(self.w.verify('Task-B',claim['token'])['passed'])
        with self.assertRaises(Error):self.document(claim)
        print('atomic/current proof: failed apply rolls back all state and unchanged inherited documentation cannot qualify')

    def test_completed_source_cannot_inherit(self):
        self.source();claim=self.w.claim('synthetic-owner','Task-A')
        self.assertTrue(self.w.verify('Task-A',claim['token'])['passed']);self.document(claim)
        report='reviews/source-completion.md';(self.w.path/report).write_text('Synthetic gate fixture confirms fresh actual check and documentation bindings only; these labels do not establish real independent semantic review of a product.')
        self.w.review('Task-A',claim['token'],'synthetic-reviewer','correctness',report,[])
        self.w.complete('Task-A',claim['token'],'Retain the completed source result and forbid inheritance from it.')
        _,rel=self.proposal()
        with self.assertRaises(Error):Revision(self.w).preview(rel)
        print('completed history: even authentic baseline capture cannot rewrite a completed source')

    def test_missing_both_live_references_cannot_fall_back_to_legacy(self):
        self.source();self.inherit();claim=self.w.claim('synthetic-owner','Task-B')
        self.assertTrue(self.w.verify('Task-B',claim['token'])['passed']);self.document(claim)
        current=self.meta('revision-binding:Task-B');required=self.meta('documentation-provenance:Task-B')
        self.meta('revision-binding:Task-B',None);self.meta('documentation-provenance:Task-B',None)
        for operation in (lambda:self.w.verify('Task-B',claim['token']),
                          lambda:self.document(claim),
                          lambda:self.w.complete('Task-B',claim['token'],'Missing provenance cannot close.')):
            with self.assertRaises(Error):operation()
        observed=proof(self.root,'fixture','Task-B')['tasks'][0]
        self.assertEqual(observed['evidence'],'invalid')
        self.w.release('Task-B',claim['token'],'Missing references preserve release without granting legacy execution.')
        with self.assertRaises(Error):self.w.claim('synthetic-owner','Task-B')
        self.meta('revision-binding:Task-B',current);self.meta('documentation-provenance:Task-B',required)
        self.assertEqual(binding(self.w,self.body('Task-B'))['version'],2)
        print('lost reference safety: deleting binding and obligation still blocks claim/verify/docs/complete and stales proof')

    def test_composed_missing_references_cannot_wash_through_v1_revision(self):
        self.source();engine,origin=self.inherit()
        prerequisite=fixtures.Lifecycle.task(self,'Task-P');self.add(prerequisite)
        accepted=self.w.claim('synthetic-prerequisite','Task-P')
        self.assertTrue(self.w.verify('Task-P',accepted['token'])['passed'])
        fixtures.Lifecycle.docs(self,accepted)
        report='reviews/prerequisite-fixture.md';(self.w.path/report).write_text('Synthetic state-gate fixture for a fresh prerequisite; verifies current check and documentation receipt references without claiming real independent product review.')
        self.w.review('Task-P',accepted['token'],'synthetic-reviewer','correctness',report,[])
        self.w.complete('Task-P',accepted['token'],'Fresh fixture prerequisite accepted through actual lifecycle.')
        unchanged=(self.root/'docs/guide.md').read_bytes()
        self.meta('revision-binding:Task-B',None);self.meta('documentation-provenance:Task-B',None)
        proposal={'version':1,'reason':'Attempt a normal reviewed dependency change after two live references were lost.',
                  'supersede':[],'replacements':{},'tasks':[],
                  'rebindings':[{'consumer':'Task-B','from':[],'to':['Task-P']}]}
        relative='tasks/missing-references-v1.json';(self.w.path/relative).write_text(json.dumps(proposal))
        with self.assertRaises(Error):Revision(self.w).preview(relative)
        with self.assertRaises(Error):Revision(self.w).prepare(relative,'synthetic-author')
        with self.assertRaises(Error):self.w.claim('synthetic-owner','Task-B')
        self.meta('documentation-capture:Task-A',None);self.meta('revision-application:'+origin,None)
        with self.assertRaises(Error):Revision(self.w).prepare(relative,'synthetic-author')
        with self.assertRaises(Error):self.w.claim('synthetic-owner','Task-B')
        self.assertEqual(proof(self.root,'fixture','Task-B')['tasks'][0]['evidence'],'invalid')
        self.assertEqual(unchanged,(self.root/'docs/guide.md').read_bytes())
        print('composed recovery: live-reference loss plus normal v1 rebind cannot wash provenance, including later capture/origin loss')

    def test_automatic_descendant_rebinding_preserves_lost_obligation(self):
        self.source();producer=fixtures.Lifecycle.task(self,'Task-P')
        intermediate=fixtures.Lifecycle.task(self,'Task-C',depends=['Task-P']);self.add(producer,intermediate)
        proposal,relative=self.proposal();proposal['tasks'][0]['depends_on']=['Task-C']
        (self.w.path/relative).write_text(json.dumps(proposal));engine,rid=self.accept(relative);engine.apply(rid)
        self.meta('revision-binding:Task-B',None);self.meta('documentation-provenance:Task-B',None)
        replacement={**producer,'id':'Task-P2'}
        followup={'version':1,'reason':'Refine a prerequisite whose affected descendant has lost live provenance metadata.',
                  'supersede':['Task-P'],'replacements':{'Task-P':['Task-P2']},'tasks':[replacement],'rebindings':[
                      {'consumer':'Task-C','from':['Task-P'],'to':['Task-P2']}]}
        path='tasks/affected-descendant.json';(self.w.path/path).write_text(json.dumps(followup))
        with self.assertRaises(Error):Revision(self.w).prepare(path,'synthetic-author')
        self.assertIsNone(self.meta('revision-binding:Task-B'))
        print('descendant integrity: producer refinement cannot regenerate legacy authority for a lost-provenance consumer')

    def test_later_v1_rebinding_preserves_provenance_and_capability(self):
        self.source();self.inherit()
        other=fixtures.Lifecycle.task(self,'Task-C');self.add(other)
        proposal={'version':1,'reason':'Add an explicitly reviewed prerequisite without dropping inherited provenance.',
                  'supersede':[],'replacements':{},'tasks':[],
                  'rebindings':[{'consumer':'Task-B','from':[],'to':['Task-C']}]}
        relative='tasks/later-v1.json';(self.w.path/relative).write_text(json.dumps(proposal))
        original=self.meta('documentation-provenance:Task-B');engine,rid=self.accept(relative);engine.apply(rid)
        current=binding(self.w,self.body('Task-B'))
        self.assertEqual(current['version'],2);self.assertEqual(current['dependencies'],['Task-C'])
        self.assertEqual(self.meta('documentation-provenance:Task-B'),original)
        self.assertEqual(self.meta('revision-version'),2);self.assertTrue(engine.apply(rid)['already_applied'])
        print('v1 continuation: later rebind preserves inherited provenance obligation and capability2')

    def test_eight_generation_chain_and_cycle_refusal(self):
        self.source();previous='Task-A'
        for depth in range(1,9):
            tid='Task-'+str(depth);self.inherit(previous,tid)
            body=self.body(tid);self.assertEqual(binding(self.w,body)['provenance']['depth'],depth)
            claim=self.w.claim('synthetic-owner',tid);self.w.release(tid,claim['token'],'Continue bounded synthetic chain.')
            previous=tid
        _,rel=self.proposal(previous,'Task-9')
        with self.assertRaises(Error):Revision(self.w).preview(rel)
        value=self.meta('revision-binding:'+previous);value['provenance']['source']=previous
        # A local recursive-state corruption cannot become a fresh baseline.
        self.meta('revision-binding:'+previous,value)
        with self.assertRaises(Error):binding(self.w,self.body(previous))
        print('bounded chain: eight inherited generations accepted, ninth and corrupted cycle refused')


if __name__=='__main__':unittest.main()
