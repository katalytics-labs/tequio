"""Reviewed atomic backlog revisions; immutable definitions and explicit edge overlays."""
import contextlib
import json
import sqlite3
from .core import Error, digest, inside, name, require
from .task_review import TaskReview, AREAS, validate_readiness
from . import verification


def _definition(task):
    from .freshness import RUNTIME_FIELDS
    return _hash({k: v for k, v in task.items() if k not in RUNTIME_FIELDS})


def _hash(value):
    return digest(json.dumps(value, sort_keys=True, separators=(',', ':')).encode())


@contextlib.contextmanager
def _connection(w, con=None):
    con = con or getattr(w, '_revision_connection', None)
    if con is not None:
        yield con
    else:
        db = sqlite3.connect((w.path / 'state.sqlite3').as_uri() + '?mode=ro', uri=True)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()


def _get(con, key):
    row = con.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
    return json.loads(row[0]) if row else None


def check_version(w, con=None):
    with _connection(w, con) as db:
        marker = _get(db, 'revision-version')
        require(marker is None or type(marker) is int and marker in (1,2),
                'Unsupported revision workspace version')
        overlays = db.execute("SELECT key FROM meta WHERE key LIKE 'revision-binding:%' LIMIT 1").fetchone()
        require(not overlays or marker in (1,2), 'Revision capability marker missing')
        provenance=db.execute("SELECT key FROM meta WHERE key>='documentation-provenance:' AND key<'documentation-provenance;' LIMIT 1").fetchone()
        require(not provenance or marker==2, 'Documentation provenance capability marker missing')


def _capture(w, task, con):
    capture = _get(con, 'documentation-capture:' + task['id'])
    require(isinstance(capture,dict) and set(capture)=={'version','task','definition','baseline','hash','event','event_hash'}, 'Authentic documentation capture missing')
    content={k:capture[k] for k in ('version','task','definition','baseline')}
    require(type(capture['version']) is int and capture['version']==1 and capture['task']==task['id']
            and capture['definition']==_definition(task) and capture['hash']==_hash(content), 'Documentation capture changed')
    require(type(capture['event']) is int and capture['event']>0, 'Documentation capture event invalid')
    event=con.execute('SELECT seq,at,kind,data FROM events WHERE seq=?',(capture['event'],)).fetchone()
    require(event and event[2]=='documentation-baseline-captured' and json.loads(event[3])=={'id':task['id'],'capture':capture['hash']}
            and capture['event_hash']==_hash(list(event)), 'Documentation capture event changed')
    policy=w.documentation_policy(task)
    require(policy['mode']=='update' and policy['paths'] and isinstance(capture['baseline'],dict)
            and set(capture['baseline'])==set(policy['paths']) and task.get('documentation_baseline')==capture['baseline'], 'Documentation capture baseline changed')
    require(all(v is None or isinstance(v,str) and len(v)==64 and all(c in '0123456789abcdef' for c in v)
                for v in capture['baseline'].values()), 'Documentation capture digest invalid')
    return capture


def capture_baseline(w, task, con):
    """Called only when claim genuinely computed an absent baseline field."""
    policy=w.documentation_policy(task)
    if policy['mode']!='update' or not policy['paths']:
        return
    for relative in policy['paths']:
        path=inside(w.project,relative)
        if path.exists() and not path.is_file():
            return  # Preserve legacy claim behavior; this baseline is ineligible.
    require(_get(con,'documentation-capture:'+task['id']) is None, 'Documentation capture already exists; inspect missing task baseline')
    content={'version':1,'task':task['id'],'definition':_definition(task),'baseline':task['documentation_baseline']}
    hashed=_hash(content)
    w.event(con,'documentation-baseline-captured',{'id':task['id'],'capture':hashed})
    event=con.execute('SELECT MAX(seq) FROM events').fetchone()[0]
    observation=con.execute('SELECT seq,at,kind,data FROM events WHERE seq=?',(event,)).fetchone()
    con.execute('INSERT INTO meta VALUES (?,?)',('documentation-capture:'+task['id'],json.dumps({**content,'hash':hashed,'event':event,'event_hash':_hash(list(observation))})))


