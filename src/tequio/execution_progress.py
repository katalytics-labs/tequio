"""Read-only, fixed-field execution observations; no acceptance or spending gate."""
import contextlib
import json
import math
import sqlite3
import time

from .core import Error, Workspace, name
from .run_context import policy, valid_context

_UNSET = object()

_STATES = frozenset(('draft', 'ready', 'running', 'review', 'blocked', 'done', 'superseded'))
_COUNTERS = ('published_verifications', 'successful_verifications', 'documentation_records',
             'correctness_reviews', 'security_reviews', 'completion_records')


def _limits(path):
    """Load and validate the same policy bytes; never export private fields."""
    # policy() supplies canonical state/digest; a second read must match that digest.
    from .run_context import digest
    observed = policy(path)
    if observed['state'] != 'valid':
        return observed, 'policy-' + observed['state'], None
    try:
        value = json.loads((path / 'run-policy.json').read_bytes())
        if digest(value) != observed['digest']:
            return {'state': 'changed-during-read', 'digest': None}, 'policy-changed-during-read', None
    except (OSError, ValueError, UnicodeError, TypeError):
        return {'state': 'changed-during-read', 'digest': None}, 'policy-changed-during-read', None
    limits = value.get('execution_checkpoints')
    return observed, 'configured' if limits is not None else 'legacy-unbudgeted', limits


def _finite_time(value):
    try:
        return type(value) in (int, float) and math.isfinite(value) and value >= 0
    except OverflowError:
        return False


def _clock(path, current_policy, now, checkpoint=_UNSET):
    try:
        if checkpoint is not _UNSET:
            if checkpoint.get('issue'):return ('missing' if checkpoint['issue']=='missing' else 'unusable'), None
            saved = json.loads(checkpoint['raw'])
        else:
            saved = json.loads((path / 'checkpoint.json').read_bytes())
    except FileNotFoundError:
        return 'missing', None
    except (OSError, ValueError, UnicodeError, RecursionError):
        return 'unusable', None
    required = {'summary': str, 'next_action': str, 'project_snapshot': str, 'inputs': str, 'status': dict}
    if (not isinstance(saved, dict) or type(saved.get('checkpoint_version')) is not int
            or saved['checkpoint_version'] != 1
            or any(not isinstance(saved.get(k), kind) for k, kind in required.items())
            or not valid_context(saved.get('context'))):
        return 'unusable', None
    if current_policy['state'] != 'valid':
        return 'policy-unavailable', None
    if saved['context']['policy'] != current_policy:
        return 'policy-drift', None
    at = saved.get('at')
    if not _finite_time(at) or not _finite_time(now) or now < at:
        return 'invalid-time', None
    return 'observed', now - at


def progress(project, workspace, task=None, *, now=None, _checkpoint=_UNSET):
    """Count historical CLI publications, not report files or hidden host activity."""
    if task is not None:
        name(task)
    w = Workspace(project, workspace)
    current_policy,state,limits=_limits(w.path)
    v2=state=='configured' and limits['version']==2
    with contextlib.closing(sqlite3.connect((w.path / 'state.sqlite3').as_uri() + '?mode=ro', uri=True)) as con:
        con.execute('BEGIN')  # One read snapshot; no schema/receipt/process mutation.
        rows = con.execute('SELECT id,status FROM tasks' + (' WHERE id=?' if task and not v2 else '') + ' ORDER BY id',
                           (task,) if task and not v2 else ()).fetchall()
        if task and not any(tid==task for tid,status in rows):
            raise Error('Task not found')
        if v2:events=con.execute('SELECT seq,at,kind,data FROM events ORDER BY seq').fetchall()
        else:events = con.execute("SELECT kind,data FROM events WHERE kind IN ('verified','reviewed','documentation-recorded','completed') ORDER BY seq").fetchall()
    if v2:return _progress_v2(w,rows,events,task,current_policy,limits,now,_checkpoint)
    tasks = {name(tid): {'task': tid, 'lifecycle': state if state in _STATES else 'invalid',
                         **dict.fromkeys(_COUNTERS, 0)} for tid, state in rows}
    issues = sum(item['lifecycle'] == 'invalid' for item in tasks.values())
    for kind, raw in events:
        try:
            data = json.loads(raw)
            if not isinstance(data, dict) or not isinstance(data.get('id'), str):
                raise ValueError('Invalid event')
            if data['id'] not in tasks:
                if task is None:
                    issues += 1
                continue
            item = tasks[data['id']]
            if kind == 'verified':
                item['published_verifications'] += 1
                if type(data.get('passed')) is not bool:
                    issues += 1
                elif data['passed']:
                    item['successful_verifications'] += 1
            elif kind == 'documentation-recorded':
                item['documentation_records'] += 1
            elif kind == 'completed':
                item['completion_records'] += 1
            elif data.get('kind') in ('correctness', 'security'):
                item[data['kind'] + '_reviews'] += 1
            else:
                issues += 1
        except (ValueError, TypeError, UnicodeError):
            issues += 1
    clock_state, elapsed = _clock(w.path, current_policy, time.time() if now is None else now, _checkpoint)
    reasons = []
    if state != 'configured':
        reasons.append({'reason': state})
    else:
        if elapsed is None:
            reasons.append({'reason': 'checkpoint-time-unknown'})
        elif elapsed >= limits['wall_minutes'] * 60:
            reasons.append({'reason': 'wall-time-checkpoint'})
        for item in tasks.values():
            if (item['lifecycle'] not in ('done', 'superseded')
                    and item['published_verifications'] >= limits['max_verifications_per_task']):
                reasons.append({'reason': 'verification-checkpoint', 'task': item['task']})
    if issues:
        reasons.append({'reason': 'observation-incomplete'})
    return {'schema_version': 1, 'tasks': list(tasks.values()),
            'recorded_tasks': len(tasks), 'recorded_done': sum(t['lifecycle'] == 'done' for t in tasks.values()),
            'observation_issues': issues,
            'execution_checkpoints': {'state': state, 'limits': limits,
                                      'clock': clock_state, 'elapsed_wall_seconds': elapsed,
                                      'checkpoint_required': bool(reasons), 'reasons': reasons},
            'usage': {'tokens': None, 'cost': None, 'source': 'unavailable'},
            'limits': 'Historical CLI publications only, not current acceptance, all launched attempts, external effects, arbitrary agent reviews or active work time. Checkpoint advice neither grants authorization nor blocks lifecycle transitions. Usage is unknown; use proof for current evidence.'}


