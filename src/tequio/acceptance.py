"""Prospective clause evidence: structure and byte integrity, never semantic truth."""
import hashlib
import json
import os
from pathlib import Path
import stat

FORMS = frozenset(('executed', 'observed', 'inspected'))
REPORT_LIMIT = 262144
FILE_LIMIT = 67108864
RECEIPT_LIMIT = 8 * 16777216 + 1048576


def _require(value, message='Acceptance evidence invalid'):
    from .core import require
    require(value, message)


def enabled(task):
    return 'acceptance_evidence' in task


def validate(task):
    if not enabled(task):
        return
    p = task['acceptance_evidence']
    _require(isinstance(p, dict) and set(p) == {'version', 'permits'})
    _require(type(p['version']) is int and p['version'] == 1)
    rows = p['permits']
    clauses = task.get('acceptance')
    _require(isinstance(clauses, list) and isinstance(rows, list) and len(rows) == len(clauses) and rows)
    for forms in rows:
        _require(isinstance(forms, list) and forms and all(isinstance(x, str) and x in FORMS for x in forms))
        _require(len(set(forms)) == len(forms))


def counts(tasks):
    return {'enhanced': sum(enabled(t) for t in tasks), 'legacy': sum(not enabled(t) for t in tasks)}


def _pairs(items):
    result = {}
    for key, value in items:
        _require(key not in result, 'Acceptance JSON has duplicate keys')
        result[key] = value
    return result


def decode(raw):
    from .core import Error
    try:
        return json.loads(raw, object_pairs_hook=_pairs)
    except (ValueError, UnicodeError, RecursionError):
        raise Error('Acceptance JSON invalid') from None


def text(value, minimum=1):
    if not isinstance(value, str) or '\x00' in value:
        return False
    try:
        value.encode('utf-8')
    except UnicodeError:
        return False
    return len(value.strip()) >= minimum


def _relative(value):
    _require(text(value) and not Path(value).is_absolute())
    parts = Path(value).parts
    _require(parts and value == '/'.join(parts) and all(p not in ('.', '..') for p in parts))
    return parts


def read(root, relative, limit, *, content=True):
    """Open each path component relative to an already-open directory, no symlinks."""
    from .core import Error
    parts = _relative(relative)
    descriptors = []
    try:
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        descriptors.append(fd)
        for part in parts[:-1]:
            fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            descriptors.append(fd)
        final = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        descriptors.append(final)
        info = os.fstat(final)
        _require(stat.S_ISREG(info.st_mode), 'Acceptance evidence must be a regular file')
        _require(info.st_size <= limit, 'Acceptance evidence size limit exceeded')
        h = hashlib.sha256(); chunks = []; total = 0
        while True:
            chunk = os.read(final, min(65536, limit - total + 1))
            if not chunk:
                break
            total += len(chunk)
            _require(total <= limit, 'Acceptance evidence size limit exceeded')
            h.update(chunk)
            if content:
                chunks.append(chunk)
        after = os.fstat(final)
        _require((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) ==
                 (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns),
                 'Acceptance evidence changed while reading')
        return b''.join(chunks) if content else None, h.hexdigest(), total
    except FileNotFoundError:
        raise Error('Acceptance evidence missing') from None
    except OSError:
        raise Error('Acceptance evidence unavailable or unsafe') from None
    finally:
        for fd in reversed(descriptors):
            os.close(fd)


