#!/usr/bin/env python3
"""Read a source-only candidate inventory from an exact commit; create no export."""
import argparse
import base64
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import time

from git_objects import BatchObjects
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from tequio.capture import CaptureBudget
from tequio.core import Error

ROOT_FILES = frozenset(('.gitignore', 'README.md', 'CONTRIBUTING.md', 'LICENSE', 'bundle.json'))
OPTIONAL_FILES = frozenset(('.github/workflows/qualification.yml',))
ROOT_DIRS = frozenset(('bin', 'docs', 'examples', 'profiles', 'roles', 'skills', 'src', 'templates', 'tests', 'tools'))
PRIVATE_PARTS = frozenset(('.git', '.tequio', '.agents', '.codex', '__pycache__', '.venv',
                           'node_modules', 'notes', 'journal', 'reviews', 'sessions', 'rollouts', 'archive'))
PRIVATE_SUFFIXES = frozenset(('.pyc', '.pyo', '.jsonl', '.sqlite', '.sqlite3', '.db', '.log', '.key', '.pem'))


def git_result(root, *args):
    try:
        result = CaptureBudget(16777216).run_check(
            ['git', '-C', str(root), *args], root, 120, 0, lambda process: None)
    except (Error, OSError) as exc:
        raise ValueError('Git read incomplete; inspect object availability and limits.') from exc
    if result['exit_code'] is None or result['exit_code'] < 0 or not result['capture']['complete']:
        raise ValueError('Git read incomplete; inspect object availability and limits.')
    return result['exit_code'], base64.b64decode(result['capture']['stdout_base64'])


def git(root, *args):
    code, output = git_result(root, *args)
    if code != 0:
        raise ValueError('Git read incomplete; inspect object availability and limits.')
    return output



def inventory(project, commit, *, progress=None):
    root = Path(project).resolve()
    if not re.fullmatch(r'(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})', commit):
        raise ValueError('Specify the exact full commit SHA, not HEAD, a branch, tag or abbreviated hash.')
    commit = commit.lower()
    top = git(root, 'rev-parse', '--show-toplevel').decode().rstrip('\n')
    if Path(top).resolve() != root:
        raise ValueError('Requested source directory is not the Git checkout root.')
    if git(root, 'cat-file', '-t', commit).strip() != b'commit':
        raise ValueError('The specified object must be a commit, not a tag or tree.')
    files, omitted = {}, []
    hashes = {}
    started = time.monotonic()
    with BatchObjects(root, progress=progress) as objects:
        entries = git(root, 'ls-tree', '-rz', '--full-tree', commit).split(b'\0')
        if progress:
            progress({'commits_total': 1, 'commits_completed': 0, 'files_total': len(entries)-1})
        for item in entries:
            if not item:
                continue
            meta, raw_path = item.split(b'\t', 1)
            mode, kind, sha = meta.decode().split()
            path = raw_path.decode('utf-8')
            parts = PurePosixPath(path).parts
            if path == 'AGENTS.md':
                omitted.append(path)  # Private development instructions, not product/runtime content.
                continue
            if (not parts or PurePosixPath(path).is_absolute() or '..' in parts
                    or any(ord(c) < 32 for c in path)):
                raise ValueError('Invalid source path in commit inventory.')
            if (PRIVATE_PARTS.intersection(parts) or PurePosixPath(path).suffix.lower() in PRIVATE_SUFFIXES
                    or any(part.startswith('.env') and part != '.env.example' for part in parts)
                    or PurePosixPath(path).name in ('AGENTS.md', 'auth.json', 'config.toml', '.DS_Store')):
                raise ValueError('Private/generated or development-only path requires explicit review: ' + path)
            if path not in ROOT_FILES | OPTIONAL_FILES and not (len(parts) > 1 and parts[0] in ROOT_DIRS):
                raise ValueError('Undeclared public source path requires explicit review: ' + path)
            if mode not in ('100644', '100755') or kind != 'blob':
                raise ValueError('Only regular source files may enter the candidate: ' + path)
            if sha not in hashes:
                hashes[sha] = objects.sha256(sha)
            files[path] = {'mode': mode, 'sha256': hashes[sha]}
            if progress:
                progress({**{'files_checked': len(files), 'unique_blobs': len(hashes),
                             'cache_reuses': len(files)-len(hashes)},
                          'elapsed_seconds': round(time.monotonic()-started, 3)})
    missing = sorted(ROOT_FILES - files.keys())
    if missing:
        raise ValueError('Required product root files are missing: ' + ', '.join(missing))
    if progress:
        progress({'complete': True, 'commits_total': 1, 'commits_completed': 1,
                  'files_checked': len(files), 'unique_blobs': len(hashes),
                  'cache_reuses': len(files)-len(hashes),
                  'elapsed_seconds': round(time.monotonic()-started, 3)})
    return {'schema_version': 1, 'source_commit': commit, 'files': files,
            'omitted_development_files': omitted, 'creates_export': False,
            'limits': 'Inventory only: content/privacy review and owner authorization remain required. No Git history or author metadata is exported.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--commit', required=True)
    parser.add_argument('--progress', action='store_true', help='Safe counters on stderr; stdout JSON unchanged')
    args = parser.parse_args()
    last_report = [0]
    def progress(data):
        now = time.monotonic()
        if data.get('complete') or now-last_report[0] >= .25:
            print(json.dumps(data), file=sys.stderr, flush=True)
            last_report[0] = now
    try:
        result = inventory(args.project, args.commit, progress=progress if args.progress else None)
    except (OSError, ValueError, UnicodeError) as exc:
        print(json.dumps({'error': str(exc), 'creates_export': False}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