def _unique_object(items):
    value={}
    for key,item in items:
        if key in value:raise ValueError('Duplicate observation key')
        value[key]=item
    return value


def _counts(rows, events):
    """Global v2 publication counters and structural completeness observation."""
    tasks={name(tid):{'task':tid,'lifecycle':state if state in _STATES else 'invalid',
                      **dict.fromkeys(_COUNTERS,0)} for tid,state in rows}
    issues=sum(t['lifecycle']=='invalid' for t in tasks.values())
    previous=0
    for seq,at,kind,raw in events:
        try:
            if type(seq) is not int or seq<=previous or not _finite_time(at) or not isinstance(kind,str) or not kind:
                raise ValueError('Invalid event shape')
            previous=seq
            if not isinstance(raw,str):raise ValueError('Invalid event encoding')
            data=json.loads(raw,object_pairs_hook=_unique_object)
            if not isinstance(data,dict):raise ValueError('Invalid event data')
            if kind not in ('verified','reviewed','documentation-recorded','completed'):continue
            if data.get('id') not in tasks:raise ValueError('Unrecognized publication task')
            item=tasks[data['id']]
            if kind=='verified':
                item['published_verifications']+=1
                if type(data.get('passed')) is not bool:raise ValueError('Invalid verification observation')
                item['successful_verifications']+=int(data['passed'])
            elif kind=='reviewed':
                if data.get('kind') not in ('correctness','security'):raise ValueError('Invalid review observation')
                item[data['kind']+'_reviews']+=1
            elif kind=='documentation-recorded':item['documentation_records']+=1
            else:item['completion_records']+=1
        except (ValueError,TypeError,UnicodeError,RecursionError):issues+=1
    return tasks,issues


def checkpoint_context(workspace):
    """Capture v2 anchor/context from one DB snapshot and one policy observation."""
    from .run_context import policy_observation, snapshot, digest
    observed,value=policy_observation(workspace.path)
    limits=value.get('execution_checkpoints') if observed['state']=='valid' else None
    if not limits or limits['version']!=2:
        return snapshot(workspace,policy_observation=observed),None
    with contextlib.closing(sqlite3.connect((workspace.path/'state.sqlite3').as_uri()+'?mode=ro',uri=True)) as con:
        con.execute('BEGIN')
        context=snapshot(workspace,connection=con,policy_observation=observed)
        rows=con.execute('SELECT id,status FROM tasks ORDER BY id').fetchall()
        events=con.execute('SELECT seq,at,kind,data FROM events ORDER BY seq').fetchall()
        tasks,issues=_counts(rows,events)
        if issues:raise Error('Cannot acknowledge incomplete execution history')
        if context['task_ids']!=list(tasks):raise Error('Checkpoint task snapshot changed')
        anchor={'version':1,'controller':digest(str(workspace.project)),'workspace':workspace.path.name,
                'policy':observed['digest'],'barrier':events[-1][0] if events else 0,
                'prefix':digest([list(row) for row in events]),
                'baseline':{tid:t['published_verifications'] for tid,t in tasks.items()}}
    return context,anchor


