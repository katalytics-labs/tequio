"""Phase diagnostics improve recovery guidance without changing hash boundaries."""
import contextlib
import json
import sqlite3
import unittest

import test_lifecycle as fixtures
from tequio.core import Error
from tequio.freshness import inputs
from tequio.task_review import TaskReview


class FreshnessDiagnostics(unittest.TestCase):
    setUp=fixtures.Lifecycle.setUp
    tearDown=fixtures.Lifecycle.tearDown
    task=fixtures.Lifecycle.task
    add=fixtures.Lifecycle.add

    def scoped_task(self):
        t=self.task();t['freshness']={'mode':'scoped-v1','independent':True,'shared_contracts':[],'config':[],'mandatory_context':[]}
        return t

    def assert_current_refusal(self, phase, state):
        before=(self.w.path/'state.sqlite3').read_bytes()
        with contextlib.closing(sqlite3.connect(self.w.path/'state.sqlite3')) as con:
            with self.assertRaises(Error) as caught:self.w.current(con)
        message=str(caught.exception)
        self.assertTrue(message.startswith(phase+' missing or stale; analyze/replan before implementation'))
        self.assertIn(phase+' receipt is '+state,message)
        self.assertIn('briefs/, analysis/, specs/',message)
        self.assertIn('Reconcile',message);self.assertIn('scoped-v1 does not bypass',message)
        if phase=='plan':self.assertIn('plans/',message)
        self.assertEqual(before,(self.w.path/'state.sqlite3').read_bytes())

    def test_missing_phase_and_each_stale_root(self):
        for phase in ('analysis','plan'):
            with self.subTest(missing=phase):
                with self.w.transaction() as con:con.execute('DELETE FROM meta WHERE key=?',(phase,))
                self.assert_current_refusal(phase,'missing')
                self.w.record('analysis');self.w.record('plan')
        for root in ('briefs','analysis','specs','plans'):
            with self.subTest(stale=root):
                path=self.w.path/root/'new.md';path.write_text('Substantive changed contract')
                self.assert_current_refusal('plan' if root=='plans' else 'analysis','stale')
                self.w.record('analysis');self.w.record('plan')

    def test_uncited_plan_preserves_scoped_inputs_but_prepare_still_refuses(self):
        task=self.scoped_task();self.add(task)
        old=inputs(self.w,task)
        (self.w.path/'plans/future.md').write_text('Independent future plan')
        self.assertEqual(old,inputs(self.w,task))
        path=self.w.path/'tasks/new.json';task['id']='B';path.write_text(json.dumps([task]))
        with self.assertRaisesRegex(Error,'plan missing or stale'):TaskReview(self.w).prepare(path,'author')
        # Existing scoped execution still has its original input binding.
        self.assertEqual(self.w.claim('worker','A')['id'],'A')

    def test_briefs_and_specs_are_always_bound(self):
        t=self.scoped_task()
        for root in ('briefs','specs'):
            before=inputs(self.w,t);(self.w.path/root/'new.md').write_text('New mandatory input')
            self.assertNotEqual(before,inputs(self.w,t))

    def test_cited_proposal_binds_batch_and_task_but_not_mandatory_context(self):
        t=self.scoped_task();proposal=self.w.path/'design-proposals/feature.md'
        proposal.parent.mkdir();proposal.write_text('Reviewed scoped feature contract')
        t['sources'].append('design-proposals/feature.md#Outcome')
        path=self.w.path/'tasks/proposal.json';path.write_text(json.dumps([t]));gate=TaskReview(self.w)
        before_input=inputs(self.w,t);before_context=gate.context([t]);before_batch=gate.prepare(path,'author')['batch']
        proposal.write_text('Changed feature contract')
        self.assertNotEqual(before_input,inputs(self.w,t));self.assertNotEqual(before_context,gate.context([t]))
        self.assertNotEqual(before_batch,gate.prepare(path,'author')['batch'])
        t['freshness']['mandatory_context']=['design-proposals/feature.md']
        with self.assertRaisesRegex(Error,'Mandatory context must be a phase source'):self.w.validate_task(t)