def _application(w, con, rid):
    app=_get(con,'revision-application:'+rid)
    require(isinstance(app,dict) and set(app)=={'version','revision','result','changes','reviews','hash'} and app.get('version') in (1,2) and type(app['version']) is int
            and app.get('revision')==rid and app.get('hash')==_hash([app['result'],app['changes'],app['reviews']]), 'Revision application binding changed')
    require(set(app['reviews'])==set(AREAS), 'Revision application reviews missing')
    for review in app['reviews'].values():
        path=inside(w.path,review['report'])
        require(path.is_file() and digest(path.read_bytes())==review['hash'] and review.get('findings')==[], 'Revision application review changed')
    return app


def _provenance(w, task, value, con, trail):
    require(task['id'] not in trail and len(trail)<8, 'Documentation provenance cycle or depth limit')
    p=value['provenance']
    require(isinstance(p,dict) and set(p)=={'version','source','source_body','source_binding','capture','baseline','depth','origin'}, 'Documentation provenance invalid')
    require(type(p['version']) is int and p['version']==1 and type(p['depth']) is int and 1<=p['depth']<=8, 'Documentation provenance depth invalid')
    source=name(p['source']);require(source!=task['id'], 'Documentation provenance cycle')
    row=con.execute('SELECT body,status FROM tasks WHERE id=?',(source,)).fetchone()
    require(row and row[1]=='superseded', 'Documentation provenance source unavailable')
    body=json.loads(row[0]);require(_hash(body)==p['source_body'], 'Documentation provenance source body changed')
    source_binding=binding(w,body,con,_trail=trail+(task['id'],))
    require(source_binding==p['source_binding'], 'Documentation provenance source projection changed')
    if source_binding:_application(w,con,source_binding['revision'])
    if source_binding and source_binding['version']==2:
        prior=source_binding['provenance']
        require(p['depth']==prior['depth']+1 and p['capture']==prior['capture'] and p['baseline']==prior['baseline'], 'Documentation provenance chain changed')
    else:
        capture=_capture(w,body,con)
        require(p['depth']==1 and p['capture']=={'task':source,'hash':capture['hash'],'event':capture['event'],'event_hash':capture['event_hash']} and p['baseline']==capture['baseline'], 'Documentation provenance capture changed')
    require(task.get('documentation_baseline')==p['baseline'], 'Inherited documentation baseline changed')
    origin=_application(w,con,p['origin'])
    original=origin['changes'].get(task['id'],{}).get('binding')
    require(origin['version']==2 and original and original.get('provenance')==p
            and origin['changes'][task['id']].get('reference')==task.get('documentation_provenance'), 'Documentation provenance origin changed')


