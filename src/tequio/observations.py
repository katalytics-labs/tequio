"""Opt-in private operator projections; no lifecycle or acceptance authority."""
import contextlib
import io
import json
import sqlite3
from .core import Error, digest, inside, name, require


def compact_checkpoint(data):
    """Reference the exact publication returned by checkpoint, never a later read.

    This byte encoding is the existing core.write publication format. A checkpoint
    API failure propagates before this renderer can produce a success response.
    """
    buffer=io.BytesIO()
    with io.TextIOWrapper(buffer,encoding=None,newline=None) as writer:
        writer.write(json.dumps(data,indent=2,ensure_ascii=False)+'\n')
        writer.flush()
        raw=buffer.getvalue()
    status=data['status']
    counts={}
    for task in status['tasks']:
        counts[task['status']]=counts.get(task['status'],0)+1
    context=data['context']
    result={'schema_version':1,'at':data['at'],
            'checkpoint':{'path':'checkpoint.json','hash':digest(raw)},
            'checkpoint_version':data['checkpoint_version'],
            'phases':status['phases'],'task_counts':counts,'total_tasks':len(status['tasks']),
            'context':{k:context[k] for k in ('policy','task_scope_digest','progress_digest') if k in context},
            'note':'Exact saved publication reference; checkpoint.json is mutable. No summary prose, task details or execution authority is included.'}


    if 'execution_acknowledgment' in data:
        anchor=data['execution_acknowledgment']
        valid=(isinstance(anchor,dict) and set(anchor)=={'version','controller','workspace','policy','barrier','prefix','baseline'}
               and isinstance(anchor['workspace'],str)
               and all(isinstance(anchor[k],str) and len(anchor[k])==64 and all(c in '0123456789abcdef' for c in anchor[k]) for k in ('controller','policy','prefix'))
               and type(anchor.get('version')) is int and anchor['version']==1
               and type(anchor.get('barrier')) is int and anchor['barrier']>=0
               and isinstance(anchor.get('baseline'),dict)
               and all(isinstance(k,str) and type(v) is int and v>=0 for k,v in anchor['baseline'].items()))
        result['execution_acknowledgment']={'state':'captured' if valid else 'unknown',
            'barrier':anchor['barrier'] if valid else None,
            'baseline_tasks':len(anchor['baseline']) if valid else None}
    return result


def compact_revision(result, *, prepared=False):
    allowed=('acceptance','revision','operation','version','proposal_hash','context',
             'state_hash','graph_hash','inheritance_hash','documentation_inheritance','supersede','new_tasks','rebindings',
             'affected_unfinished','historical_consumers','blockers','author')
    view={key:result[key] for key in allowed if key in result}
    total=len(result['unaffected'])
    view.update(schema_version=1,unaffected={'total':total,'returned':0,'omitted':total})
    if prepared:
        view['reference']={'path':'state.sqlite3','key':'revision-intent:'+result['revision']}
    else:
        view['full_observation']='Repeat revise preview without --compact; preview stores no receipt.'
    return view


def task_preflight(workspace, path, result):
    from .task_review import TaskReview, task_digest
    from .core import load
    tasks=load(path);gate=TaskReview(workspace)
    expected=digest((task_digest(tasks)+gate.context(tasks)).encode())
    require(expected==result['batch'],'Task diagnostics inputs changed after preparation')
    return gate.diagnostics(tasks)


def revision_preflight(workspace, relative, result):
    from .task_review import TaskReview
    raw=inside(workspace.path,relative).read_bytes()
    require(digest(raw)==result['proposal_hash'],'Revision diagnostics proposal changed after observation')
    return TaskReview(workspace).diagnostics(json.loads(raw)['tasks'])


_FIELDS={'id','title','outcome','scope','exclusions','sources','depends_on','reads','writes',
         'specialists','risk','stage','acceptance','checks','handoff','documentation',
         'freshness','security_assessment','capture','acceptance_evidence','kind',
         'candidate_paths','draft'}
_NESTED={'documentation':{'mode','paths','reason'},
         'freshness':{'mode','independent','shared_contracts','config','mandatory_context'},
         'security_assessment':{'surfaces','reason'},'capture':{'version','mode','max_bytes'},
         'acceptance_evidence':{'version','permits'},
         'draft':{'version','category','reason','next_action','source'}}
