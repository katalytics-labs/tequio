"""Copy test source without copying a controller or its nested temporary roots.

Keep entire payload directories, including unexpected entries: installer and bundle
regressions must still detect additions. This trusted local fixture helper is not
a product export or an authorization/security boundary for concurrent host writes.
"""
from pathlib import Path
import shutil
import stat


DIRECTORIES = ('src', 'skills', 'roles', 'templates', 'profiles', 'tools', 'bin')
FILES = ('LICENSE', 'bundle.json')


def copy_source(source, destination):
    source, destination = Path(source), Path(destination)
    if source.is_symlink() or not source.is_dir():
        raise ValueError('Source fixture must be a regular directory')
    source = source.resolve()
    destination = destination.resolve()
    if destination == source or any(destination.is_relative_to(source / p) for p in DIRECTORIES):
        raise ValueError('Destination overlaps selected source entries')
    # Validate before creating a destination. Never follow links or special files.
    selected = []
    for relative in DIRECTORIES + FILES:
        entry = source / relative
        mode = entry.lstat().st_mode
        expected = stat.S_ISDIR(mode) if relative in DIRECTORIES else stat.S_ISREG(mode)
        if not expected:
            raise ValueError('Invalid source fixture entry')
        candidates = [entry] + (list(entry.rglob('*')) if entry.is_dir() else [])
        for candidate in candidates:
            mode = candidate.lstat().st_mode
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise ValueError('Links and special files are not source fixture entries')
        selected.append(entry)
    destination.mkdir(parents=True, exist_ok=False)
    for entry in selected:
        target = destination / entry.name
        if entry.is_dir():
            shutil.copytree(entry, target, ignore=shutil.ignore_patterns('__pycache__'))
        else:
            shutil.copy2(entry, target)
    return destination