def binding(w, task, con=None, *, _trail=()):
    with _connection(w, con) as db:
        check_version(w, db)
        value = _get(db, 'revision-binding:' + task['id'])
        obligation=_get(db,'documentation-provenance:'+task['id'])
        reference=task.get('documentation_provenance')
        if value is None:
            require(obligation is None and reference is None, 'Documentation provenance binding missing')
            return None
        require(isinstance(value,dict) and type(value.get('version')) is int and value['version'] in (1,2), 'Invalid revision binding version')
        require(obligation is None and reference is None or value['version']==2, 'Documentation provenance binding downgraded')
        expected={'version','revision','definition','dependencies','inputs'} | ({'provenance'} if value['version']==2 else set())
        require(set(value)==expected and value['definition']==_definition(task), 'Revision definition binding changed')
        require(isinstance(value['inputs'],str) and len(value['inputs'])==64 and all(c in '0123456789abcdef' for c in value['inputs']), 'Invalid revision input binding')
        _ids(value['dependencies'])
        history=_get(db,'revision-binding-history:'+value['revision']+':'+task['id'])
        require(history==value, 'Revision binding history changed')
        if value['version']==2:
            require(isinstance(reference,dict) and set(reference)=={'version','origin','hash'} and
                    type(reference['version']) is int and reference['version']==1 and
                    reference['origin']==value['provenance']['origin'] and reference['hash']==_hash(value['provenance']), 'Documentation provenance body reference changed')
        if not getattr(w,'_revision_applying',False):
            app=_application(w,db,value['revision']) if value['version']==2 else _get(db,'revision-application:'+value['revision'])
            require(app and app.get('version') in (1,2) and app.get('hash')==_hash([app['result'],app['changes'],app['reviews']]) and app['changes'].get(task['id'],{}).get('binding')==value, 'Revision application binding changed')
            if value['version']==2:
                require(_get(db,'revision-version')==2, 'Documentation provenance capability marker missing')
                require(isinstance(obligation,dict) and set(obligation)=={'version','origin','definition'} and
                        type(obligation['version']) is int and obligation['version']==1 and
                        obligation['origin']==value['provenance']['origin'] and obligation['definition']==_definition(task), 'Documentation provenance obligation changed')
                origin=_application(w,db,obligation['origin'])
                require(origin['changes'].get(task['id'],{}).get('obligation')==obligation, 'Documentation provenance obligation application changed')
                _provenance(w,task,value,db,_trail)
        return value


def dependencies(w, task, con=None):
    value = binding(w, task, con)
    return list(value['dependencies'] if value else task.get('depends_on', []))


def expected_inputs(w, task, con=None):
    value = binding(w, task, con)
    return value['inputs'] if value else task.get('inputs')


def salt(w, task, base):
    value = binding(w, task)
    if not value:return base
    parts=[base,value['revision'],value['definition'],value['dependencies']]
    if value['version']==2:parts.append(value['provenance'])
    return _hash(parts)


def _ids(value):
    require(isinstance(value, list) and all(isinstance(v, str) for v in value), 'Expected dependency ID list')
    for v in value:
        name(v)
    require(len(set(value)) == len(value), 'Duplicate IDs or edges')


def _inheritances(w, con, proposal, rows, bodies):
    if proposal['version']==1:return {}
    from .freshness import RUNTIME_FIELDS
    new={t['id']:t for t in proposal['tasks']}
    records={}
    for target,source in proposal['documentation_inheritance'].items():
        require(source in proposal['supersede'] and proposal['replacements'].get(source)==[target]
                and target in new, 'Inheritance requires a one-to-one mapped replacement')
        row=rows[source];old=bodies[source];task=new[target]
        require(row['status'] in ('ready','blocked') and all(row[k] is None for k in ('owner','token','lease')), 'Inheritance source must be released and unowned')
        policy=w.documentation_policy(old)
        require(policy['mode']=='update' and policy['paths'] and task.get('documentation')==policy
                and task.get('sources')==old.get('sources'), 'Inheritance documentation contract changed')
        excluded=RUNTIME_FIELDS | {'id','depends_on'}
        require({k:v for k,v in old.items() if k not in excluded}=={k:v for k,v in task.items() if k not in excluded}, 'Inheritance immutable contract changed')
        projected=binding(w,old,con)
        if projected:_application(w,con,projected['revision'])
        if projected and projected['version']==2:
            prior=projected['provenance'];depth=prior['depth']+1;capture=prior['capture'];baseline=prior['baseline']
        else:
            observed=_capture(w,old,con);depth=1;capture={'task':source,'hash':observed['hash'],'event':observed['event'],'event_hash':observed['event_hash']};baseline=observed['baseline']
        require(depth<=8, 'Documentation provenance depth limit')
        require(set(baseline)==set(policy['paths']) and old.get('documentation_baseline')==baseline, 'Authentic documentation baseline incomplete')
        records[target]={'version':1,'source':source,'source_body':_hash(old),'source_binding':projected,
                         'capture':capture,'baseline':baseline,'depth':depth}
        # Include current doc bytes/modes in preparation, not in future mutable output obligations.
        records[target]['current_docs']=w.resource_hash(policy['paths'])
    return records


