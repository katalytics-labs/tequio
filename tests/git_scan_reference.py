"""Synthetic policy example only; not an installed hook or a credential detector."""
import codecs
import hashlib
import json
import re
from pathlib import Path, PurePosixPath
import time

from git_objects import BatchObjects
from public_inventory import git as bounded_git, git_result as bounded_git_result

POLICY = 'docs/policy.json'
MARKERS = (b'FAKE_CREDENTIAL=', b'FAKE_OTHER=')


class Refusal(ValueError):
    pass


def facts(chunks):
    digest = hashlib.sha256()
    decoder = codecs.getincrementaldecoder('utf-8')()
    valid, binary, tail, offset = True, False, b'', 0
    found = [set() for _ in MARKERS]
    for chunk in chunks:
        digest.update(chunk)
        binary |= b'\0' in chunk
        if valid:
            try:
                decoder.decode(chunk)
            except UnicodeError:
                valid = False
        data = tail + chunk
        for index, marker in enumerate(MARKERS):
            at = data.find(marker)
            while at >= 0:
                found[index].add((offset-len(tail)+at, offset-len(tail)+at+len(marker)))
                if len(found[index]) > 10000:
                    raise Refusal('Content analysis incomplete: match-count limit.')
                at = data.find(marker, at+1)
        tail = data[-(max(map(len, MARKERS))-1):]
        offset += len(chunk)
    if valid:
        try:
            decoder.decode(b'', final=True)
        except UnicodeError:
            valid = False
    return digest.hexdigest(), valid, binary, tuple(tuple(sorted(x)) for x in found)