def definition(task):
    from .freshness import RUNTIME_FIELDS
    return hashlib.sha256(json.dumps({k: v for k, v in task.items() if k not in RUNTIME_FIELDS},
                                    sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def report_bytes(w, relative):
    parts = _relative(relative)
    _require(parts[0] == 'reviews' and len(parts) > 1, 'Acceptance report must be under reviews')
    raw, sha, _ = read(w.path, relative, REPORT_LIMIT)
    return raw, sha


def assess(w, task, row, kind, relative, *, cache=None):
    """Validate one report and return its exact-byte binding and authoritative findings."""
    validate(task)
    raw, sha = report_bytes(w, relative)
    body = decode(raw)
    keys = {'version', 'task', 'checks_hash', 'docs_hash', 'summary', 'findings'}
    if kind == 'correctness':
        keys.add('decisions')
    if kind == 'security' and task.get('kind') == 'release':
        keys.update(('candidate_paths', 'coverage', 'gaps'))
    _require(isinstance(body, dict) and set(body) == keys, 'Acceptance review shape invalid')
    _require(type(body['version']) is int and body['version'] == 1 and body['task'] == task['id'], 'Acceptance review identity invalid')
    _require(text(body['summary'], 60), 'Acceptance review summary required')
    findings = body['findings']
    _require(isinstance(findings, list) and all(text(x) for x in findings), 'Acceptance findings invalid')
    checks_ref = json.loads(row['checks'])
    docs_ref = task.get('documentation_receipt')
    _require(isinstance(docs_ref, dict), 'Acceptance documentation missing')
    _require(body['checks_hash'] == checks_ref['hash'] and body['docs_hash'] == docs_ref['hash'], 'Acceptance receipt binding stale')
    # Enhanced legacy-capture reads also have a hard envelope cap.
    check_raw, check_hash, _ = read(w.path, checks_ref['path'], RECEIPT_LIMIT)
    _require(check_hash == checks_ref['hash'], 'Acceptance checks altered')
    checks = decode(check_raw)
    from .reporting import validate_check_receipt
    validate_check_receipt(checks, task)
    _require(checks.get('task') == task['id'] and checks.get('passed') is True and checks.get('stable') is True, 'Acceptance checks invalid')
    _require(isinstance(checks.get('results'), list) and len(checks['results']) == len(task['checks']) and all(isinstance(r, dict) and type(r.get('exit_code')) is int and r['exit_code'] == 0 for r in checks['results']), 'Acceptance check results invalid')
    doc_raw, doc_hash, _ = read(w.path, docs_ref['path'], RECEIPT_LIMIT)
    _require(doc_hash == docs_ref['hash'], 'Acceptance documentation altered')
    docs = decode(doc_raw)
    _require(docs.get('task') == task['id'] and docs.get('snapshot') == checks.get('snapshot')
             and docs.get('inputs') == checks.get('inputs'), 'Acceptance documentation binding stale')
    doc_report_raw, doc_report_hash, _ = read(w.path, docs['report'], RECEIPT_LIMIT)
    _require(doc_report_hash == docs['report_hash'], 'Acceptance documentation report altered')
    if kind == 'security' and task.get('kind') == 'release':
        from .security import release_report_data
        release_report_data(w, task, body)
        _require(all(g in findings for g in body['gaps']), 'Acceptance release gaps must be findings')
    if kind == 'correctness':
        _require(isinstance(body['decisions'], list), 'Acceptance decisions invalid')
    files = {}; total = 0; rows = []
    cache = cache if cache is not None else {}
    for decision in body.get('decisions', []):
        _require(isinstance(decision, dict) and set(decision) == {'clause', 'disposition', 'observation', 'evidence'}, 'Acceptance decision shape invalid')
        n = decision['clause']; state = decision['disposition']
        _require(type(n) is int and 1 <= n <= len(task['acceptance']), 'Acceptance clause invalid')
        _require(state in ('supported', 'partial', 'missing-proof', 'contradicted') and text(decision['observation']), 'Acceptance disposition invalid')
        evidence = decision['evidence']
        _require(isinstance(evidence, list), 'Acceptance evidence list invalid')
        _require(state == 'missing-proof' or evidence, 'Acceptance observation reference required')
        forms = []; indexes = []
        for e in evidence:
            _require(isinstance(e, dict) and isinstance(e.get('form'), str) and e['form'] in FORMS)
            form = e['form']; forms.append(form)
            if form == 'executed':
                _require(set(e) == {'form', 'check', 'stream', 'witness', 'assertion'})
                i = e['check']
                _require(type(i) is int and 1 <= i <= len(checks['results']), 'Acceptance check ordinal invalid')
                result = checks['results'][i-1]
                _require(result.get('exit_code') == 0 and result.get('launched', True) is True, 'Acceptance check not executed')
                _require(e['stream'] in ('stdout', 'stderr') and text(e['witness']) and len(e['witness'].encode()) <= 512 and text(e['assertion']), 'Acceptance execution witness invalid')
                _require(e['witness'] in result.get(e['stream'], ''), 'Acceptance execution witness missing')
                indexes.append(i)
            else:
                _require(set(e) == {'form', 'path', 'sha256', 'locator'} and text(e['locator']))
                parts = _relative(e['path'])
                if form == 'observed':
                    _require(len(parts) >= 3 and parts[:2] == ('evidence', 'observations'), 'Acceptance observation location invalid')
                    root = w.path
                else:
                    _require(not any(part in ('.git', '.agents', '.tequio') for part in parts), 'Acceptance inspected path reserved')
                    _require(any(Path(e['path']).is_relative_to(Path(p)) for p in task.get('reads', []) + task['writes']), 'Acceptance inspection outside declared resources')
                    root = w.project
                key = (str(root), e['path'])
                if key not in files:
                    if key not in cache:
                        cache[key] = read(root, e['path'], FILE_LIMIT, content=False)[1:]
                    actual, size = cache[key]
                    total += size
                    _require(total <= FILE_LIMIT, 'Acceptance evidence size limit exceeded')
                    files[key] = actual
                _require(files[key] == e['sha256'], 'Acceptance evidence altered')
        if state == 'supported':
            _require(any(f in task['acceptance_evidence']['permits'][n-1] for f in forms), 'Acceptance evidence form insufficient')
        rows.append({'clause': n, 'status': state, 'forms': sorted(set(forms)), 'checks': sorted(set(indexes))})
    if kind == 'correctness':
        _require(isinstance(body['decisions'], list) and sorted(x['clause'] for x in rows) == list(range(1, len(task['acceptance'])+1)), 'Acceptance decisions must cover every clause once')
    binding = {'version': 1, 'definition': definition(task), 'inputs': checks['inputs'], 'snapshot': checks['snapshot'],
               'checks_hash': checks_ref['hash'], 'docs_hash': docs_ref['hash'], 'report_hash': sha,
               'files': sorted([{'root': 'workspace' if root == str(w.path) else 'project', 'path': path, 'hash': value} for (root, path), value in files.items()], key=lambda x: (x['root'], x['path'])),
               'clauses': sorted(rows, key=lambda x: x['clause'])}
    return binding, findings


def check(w, task, row, *, historical=False, close=False, cache=None):
    """Revalidate recorded approval without rewriting completed history."""
    if not enabled(task):
        return {'state': 'legacy-unassessed'}
    validate(task)
    cache = cache if cache is not None else {}
    reviews = json.loads(row['reviews'] or '{}')
    _require(isinstance(reviews, dict), 'Acceptance reviews invalid')
    from .security import required_reviews
    for kind in required_reviews(task):
        _require(kind in reviews, 'Acceptance review missing')
        review = reviews[kind]
        binding, findings = assess(w, task, row, kind, review['report'], cache=cache)
        _require(binding == review.get('acceptance') and binding['report_hash'] == review.get('hash'), 'Acceptance binding stale')
        _require(findings == review['findings'], 'Acceptance findings changed')
        _require(review.get('documentation_hash') == binding['docs_hash'] and review.get('snapshot') == binding['snapshot'], 'Acceptance review metadata stale')
        if historical:
            _require(binding['snapshot'] == task.get('result_snapshot'), 'Acceptance completed candidate changed')
        else:
            _require(binding['inputs'] == w.task_inputs(task) and binding['snapshot'] == w.task_snapshot(task), 'Acceptance candidate stale')
        open_rows = any(c['status'] != 'supported' for c in binding['clauses'])
        if close:
            _require(not findings and not open_rows, 'Acceptance clauses or findings unresolved')
    return {'state': 'open' if any(reviews[k]['findings'] or any(c['status'] != 'supported' for c in reviews[k]['acceptance']['clauses']) for k in required_reviews(task)) else 'supported',
            'clauses': reviews['correctness']['acceptance']['clauses']}


def state(w, task, row, *, historical=False):
    from .core import Error
    try:
        result = check(w, task, row, historical=historical)
        clauses = result.get('clauses', [])
        result['clauses'] = [{**c, 'permits': task['acceptance_evidence']['permits'][c['clause']-1]} for c in clauses[:20]] if enabled(task) else []
        result['total'] = len(clauses); result['omitted'] = max(0, len(clauses)-20)
        return result
    except (Error, OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError) as exc:
        message = str(exc) if isinstance(exc, Error) else ''
        category = 'missing' if 'missing' in message else 'stale' if any(x in message for x in ('stale', 'altered', 'changed')) else 'invalid'
        return {'state': category, 'clauses': [], 'total': len(task.get('acceptance', [])), 'omitted': 0}