class Revision:
    def __init__(self, workspace):
        self.w = workspace

    def _proposal(self, relative):
        raw = inside(self.w.path, relative).read_bytes()
        def pairs(items):
            obj = {}
            for key, value in items:
                require(key not in obj, 'Duplicate proposal JSON key')
                obj[key] = value
            return obj
        p = json.loads(raw, object_pairs_hook=pairs)
        require(isinstance(p,dict) and type(p.get('version')) is int and p['version'] in (1,2), 'Unsupported revision proposal version')
        keys={'version','reason','supersede','replacements','tasks','rebindings'} | ({'documentation_inheritance'} if p['version']==2 else set())
        require(set(p)==keys, 'Invalid revision proposal keys')
        if p['version']==2:
            mapping=p['documentation_inheritance']
            require(isinstance(mapping,dict) and mapping and all(isinstance(v,str) for v in mapping.values()), 'Identity-only documentation inheritance required')
            _ids(list(mapping));_ids(list(mapping.values()))
        require(isinstance(p['reason'], str) and p['reason'].strip(), 'Revision reason required')
        _ids(p['supersede'])
        require(isinstance(p['tasks'], list) and isinstance(p['replacements'], dict) and isinstance(p['rebindings'], list), 'Invalid revision collections')
        ids = []
        for t in p['tasks']:
            if p['version']==2:
                from .freshness import RUNTIME_FIELDS
                require(isinstance(t,dict) and not set(t)&RUNTIME_FIELDS, 'Runtime fields cannot be supplied for inheritance')
            self.w.validate_task(t)
            _ids(t.get('depends_on', []))
            ids.append(t['id'])
        validate_readiness(p['tasks'])
        _ids(ids)
        require(set(p['replacements']) == set(p['supersede']), 'Replacement relation must cover exactly superseded IDs')
        covered = set()
        for targets in p['replacements'].values():
            _ids(targets)
            require(targets and set(targets) <= set(ids), 'Replacement relation requires new tasks')
            covered.update(targets)
        require(covered == set(ids), 'Every new task needs a replacement relation; use ordinary import for add-only work')
        consumers = []
        for r in p['rebindings']:
            require(isinstance(r, dict) and set(r) == {'consumer', 'from', 'to'}, 'Invalid rebinding keys')
            name(r['consumer']); consumers.append(r['consumer'])
            _ids(r['from']); _ids(r['to'])
            require(r['from'] != r['to'], 'Rebinding must change dependencies')
        _ids(consumers)
        require(p['supersede'] or p['rebindings'], 'Empty material revision')
        return p, digest(raw)

    def _inspect(self, con, relative, guarded=False):
        check_version(self.w, con)
        p, raw_hash = self._proposal(relative)
        rows = {r['id']: dict(r) for r in con.execute('SELECT * FROM tasks ORDER BY id')}
        bodies = {tid: json.loads(r['body']) for tid, r in rows.items()}
        old_edges = {tid: dependencies(self.w, t, con) for tid, t in bodies.items()}
        selected = set(p['supersede']); new = {t['id']: t for t in p['tasks']}
        require(not set(new) & set(rows), 'Task IDs immutable; replacement IDs must be new')
        require(selected <= set(rows), 'Unknown superseded task')
        require(all(rows[t]['status'] != 'done' and rows[t]['status'] != 'superseded' for t in selected), 'Cannot supersede completed or superseded task')
        from .acceptance import enabled
        for old, replacements in p['replacements'].items():
            require(not enabled(bodies[old]) or all(enabled(new[t]) for t in replacements), 'Acceptance contract cannot be dropped by replacement')
        inheritance=_inheritances(self.w,con,p,rows,bodies)
        edges = dict(old_edges); edges.update({tid: t.get('depends_on', []) for tid, t in new.items()})
        for r in p['rebindings']:
            tid = r['consumer']
            require(tid in rows and tid not in selected, 'Rebinding requires unchanged existing consumer')
            require(rows[tid]['status'] in {'ready', 'draft', 'blocked'}, 'Consumer must be unfinished and unclaimed')
            require(old_edges[tid] == r['from'], 'Rebinding from differs from current effective dependencies')
            edges[tid] = r['to']
        historical = set()
        for tid, deps in edges.items():
            if tid in selected or rows.get(tid, {}).get('status') == 'superseded':
                continue
            bad = set(deps) & (selected | {i for i, row in rows.items() if row['status'] == 'superseded'})
            if bad and rows.get(tid, {}).get('status') == 'done': historical.add(tid)
            else: require(not bad, 'Unfinished incoming edge to superseded task: ' + tid)
        def visit(tid, trail):
            require(tid in edges, 'Unknown dependency: ' + tid)
            require(tid not in trail, 'Dependency cycle')
            if tid in selected or rows.get(tid, {}).get('status') == 'superseded': return
            for dep in edges[tid]: visit(dep, trail | {tid})
        for tid in edges: visit(tid, set())
        affected = selected | {r['consumer'] for r in p['rebindings']}
        changed = True
        while changed:
            extra = {tid for tid, deps in old_edges.items() if rows[tid]['status'] != 'superseded' and set(deps) & affected}
            changed = not extra <= affected; affected |= extra
        historical |= {tid for tid in affected if rows[tid]['status'] == 'done'}
        unfinished = sorted(affected - historical)
        blockers = []
        for tid in unfinished:
            row = rows[tid]
            if row['status'] in {'running', 'review', 'superseded'} or any(row[k] is not None for k in ('owner', 'token', 'lease')):
                blockers.append({'task': tid, 'reason': 'active ownership or ineligible state'})
            state = verification.status(self.w, tid)
            attempt = state['attempt']
            if (state['lock_held'] and not guarded) or state['observed_group_live'] or attempt and attempt['state'] not in {'completed', 'reconciled'}:
                blockers.append({'task': tid, 'reason': 'unresolved verification operation'})
        try: self.w.current(con)
        except Error: blockers.append({'reason': 'phase receipts missing or stale'})
        # Completed definitions/sources remain hashed history, not live work to requalify.
        context_tasks = [t for tid, t in bodies.items() if rows[tid]['status'] != 'superseded'] + p['tasks']
        live_tasks = [t for tid, t in bodies.items() if rows[tid]['status'] not in {'done', 'superseded'}] + p['tasks']
        context = TaskReview(self.w).context(context_tasks, binding_tasks=live_tasks)
        state_hash = _hash([rows, old_edges, [(tid, _get(con, 'revision-binding:' + tid)) for tid in rows]])
        identity = {'operation': 'revision', 'version': p['version'], 'proposal_hash': raw_hash, 'context': context,
                    'state_hash': state_hash, 'graph_hash': _hash(edges)}
        if p['version']==2:identity['inheritance_hash']=_hash(inheritance)
        rid = _hash(identity)
        from .acceptance import counts
        public = {'acceptance': counts(p['tasks']), 'revision': rid, **identity, 'supersede': p['supersede'], 'new_tasks': list(new),
                  'rebindings': p['rebindings'], 'affected_unfinished': unfinished,
                  'historical_consumers': sorted(historical), 'unaffected': sorted(set(rows) - affected), 'blockers': blockers}
        if p['version']==2:public['documentation_inheritance']=p['documentation_inheritance']
        return p, public

    def preview(self, proposal_relative_path):
        with _connection(self.w) as con:
            return self._inspect(con, proposal_relative_path)[1]

    def prepare(self, path, author):
        name(author)
        with self.w.transaction() as con:
            p, view = self._inspect(con, path)
            require(not view['blockers'], 'Revision blocked; inspect preview')
            rid = view['revision']; key = 'revision-intent:' + rid
            old = _get(con, key)
            if old:
                require(old['author'] == author, 'Revision author is immutable')
            else:
                record = {'version': p['version'], 'operation': 'revision', 'revision': rid, 'path': path,
                          'author': author, 'proposal': p, 'preview': view}
                if p['version']==2:
                    rows={r['id']:dict(r) for r in con.execute('SELECT * FROM tasks')}
                    captures=_inheritances(self.w,con,p,rows,{tid:json.loads(r['body']) for tid,r in rows.items()})
                    require(_hash(captures)==view['inheritance_hash'], 'Inheritance capture changed during preparation')
                    record['inheritance']=captures
                con.execute('INSERT INTO meta VALUES (?,?)', (key, json.dumps(record)))
                self.w.event(con, 'revision-prepared', {'revision': rid, 'author': author})
        return {**view, 'author': author}

    def _record(self, con, rid, current=True, guarded=False):
        require(isinstance(rid, str) and len(rid) == 64 and all(c in '0123456789abcdef' for c in rid), 'Invalid revision ID')
        record = _get(con, 'revision-intent:' + rid)
        require(record and record.get('operation') == 'revision' and type(record.get('version')) is int and record['version'] in (1,2), 'Unknown or unsupported revision intent')
        view = record['preview']
        keys=('operation','version','proposal_hash','context','state_hash','graph_hash') + (('inheritance_hash',) if record['version']==2 else ())
        require(view['version']==record['version'] and _hash({k:view[k] for k in keys})==rid, 'Revision intent changed')
        if record['version']==2:require(_hash(record.get('inheritance'))==view['inheritance_hash'], 'Prepared inheritance changed')
        p, raw = self._proposal(record['path'])
        require(p == record['proposal'] and raw == view['proposal_hash'], 'Revision proposal changed')
        if current:
            _, actual = self._inspect(con, record['path'], guarded=guarded)
            require(actual == view, 'Revision context or graph stale; prepare and review again')
            require(not actual['blockers'], 'Revision blocked')
        return record

    def _reviews(self, con, rid):
        result = {}
        for row in con.execute("SELECT value FROM meta WHERE key LIKE ? ORDER BY key", ('revision-review:' + rid + ':%',)):
            receipt = json.loads(row[0]); result[receipt['kind']] = receipt
        return result

    def review(self, revision, actor, kind, report_relative):
        name(actor); require(kind in AREAS, 'Review kind must be correctness or redteam')
        raw = inside(self.w.path, report_relative).read_bytes(); body = json.loads(raw)
        require(isinstance(body, dict) and set(body) == {'operation', 'revision', 'summary', 'coverage', 'findings'} and body.get('operation') == 'revision' and body.get('revision') == revision, 'Report must bind exact revision operation')
        require(isinstance(body.get('summary'), str) and len(body['summary'].strip()) >= 80, 'Write substantive review summary')
        coverage = body.get('coverage')
        require(isinstance(coverage, dict) and set(coverage) == set(AREAS[kind]) and all(isinstance(v, str) and len(v.strip()) >= 30 for v in coverage.values()), 'Review requires all substantive coverage areas')
        findings = body.get('findings')
        require(isinstance(findings, list) and all(isinstance(f, str) and f.strip() for f in findings), 'Explicit findings list required')
        with self.w.transaction() as con:
            record = self._record(con, revision)
            require(actor != record['author'], 'Revision author cannot review')
            require(all(r['actor'] != actor for k, r in self._reviews(con, revision).items() if k != kind), 'Reviewers must be distinct')
            receipt = {'actor': actor, 'kind': kind, 'report': report_relative, 'hash': digest(raw), 'findings': findings}
            seq = con.execute('SELECT COALESCE(MAX(seq),0)+1 FROM events').fetchone()[0]
            con.execute('INSERT INTO meta VALUES (?,?)', ('revision-review:' + revision + ':' + str(seq).zfill(20), json.dumps(receipt)))
            self.w.event(con, 'revision-reviewed', {'revision': revision, **receipt})
        return {'revision': revision, 'kind': kind, 'findings': findings}

    def _require_reviews(self, con, rid):
        reviews = self._reviews(con, rid)
        for kind in AREAS:
            receipt = reviews.get(kind)
            require(receipt and not receipt['findings'], 'Missing or unresolved revision ' + kind + ' review')
            path = inside(self.w.path, receipt['report'])
            require(path.is_file() and digest(path.read_bytes()) == receipt['hash'], 'Revision review report missing or changed')
        return reviews

    def status(self, revision):
        with _connection(self.w) as con:
            record = self._record(con, revision, current=False)
            applied = _get(con, 'revision-application:' + revision)
            if applied:
                self._applied(con, revision, applied)
                return {**applied['result'], 'state': 'applied'}
            try:
                self._record(con, revision); self._require_reviews(con, revision)
                state = 'reviewed'; issue = None
            except Error as exc:
                state = 'review-required'; issue = str(exc)
            return {'revision': revision, 'state': state, 'reason': issue, 'tasks': record['preview']['new_tasks']}

    def _applied(self, con, rid, app):
        require(type(app.get('version')) is int and app['version'] in (1,2) and app.get('revision') == rid and app.get('hash') == _hash([app['result'], app['changes'], app['reviews']]), 'Revision application integrity failure')
        require(set(app['reviews']) == set(AREAS), 'Applied revision reviews missing')
        for receipt in app['reviews'].values():
            path = inside(self.w.path, receipt['report'])
            require(path.is_file() and digest(path.read_bytes()) == receipt['hash'], 'Applied revision review report missing or changed')
        for tid, data in app['changes'].items():
            row = con.execute('SELECT body FROM tasks WHERE id=?', (tid,)).fetchone()
            require(row and _definition(json.loads(row[0])) == data['body_hash'], 'Applied task definition changed')
            if 'binding' in data:
                require(_get(con, 'revision-binding-history:' + rid + ':' + tid) == data['binding'], 'Applied binding history changed')
                if data['binding']['version']==2:
                    require(_get(con,'revision-version')==2, 'Documentation provenance capability marker missing')
                    _provenance(self.w,json.loads(row[0]),data['binding'],con,())
            if 'obligation' in data:
                require(_get(con,'documentation-provenance:'+tid)==data['obligation'], 'Documentation provenance obligation changed')
            if 'reference' in data:
                require(json.loads(row[0]).get('documentation_provenance')==data['reference'], 'Documentation provenance body reference changed')
        return {**app['result'], 'already_applied': True}

    def apply(self, revision):
        with _connection(self.w) as con:
            record = self._record(con, revision, current=False)
            app = _get(con, 'revision-application:' + revision)
            if app: return self._applied(con, revision, app)
        with contextlib.ExitStack() as stack:
            for tid in sorted(record['preview']['affected_unfinished']):
                stack.enter_context(verification.guard(self.w, tid, acceptance=True))
            stack.enter_context(self.w.claim_guard())
            with self.w.transaction() as con:
                app = _get(con, 'revision-application:' + revision)
                if app: return self._applied(con, revision, app)
                record = self._record(con, revision, guarded=True)
                reviews = self._require_reviews(con, revision)
                p = record['proposal']; changes = {}
                marker=2 if p['version']==2 or _get(con,'revision-version')==2 else 1
                con.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',('revision-version',json.dumps(marker)))
                for tid in p['supersede']:
                    con.execute("UPDATE tasks SET status='superseded' WHERE id=?", (tid,))
                    body = con.execute('SELECT body FROM tasks WHERE id=?', (tid,)).fetchone()[0]
                    changes[tid] = {'body_hash': _definition(json.loads(body))}
                previous = getattr(self.w, '_revision_connection', None)
                self.w._revision_connection = con
                self.w._revision_applying = True
                try:
                    for task in p['tasks']:
                        body = {**task, 'inputs': self.w.task_inputs(task), 'specialist_bindings': self.w.specialist_bindings(task) if task.get('stage', 'ready') == 'ready' else {}}
                        if task['id'] in record.get('inheritance',{}):
                            body['documentation_baseline']=record['inheritance'][task['id']]['baseline']
                            provenance={k:v for k,v in record['inheritance'][task['id']].items() if k!='current_docs'}
                            body['documentation_provenance']={'version':1,'origin':revision,'hash':_hash({**provenance,'origin':revision})}
                        text = json.dumps(body)
                        con.execute('INSERT INTO tasks(id,body,status) VALUES (?,?,?)', (task['id'], text, task.get('stage', 'ready')))
                        changes[task['id']] = {'body_hash': _definition(body)}
                    binding_edges = {e['consumer']: e['to'] for e in p['rebindings']}
                    for tid in record.get('inheritance',{}):
                        task=next(t for t in p['tasks'] if t['id']==tid)
                        binding_edges[tid]=task.get('depends_on',[])
                    for tid in record['preview']['affected_unfinished']:
                        if tid not in p['supersede'] and tid not in binding_edges:
                            t = json.loads(con.execute('SELECT body FROM tasks WHERE id=?', (tid,)).fetchone()[0])
                            binding_edges[tid] = dependencies(self.w, t, con)
                    for tid, deps in binding_edges.items():
                        text = con.execute('SELECT body FROM tasks WHERE id=?', (tid,)).fetchone()[0]; task = json.loads(text)
                        prior=_get(con,'revision-binding:'+tid)
                        value = {'version': 1, 'revision': revision, 'definition': _definition(task), 'dependencies': deps, 'inputs': '0' * 64}
                        if tid in record.get('inheritance',{}):
                            provenance={k:v for k,v in record['inheritance'][tid].items() if k!='current_docs'}
                            value.update(version=2,provenance={**provenance,'origin':revision})
                        elif prior and prior.get('version')==2:
                            value.update(version=2,provenance=prior['provenance'])
                        key = 'revision-binding:' + tid; history = 'revision-binding-history:' + revision + ':' + tid
                        for target in (key, history): con.execute('INSERT OR REPLACE INTO meta VALUES (?,?)', (target, json.dumps(value)))
                    for tid in binding_edges:
                        task = json.loads(con.execute('SELECT body FROM tasks WHERE id=?', (tid,)).fetchone()[0])
                        value = _get(con, 'revision-binding:' + tid); value['inputs'] = self.w.task_inputs(task)
                        if tid in record.get('inheritance',{}):
                            # Retain a salted expected-input witness even if both
                            # live provenance pointers are later lost/corrupted.
                            task['inputs']=value['inputs']
                            con.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(task),tid))
                        for target in ('revision-binding:' + tid, 'revision-binding-history:' + revision + ':' + tid):
                            con.execute('UPDATE meta SET value=? WHERE key=?', (json.dumps(value), target))
                        changes[tid] = {'body_hash': _definition(task), 'binding': value}
                        if tid in record.get('inheritance',{}):
                            obligation={'version':1,'origin':revision,'definition':_definition(task)}
                            con.execute('INSERT INTO meta VALUES (?,?)',('documentation-provenance:'+tid,json.dumps(obligation)))
                            changes[tid]['obligation']=obligation
                            changes[tid]['reference']=task['documentation_provenance']
                finally:
                    self.w._revision_connection = previous
                    self.w._revision_applying = False
                result = {'revision': revision, 'superseded': p['supersede'], 'imported': [t['id'] for t in p['tasks']], 'rebound': [e['consumer'] for e in p['rebindings']]}
                app = {'version': p['version'], 'revision': revision, 'result': result, 'changes': changes, 'reviews': reviews, 'hash': _hash([result, changes, reviews])}
                con.execute('INSERT INTO meta VALUES (?,?)', ('revision-application:' + revision, json.dumps(app)))
                self.w.event(con, 'revision-applied', result)
        return result