def scan(root, updates, *, optimized=True, remote_check=lambda: False,
         public=False, progress=None, max_commits=1000, max_files=100000,
         reader_options=None, max_cache_bytes=268435456):
    """Compare explicit synthetic policies; all final decisions are commit/path local.

    Ref policy file: allow={path:sha256}, private=[exact paths], exceptions={path:
    [[start,end]]}, encoding='utf8'|'bytes', binary=bool, rule='one'|'two'.
    Public mode never uses private exceptions. No persistent cache is accepted.
    """
    root = Path(root).resolve()
    started = time.monotonic()
    stats = dict(commits_total=0, commits_done=0, blobs_read=0, blobs_scanned=0,
                 bytes_scanned=0, cache_reuses=0, git_processes=0, cache_entries=0)
    last = [0]
    def emit(force=False):
        now = time.monotonic()
        if progress and (force or now-last[0] >= .25):
            last[0] = now
            progress({**stats, 'elapsed_seconds': round(now-started, 3)})
    def git(*args):
        stats['git_processes'] += 1
        try:
            return bounded_git(root, *args)
        except ValueError as exc:
            raise Refusal('Git verification incomplete; inspect object availability and limits.') from exc
    commits = set()
    # Remote approval/visibility is deliberately a fresh caller obligation.
    for old, new in updates:
        if not remote_check():
            raise Refusal('Destination authorization or current visibility refused.')
        if not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', new) or not re.fullmatch(r'[0-9a-f]{'+str(len(new))+'}', old):
            raise Refusal('Exact update object identities required.')
        if not new.strip('0'):
            raise Refusal('Deletion refused by synthetic policy.')
        if git('rev-parse','--verify',new+'^{commit}').strip() != new.encode():
            raise Refusal('Only direct commit updates are supported by synthetic policy.')
        if old.strip('0'):
            if git('rev-parse','--verify',old+'^{commit}').strip() != old.encode():
                raise Refusal('Only direct commit updates are supported by synthetic policy.')
            stats['git_processes'] += 1
            try:
                code, _ = bounded_git_result(root, 'merge-base', '--is-ancestor', old, new)
            except ValueError as exc:
                raise Refusal('Ancestry verification incomplete; inspect limits and object availability.') from exc
            if code == 1:
                raise Refusal('Non-fast-forward update refused.')
            if code != 0:
                raise Refusal('Ancestry verification incomplete; inspect object availability.')
            outgoing = git('rev-list', new, '^'+old)
        else:
            outgoing = git('rev-list', new)
        commits.update(outgoing.decode('ascii').split())
        if len(commits) > max_commits:
            raise Refusal('History incomplete: commit limit; inspect limits and retry explicitly.')
    stats['commits_total'] = len(commits)
    policies, memo = {}, {}
    cache_bytes = 0
    opts = dict(reader_options or {})
    opts['progress'] = lambda unused: emit()
    stats['git_processes'] += 1
    with BatchObjects(root, **opts) as objects:
        emit(True)
        for commit in sorted(commits):
            # Commit text must never inherit a tree/content acceptance decision.
            metadata = objects.read(commit, 'commit')
            if any(marker in metadata for marker in MARKERS):
                raise Refusal('Commit metadata policy refused.')
            entries = []
            for record in git('ls-tree', '-rz', '--full-tree', commit).split(b'\0'):
                if not record:
                    continue
                meta, name = record.split(b'\t', 1)
                mode, kind, oid = meta.decode('ascii').split()
                path = name.decode('utf-8')
                if mode not in ('100644','100755') or kind != 'blob':
                    raise Refusal('Mode policy refused.')
                if not path or '..' in PurePosixPath(path).parts or path.startswith('/'):
                    raise Refusal('Path policy refused.')
                entries.append((path, oid))
            if len(entries) > max_files:
                raise Refusal('Tree incomplete: file limit; inspect limits and retry explicitly.')
            policy_oid = next((oid for path,oid in entries if path == POLICY), None)
            if policy_oid is None:
                raise Refusal('Commit-local policy missing.')
            if policy_oid not in policies or not optimized:
                raw = objects.read(policy_oid)
                if len(raw) > 1048576:
                    raise Refusal('Policy size limit exceeded.')
                if optimized:
                    cache_bytes += len(raw)*8
                    if cache_bytes > max_cache_bytes:
                        raise Refusal('Content analysis incomplete: cache limit; retry explicitly with reviewed limits.')
                if not optimized:
                    policies.clear()
                policies[policy_oid] = json.loads(raw)
            policy = policies[policy_oid]
            required = {'allow','private','exceptions','encoding','binary','rule'}
            if set(policy) != required or policy['encoding'] not in ('utf8','bytes') or policy['rule'] not in ('one','two'):
                raise Refusal('Unsupported synthetic policy.')
            actual = {path for path,_ in entries if path != POLICY}
            if actual != set(policy['allow']):
                raise Refusal('Reviewed inventory differs.')
            for path, oid in entries:
                if path == POLICY:
                    continue
                if optimized and oid in memo:
                    value = memo[oid]
                    stats['cache_reuses'] += 1
                else:
                    before = objects.bytes
                    value = facts(objects.chunks(oid))
                    stats['blobs_read'] += 1
                    stats['blobs_scanned'] += 1
                    stats['bytes_scanned'] += objects.bytes-before
                    if optimized:
                        cache_bytes += 512 + sum(len(spans)*256 for spans in value[3])
                        if cache_bytes > max_cache_bytes:
                            raise Refusal('Content analysis incomplete: cache limit; retry explicitly with reviewed limits.')
                        memo[oid] = value
                        stats['cache_entries'] = len(memo)
                digest, valid, binary, matches = value
                private = path in policy['private']
                if path.startswith('restricted/') or (public and private):
                    raise Refusal('Path classification refused.')
                if digest != policy['allow'][path]:
                    raise Refusal('Inventory digest refused.')
                if (policy['encoding']=='utf8' and not valid) or (binary and not policy['binary']):
                    raise Refusal('Encoding policy refused.')
                allowed = {tuple(span) for span in policy['exceptions'].get(path, [])} if private and not public else set()
                selected = matches[:1] if policy['rule']=='one' else matches
                if any(span not in allowed for spans in selected for span in spans):
                    raise Refusal('Content policy refused.')
                emit()
            stats['commits_done'] += 1
        stats['object_bytes_read'] = objects.bytes
        stats['objects_read'] = objects.objects
        emit(True)
    stats['elapsed_seconds'] = time.monotonic()-started
    return stats