_STATES={'current','missing','failed','stale','invalid','unavailable','historical',
         'incomplete','not-observed','not-recorded','pending','legacy-unassessed',
         'supported','open','migration-required','draft-unassessed','not-applicable',
         'recorded-historical','not-recorded-legacy'}


def _state(value):
    state=value.get('state') if isinstance(value,dict) else value
    return state if isinstance(state,str) and state in _STATES else 'unavailable'


def _evidence(value):
    from .reporting import paths
    result={'state':_state(value)}
    if not isinstance(value,dict):return result
    for key in ('receipt','report'):
        selected=paths([value.get(key)])
        if selected:result[key]=selected[0]
    for key in ('receipt_hash','report_hash'):
        h=value.get(key)
        if isinstance(h,str) and len(h)==64 and all(c in '0123456789abcdef' for c in h):result[key]=h
    for key in ('executed','attempted','passed','skipped'):
        count=value.get(key)
        if type(count) is int and count>=0:result[key]=count
    return result


def _definition(body):
    definition={key:value for key,value in body.items() if key in _FIELDS}
    lists={'sources','depends_on','reads','writes','specialists','acceptance','candidate_paths'}
    strings={'id','title','outcome','scope','exclusions','risk','stage','handoff','kind'}
    for key,value in definition.items():
        if key in lists:
            require(isinstance(value,list) and all(isinstance(x,str) for x in value),'Task definition list invalid')
        elif key in strings:
            require(isinstance(value,str),'Task definition text invalid')
        elif key=='checks':
            require(isinstance(value,list) and all(isinstance(argv,list) and all(isinstance(x,str) for x in argv) for argv in value),'Task definition checks invalid')
        else:
            require(isinstance(value,dict),'Task definition contract invalid')
            value={k:v for k,v in value.items() if k in _NESTED[key]}
            for field,item in value.items():
                if field in ('paths','shared_contracts','config','mandatory_context','surfaces'):
                    require(isinstance(item,list) and all(isinstance(x,str) for x in item),'Task definition resources invalid')
                elif field=='permits':
                    require(isinstance(item,list) and all(isinstance(x,list) and all(y in ('executed','observed','inspected') for y in x) for x in item),'Task definition permits invalid')
                elif field in ('version','max_bytes'):
                    require(type(item) is int,'Task definition integer invalid')
                elif field=='independent':
                    require(type(item) is bool,'Task definition boolean invalid')
                else:
                    require(isinstance(item,str),'Task definition contract text invalid')
            definition[key]=value
    return definition


def show(workspace, tid):
    """One immutable definition and allowlisted current observations; mode=ro."""
    name(tid)
    with contextlib.closing(sqlite3.connect((workspace.path/'state.sqlite3').as_uri()+'?mode=ro',uri=True)) as con:
        con.row_factory=sqlite3.Row
        row=con.execute('SELECT id,body,status FROM tasks WHERE id=?',(tid,)).fetchone()
        require(row is not None,'Task not found')
        body=json.loads(row['body']);require(isinstance(body,dict),'Task body invalid')
        require(body.get('id')==tid,'Task identity invalid')
        definition=_definition(body)
        dependencies=workspace.effective_dependencies(body,con)
        require(isinstance(dependencies,list),'Dependency observation invalid')
        dependencies=[name(t) for t in dependencies]
    from .reporting import proof
    observed=proof(workspace.project,workspace.path.name,tid)['tasks'][0]
    lifecycle=row['status'] if row['status'] in ('draft','ready','running','review','done','superseded','blocked') else 'invalid'
    reviews=observed.get('reviews',{})
    return {'schema_version':1,'task':tid,'lifecycle':lifecycle,'definition':definition,
            'effective_dependencies':dependencies,
            'evidence':_state(observed.get('evidence')),
            'checks':_evidence(observed.get('checks')),
            'documentation':_evidence(observed.get('documentation')),
            'reviews':{kind:_evidence(reviews.get(kind)) for kind in ('correctness','security')},
            'security':{'state':_state(observed.get('security'))},
            'dependencies':[{'task':name(d['task']),'state':_state(d)} for d in observed.get('dependencies',[])],
            'diagnostics':workspace.task_diagnostics(body),
            'note':'Private declared definition and sequential current observations, not an atomic filesystem snapshot, public export or permission to act. Commands/resources in the definition may be sensitive; claim tokens, raw results and report prose are omitted.'}
