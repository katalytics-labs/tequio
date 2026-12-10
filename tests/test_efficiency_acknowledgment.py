"""Synthetic acknowledgment observations, not cost or independent-review telemetry."""
import contextlib
import copy
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

import test_lifecycle as fixtures
import test_execution_progress as progress_fixtures
from tequio.core import Error, write
from tequio.execution_progress import progress
from tequio.run_context import policy, compact_resume, snapshot, _checkpoint_bytes
from tequio.observations import compact_checkpoint


class Acknowledgment(unittest.TestCase):
    setUp=fixtures.Lifecycle.setUp
    tearDown=fixtures.Lifecycle.tearDown
    task=fixtures.Lifecycle.task
    add=fixtures.Lifecycle.add
    write_policy=progress_fixtures.ExecutionProgress.write_policy
    publish=progress_fixtures.ExecutionProgress.publish

    def configure(self,version=2):
        return self.write_policy({'version':version,'wall_minutes':30,'max_verifications_per_task':2})

    def observe(self,task=None,**kw):
        before={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        value=progress(self.root,'fixture',task,**kw)
        self.assertEqual(before,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        return value

    def unknown(self,result):
        self.assertEqual(result['execution_checkpoints']['acknowledgment']['state'],'unknown')
        self.assertTrue(result['execution_checkpoints']['checkpoint_required'])
        self.assertTrue(all(t['verifications_since_acknowledgment'] is None for t in result['tasks']))

    def test_policy_v1_unchanged_and_v2_opt_in(self):
        self.add(self.task());self.configure(1)
        one=self.w.checkpoint('Legacy checkpoint','Legacy next action');before=self.observe()
        self.assertNotIn('execution_acknowledgment',one);self.assertEqual(before['schema_version'],1)
        self.assertNotIn('acknowledgment',before['execution_checkpoints'])
        self.configure(2);self.assertEqual(policy(self.w.path)['state'],'valid')
        self.unknown(self.observe())
        two=self.w.checkpoint('Opt-in acknowledgment','Next bounded outcome')
        self.assertEqual(two['checkpoint_version'],1)
        self.assertEqual(set(two['context']),set(one['context']))
        self.assertIn('execution_acknowledgment',two);self.assertEqual(self.observe()['schema_version'],2)
        self.configure(3);self.assertEqual(policy(self.w.path)['state'],'invalid')
        print('policy compatibility: v1 output/defaults retained, explicit v2 accepted, unsupported version3 refused')

    def test_legacy_symlink_and_large_policy_observation_compatibility(self):
        self.add(self.task('Task-A'));path=self.w.path/'run-policy.json'
        for linked in (False,True):
            for version in (1,2):
                if path.is_symlink():path.unlink()
                value=self.configure(version);value['private_material']='PRIVATE_POLICY_'+('x'*1100000)
                target=self.root/'policy-target.json';target.write_text(json.dumps(value))
                if linked:path.unlink();path.symlink_to(target)
                else:path.write_text(json.dumps(value))
                observed=policy(self.w.path);self.assertEqual(observed['state'],'valid')
                self.assertEqual(snapshot(self.w)['policy'],observed)
                saved=self.w.checkpoint('Legacy-compatible policy observation','No new observer symlink or size gates')
                self.assertEqual(saved['context']['policy'],observed)
                self.assertEqual('execution_acknowledgment' in saved,version==2)
                result=self.observe('Task-A');self.assertEqual(result['execution_checkpoints']['clock'],'observed')
                self.assertNotIn('PRIVATE_POLICY_',json.dumps(result))
                if version==2:self.assertEqual(result['execution_checkpoints']['acknowledgment']['state'],'current')
        print('legacy policy observation: regular/symlink large valid v1/v2 policies retain exact context digest and correct anchor selection')

    def test_policy_capture_reads_one_exact_legacy_observation(self):
        self.add(self.task('Task-A'));self.configure()
        from tequio.execution_progress import checkpoint_context
        path=self.w.path/'run-policy.json';original=Path.read_bytes;reads=[]
        def tracked(file):
            if file==path:reads.append(file)
            return original(file)
        with patch.object(Path,'read_bytes',tracked):context,anchor=checkpoint_context(self.w)
        self.assertEqual(len(reads),1);self.assertEqual(anchor['policy'],context['policy']['digest'])
        # A later complete policy replacement cannot mix its version into old bytes.
        old=path.read_bytes();changed=self.configure(1)
        def replaced(file):
            if file==path:return old
            return original(file)
        with patch.object(Path,'read_bytes',replaced):captured,ack=checkpoint_context(self.w)
        self.assertIsNotNone(ack);self.assertEqual(captured['policy']['digest'],anchor['policy'])
        self.assertNotEqual(captured['policy'],policy(self.w.path))
        print('single policy capture: version/context/anchor derive from one complete legacy byte observation without routing gates')

    def test_zero_event_capture_and_genuinely_new_task(self):
        self.configure()
        with self.w.transaction() as con:con.execute('DELETE FROM events')
        saved=self.w.checkpoint('Empty observed prefix','Import the next reviewed task')
        anchor=saved['execution_acknowledgment'];self.assertEqual(anchor['barrier'],0);self.assertEqual(anchor['baseline'],{})
        self.assertFalse(self.observe()['execution_checkpoints']['checkpoint_required'])
        self.add(self.task('Task-A'))
        observed=self.observe('Task-A');self.assertEqual(observed['tasks'][0]['verifications_since_acknowledgment'],0)
        print('zero-prefix acknowledgment: empty snapshot valid and genuinely later task starts at observed baseline zero')

    def test_real_publications_acknowledgment_reclaim_and_old_timestamp(self):
        failed=self.task('Task-A');failed['checks']=[[sys.executable,'-c',"from pathlib import Path; assert Path('task-a.txt').read_text()=='allowed'"]]
        success=self.task('Task-B');success['checks']=[[sys.executable,'-c',"from pathlib import Path; assert Path('task-b.txt').read_text()=='allowed'"]]
        (self.root/'task-a.txt').write_text('denied');(self.root/'task-b.txt').write_text('allowed')
        self.add(failed,success);self.configure();a=self.w.claim('synthetic-owner','Task-A');b=self.w.claim('synthetic-other','Task-B')
        for _ in range(2):self.assertFalse(self.w.verify('Task-A',a['token'])['passed'])
        self.assertTrue(self.w.verify('Task-B',b['token'])['passed'])
        self.unknown(self.observe())
        saved=self.w.checkpoint('Acknowledge observed corrections','Continue within current authorization')
        observed=self.observe();items={t['task']:t for t in observed['tasks']}
        self.assertEqual(items['Task-A']['published_verifications'],2);self.assertEqual(items['Task-A']['successful_verifications'],0)
        self.assertEqual(items['Task-B']['successful_verifications'],1)
        self.assertEqual(items['Task-A']['verifications_since_acknowledgment'],0)
        self.assertIn({'reason':'verification-threshold-acknowledged','task':'Task-A'},observed['execution_checkpoints']['acknowledged_thresholds'])
        self.assertFalse(observed['execution_checkpoints']['checkpoint_required'])
        self.w.release('Task-A',a['token'],'Reclaim does not reset cumulative observations.')
        a=self.w.claim('synthetic-reclaimer','Task-A');self.assertFalse(self.w.verify('Task-A',a['token'])['passed'])
        with self.w.transaction() as con:con.execute("UPDATE events SET at=? WHERE seq=(SELECT MAX(seq) FROM events)",(saved['at']-100,))
        after=self.observe('Task-A');self.assertEqual(after['tasks'][0]['published_verifications'],3)
        self.assertEqual(after['tasks'][0]['verifications_since_acknowledgment'],1)
        self.assertFalse(self.w.verify('Task-A',a['token'])['passed'])
        current=self.observe('Task-A');self.assertEqual(current['tasks'][0]['verifications_since_acknowledgment'],2)
        self.assertIn({'reason':'verification-checkpoint','task':'Task-A'},current['execution_checkpoints']['reasons'])
        with self.assertRaises(Error):self.w.complete('Task-A',a['token'],'Advice does not waive failed acceptance.')
        print('actual publications: failed/successful checks, acknowledged lifetime threshold, reclaim and older-timestamp new events asserted')

    def test_hidden_other_task_prefix_tamper_is_global(self):
        self.add(self.task('Task-A'),self.task('Task-B'));self.configure()
        self.publish('verified',{'id':'Task-A','passed':True});self.publish('verified',{'id':'Task-B','passed':False})
        saved=self.w.checkpoint('Observe global prefix','Inspect one task without hiding other history')
        with self.w.transaction() as con:
            seq=con.execute("SELECT MAX(seq) FROM events WHERE kind='verified'").fetchone()[0]
            original=tuple(con.execute('SELECT seq,at,kind,data FROM events WHERE seq=?',(seq,)).fetchone())
            con.execute('UPDATE events SET data=? WHERE seq=?',(json.dumps({'id':'Task-B','passed':True}),seq))
        filtered=self.observe('Task-A');self.unknown(filtered);self.assertEqual([t['task'] for t in filtered['tasks']],['Task-A'])
        with self.w.transaction() as con:
            con.execute('UPDATE events SET data=? WHERE seq=?',(original[3],seq));con.execute('DELETE FROM events WHERE seq=?',(seq,))
        self.unknown(self.observe('Task-A'))
        with self.w.transaction() as con:con.execute('INSERT INTO events(seq,at,kind,data) VALUES (?,?,?,?)',original)
        self.assertEqual(self.observe('Task-A')['execution_checkpoints']['acknowledgment']['state'],'current')
        print('global filtered integrity: hidden other-task same-sequence mutation and deletion invalidate one-task acknowledgment')

    def test_later_task_cannot_legitimize_unknown_prefix_publication(self):
        self.add(self.task('Task-A'));self.configure();saved=self.w.checkpoint('Captured task set','Reject retroactive task identities')
        self.publish('verified',{'id':'Task-Later','passed':True})
        with self.assertRaises(Error):self.w.checkpoint('Cannot acknowledge an unknown task publication','Retain the incomplete observation')
        # A corrupted anchor may name an exact prefix but cannot change its original task set.
        from tequio.run_context import digest
        with self.w.transaction() as con:
            prefix=[list(row) for row in con.execute('SELECT seq,at,kind,data FROM events ORDER BY seq')]
        saved['execution_acknowledgment']['barrier']=prefix[-1][0]
        saved['execution_acknowledgment']['prefix']=digest(prefix)
        write(self.w.path/'checkpoint.json',saved)
        self.add(self.task('Task-Later'))
        self.unknown(self.observe('Task-A'))
        print('captured task identity: later creation cannot legitimize an unknown publication already inside the saved prefix')

    def test_anchor_shape_identity_keys_and_clock_unknown(self):
        self.add(self.task('Task-A'));self.configure();saved=self.w.checkpoint('Valid observed snapshot','Inspect adverse anchor cases')
        path=self.w.path/'checkpoint.json'
        variants=[]
        for field,value in [('version',2),('barrier',True),('barrier',-1),('barrier',10**8),('controller','0'*64),('workspace','other'),('policy','0'*64),('prefix','0'*64),('baseline',{}),('baseline',{'Task-A':True}),('baseline',{'Task-A':1})]:
            wrong=copy.deepcopy(saved);wrong['execution_acknowledgment'][field]=value;variants.append(wrong)
        for wrong in variants:
            write(path,wrong);self.unknown(self.observe('Task-A'))
        for wrong in ({**saved,'at':float('inf')},{**saved,'at':saved['at']+100000},
                      {k:v for k,v in saved.items() if k!='execution_acknowledgment'},None,[]):
            write(path,wrong);self.unknown(self.observe('Task-A'))
        path.write_text('{');self.unknown(self.observe('Task-A'));path.unlink();self.unknown(self.observe('Task-A'))
        write(path,saved);new=self.configure();new['private_note']='Changed exact policy';(self.w.path/'run-policy.json').write_text(json.dumps(new))
        drift=self.observe('Task-A');self.unknown(drift);self.assertEqual(drift['execution_checkpoints']['clock'],'policy-drift')
        print('anchor unknown: malformed/legacy/future/truncated/controller-policy drift and omitted task keys never become zero corrections')

    def test_prefix_insertion_missing_row_and_malformed_json(self):
        self.add(self.task('Task-A'));self.configure()
        # A gap already present at capture is not retrospectively knowable history.
        with self.w.transaction() as con:
            old=tuple(con.execute('SELECT seq,at,kind,data FROM events ORDER BY seq LIMIT 1').fetchone())
            con.execute('DELETE FROM events WHERE seq=?',(old[0],))
        saved=self.w.checkpoint('Exact observed prefix with an existing gap','Detect later inserted history')
        with self.w.transaction() as con:con.execute('INSERT INTO events(seq,at,kind,data) VALUES (?,?,?,?)',old)
        self.unknown(self.observe('Task-A'))
        with self.w.transaction() as con:con.execute('DELETE FROM events WHERE seq=?',(old[0],))
        self.assertEqual(self.observe()['execution_checkpoints']['acknowledgment']['state'],'current')
        path=self.w.path/'checkpoint.json';valid=path.read_bytes()
        path.write_text('{"checkpoint_version":1,"checkpoint_version":1}')
        self.unknown(self.observe('Task-A'))
        path.write_text('['*1100+'0'+']'*1100);self.unknown(self.observe('Task-A'));path.write_bytes(valid)
        with self.w.transaction() as con:
            self.w.event(con,'verified',{'id':'Task-A','passed':True})
            seq=con.execute('SELECT MAX(seq) FROM events').fetchone()[0]
            con.execute('UPDATE events SET data=? WHERE seq=?',('{"id":"Task-A","passed":false,"passed":true}',seq))
        self.unknown(self.observe('Task-A'))
        with self.assertRaises(Error):self.w.checkpoint('Duplicate event keys cannot be acknowledged','Inspect current history')
        with self.w.transaction() as con:
            con.execute('DELETE FROM events WHERE seq=?',(seq,));con.execute('DELETE FROM tasks WHERE id=?',('Task-A',))
        self.unknown(self.observe())
        print('prefix adversity: later insertion, missing captured task and malformed/duplicate JSON remain unknown without pre-anchor omniscience')

    def test_one_database_snapshot_context_and_prefix(self):
        self.add(self.task('Task-A'));self.configure()
        with contextlib.closing(sqlite3.connect(self.w.path/'state.sqlite3')) as con:con.execute('PRAGMA journal_mode=WAL')
        original=snapshot;observed=[]
        def during(workspace,**kw):
            result=original(workspace,**kw);observed.append(kw['connection'])
            # A nested read must use the same open read transaction, not another context snapshot.
            self.assertTrue(kw['connection'].in_transaction)
            self.publish('verified',{'id':'Task-A','passed':True})
            return result
        with patch('tequio.run_context.snapshot',side_effect=during):saved=self.w.checkpoint('Single database snapshot','No split context/task counter capture')
        self.assertEqual(len(observed),1)
        anchor=saved['execution_acknowledgment'];self.assertEqual(set(anchor['baseline']),set(saved['context']['task_ids']))
        with self.w.transaction() as con:
            rows=[list(row) for row in con.execute('SELECT seq,at,kind,data FROM events WHERE seq<=? ORDER BY seq',(anchor['barrier'],))]
        from tequio.run_context import digest
        self.assertEqual(anchor['prefix'],digest(rows))
        self.assertEqual(anchor['baseline']['Task-A'],0)
        # Restore the fixture's ordinary journal mode after the intentional WAL interleaving.
        with contextlib.closing(sqlite3.connect(self.w.path/'state.sqlite3')) as con:con.execute('PRAGMA journal_mode=DELETE')
        after=self.observe('Task-A');self.assertEqual(after['tasks'][0]['verifications_since_acknowledgment'],1)
        print('snapshot binding: context/task-set/event columns/barrier and counters captured in one read transaction')

    def test_same_checkpoint_bytes_for_clock_anchor_and_compact_resume(self):
        self.add(self.task('Task-A'));self.configure();saved=self.w.checkpoint('Same-read anchor','Use the exact observed checkpoint bytes')
        observed=_checkpoint_bytes(self.w)
        original_reader=_checkpoint_bytes
        def changing(workspace):
            value=original_reader(workspace);write(workspace.path/'checkpoint.json',{'replacement':'unusable'});return value
        with patch('tequio.run_context._checkpoint_bytes',side_effect=changing) as reader:
            selected=progress(self.root,'fixture','Task-A')
        self.assertEqual(reader.call_count,1);self.assertEqual(selected['execution_checkpoints']['acknowledgment']['state'],'current')
        # The deliberate file replacement above is outside observe's read-only assertion.
        write(self.w.path/'checkpoint.json',saved)
        with patch('tequio.run_context._checkpoint_bytes',return_value=observed) as reader:
            compact=compact_resume(self.w)
        self.assertEqual(reader.call_count,1);self.assertEqual(compact['execution_checkpoints']['acknowledgment']['state'],'current')
        rendered=compact_checkpoint(saved);self.assertEqual(rendered['execution_acknowledgment']['state'],'captured')
        self.assertNotIn('baseline',rendered['execution_acknowledgment']);self.assertNotIn('PRIVATE_',json.dumps(compact))
        invalid=copy.deepcopy(saved);invalid['execution_acknowledgment']['barrier']={'raw':'PRIVATE_UNKNOWN'}
        projected=compact_checkpoint(invalid)['execution_acknowledgment']
        self.assertEqual(projected,{'state':'unknown','barrier':None,'baseline_tasks':None})
        print('checkpoint observation: one byte read reused by clock/anchor and compact resume, with allowlisted compact acknowledgment')

    def test_closed_tasks_excluded_and_incomplete_history_not_acknowledged(self):
        self.add(self.task('Task-A'));self.configure()
        self.publish('verified',{'id':'Task-A','passed':True});saved=self.w.checkpoint('Initial valid prefix','Inspect terminal loop semantics')
        for state in ('done','superseded'):
            with self.w.transaction() as con:con.execute('UPDATE tasks SET status=? WHERE id=?',(state,'Task-A'))
            for _ in range(2):self.publish('verified',{'id':'Task-A','passed':False})
            result=self.observe('Task-A')
            self.assertFalse(any(r['reason']=='verification-checkpoint' for r in result['execution_checkpoints']['reasons']))
        self.publish('verified',{'id':'Task-A','passed':'invalid'})
        self.unknown(self.observe());self.assertGreater(self.observe()['observation_issues'],0)
        with self.assertRaises(Error):self.w.checkpoint('Cannot bless broken observations','Inspect malformed history')
        print('advisory boundaries: closed tasks do not loop-warn and incomplete observed history cannot obtain an acknowledgment')


if __name__=='__main__':unittest.main()