def _anchor(workspace, saved, rows, events, current_policy, clock, issues):
    from .run_context import digest
    try:
        if clock!='observed' or issues:raise ValueError('Unusable observation')
        anchor=saved['execution_acknowledgment']
        if not isinstance(anchor,dict) or set(anchor)!={'version','controller','workspace','policy','barrier','prefix','baseline'}:
            raise ValueError('Invalid anchor shape')
        if type(anchor['version']) is not int or anchor['version']!=1:raise ValueError('Unsupported anchor')
        if (anchor['controller']!=digest(str(workspace.project)) or anchor['workspace']!=workspace.path.name
                or anchor['policy']!=current_policy['digest']):raise ValueError('Anchor identity drift')
        barrier=anchor['barrier']
        if type(barrier) is not int or barrier<0 or barrier>(events[-1][0] if events else 0):raise ValueError('Invalid barrier')
        prefix=[row for row in events if row[0]<=barrier]
        if barrier and (not prefix or prefix[-1][0]!=barrier):raise ValueError('Missing barrier')
        if digest([list(row) for row in prefix])!=anchor['prefix']:raise ValueError('History prefix changed')
        baseline=anchor['baseline'];ids=saved['context']['task_ids'];current={tid for tid,state in rows}
        if (not isinstance(baseline,dict) or len(ids)!=len(set(ids)) or set(baseline)!=set(ids)
                or not set(ids)<=current or any(type(v) is not int or v<0 for v in baseline.values())):
            raise ValueError('Invalid task baseline')
        captured_rows=[row for row in rows if row[0] in baseline]
        counted,prefix_issues=_counts(captured_rows,prefix)
        if prefix_issues:raise ValueError('Incomplete prefix')
        if any(baseline.get(tid,0)!=t['published_verifications'] for tid,t in counted.items()):
            raise ValueError('Counter baseline changed')
        return {'state':'current','barrier':barrier},baseline
    except (Error,ValueError,TypeError,KeyError,AttributeError,IndexError):
        return {'state':'unknown','barrier':None},None


def _progress_v2(workspace, rows, events, task, current_policy, limits, now, checkpoint):
    from .run_context import _checkpoint_bytes
    observed=_checkpoint_bytes(workspace) if checkpoint is _UNSET else checkpoint
    clock,elapsed=_clock(workspace.path,current_policy,time.time() if now is None else now,observed)
    try:saved=json.loads(observed['raw'],object_pairs_hook=_unique_object) if not observed.get('issue') else None
    except (ValueError,TypeError,KeyError,UnicodeError,RecursionError):saved=None
    tasks,issues=_counts(rows,events)
    acknowledgment,baseline=_anchor(workspace,saved,rows,events,current_policy,clock,issues)
    selected=[t for tid,t in tasks.items() if task is None or tid==task]
    reasons=[];acknowledged=[]
    if elapsed is None:reasons.append({'reason':'checkpoint-time-unknown'})
    elif elapsed>=limits['wall_minutes']*60:reasons.append({'reason':'wall-time-checkpoint'})
    if baseline is None:reasons.append({'reason':'checkpoint-acknowledgment-unknown'})
    for item in selected:
        count=item['published_verifications']-baseline.get(item['task'],0) if baseline is not None else None
        item['verifications_since_acknowledgment']=count
        if item['lifecycle'] in ('done','superseded'):continue
        if count is not None and count>=limits['max_verifications_per_task']:
            reasons.append({'reason':'verification-checkpoint','task':item['task']})
        elif count is not None and item['published_verifications']>=limits['max_verifications_per_task']:
            acknowledged.append({'reason':'verification-threshold-acknowledged','task':item['task']})
    if issues:reasons.append({'reason':'observation-incomplete'})
    return {'schema_version':2,'tasks':selected,'recorded_tasks':len(selected),
            'recorded_done':sum(t['lifecycle']=='done' for t in selected),'observation_issues':issues,
            'execution_checkpoints':{'state':'configured','limits':limits,'clock':clock,
                'elapsed_wall_seconds':elapsed,'checkpoint_required':bool(reasons),'reasons':reasons,
                'acknowledgment':acknowledgment,'acknowledged_thresholds':acknowledged},
            'usage':{'tokens':None,'cost':None,'source':'unavailable'},
            'limits':'Cumulative CLI publications remain historical; since-acknowledgment counts require a complete matching observed prefix. Local integrity is not malicious-owner authentication or knowledge of unobserved earlier deletion. Advisory only; no authorization, spending or acceptance authority.'}


def status_observation(workspace, *, checkpoint=_UNSET):
    """Reuse progress semantics without duplicating its task list in Status."""
    try:
        observed = progress(workspace.project, workspace.path.name, _checkpoint=checkpoint)
        return {k: observed[k] for k in ('execution_checkpoints', 'usage')}
    except (Error, OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return {'execution_checkpoints': {
                    'state': 'unavailable', 'limits': None, 'clock': 'unavailable',
                    'elapsed_wall_seconds': None, 'checkpoint_required': True,
                    'reasons': [{'reason': 'observation-incomplete'}]},
                'usage': {'tokens': None, 'cost': None, 'source': 'unavailable'}}
