"""Behavioral source-copy fixtures; no product/installer imports or fake reviews."""
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

from source_copy_fixture import copy_source, DIRECTORIES, FILES


class SourceCopySafety(unittest.TestCase):
    def setUp(self):
        base = Path(__file__).resolve().parents[1] / '.tequio/tmp/fixture-copy'
        base.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'workspace'
        self.root.mkdir()
        for name in DIRECTORIES:
            (self.root / name).mkdir()
            (self.root / name / 'entry.txt').write_text('Synthetic source bytes\n')
        for name in FILES:
            (self.root / name).write_text('Synthetic inventory bytes\n')

    def test_nested_private_destination_preserves_full_source_entries(self):
        for private in ('.tequio', '.git', '.agents', 'unrelated'):
            folder = self.root / private
            folder.mkdir()
            (folder / 'private.txt').write_text('Synthetic private sentinel\n')
        script = self.root / 'tools/build_bundle.py'
        script.write_text('Synthetic executable bytes\n')
        script.chmod(0o755)
        launcher = self.root / 'bin/tequio'
        launcher.write_text('Synthetic source launcher\n')
        launcher.chmod(0o750)
        extra = self.root / 'skills/unexpected'
        extra.mkdir()
        (extra / 'SKILL.md').write_text('Unexpected synthetic payload\n')
        destination = self.root / '.tequio/tmp/copy'
        copied = copy_source(self.root, destination)
        self.assertEqual(copied, destination)
        self.assertEqual({p.name for p in copied.iterdir()}, set(DIRECTORIES + FILES))
        self.assertEqual((copied / 'tools/build_bundle.py').read_bytes(), script.read_bytes())
        self.assertEqual((copied / 'tools/build_bundle.py').stat().st_mode & 0o777, 0o755)
        self.assertEqual((copied / 'bin/tequio').read_bytes(), launcher.read_bytes())
        self.assertEqual((copied / 'bin/tequio').stat().st_mode & 0o777, 0o750)
        self.assertEqual((copied / 'skills/unexpected/SKILL.md').read_bytes(),
                         (extra / 'SKILL.md').read_bytes())
        self.assertFalse(any(p.name == 'private.txt' for p in copied.rglob('*')))
        print('source-copy: nested controller destination excludes private trees; full payload additions, bytes and modes preserved')

    def test_links_special_files_overlap_and_missing_inputs_refuse(self):
        target = self.root / '.tequio/tmp/copy'
        link = self.root / 'src/link'
        link.symlink_to(self.root / 'LICENSE')
        with self.assertRaises(ValueError):
            copy_source(self.root, target)
        self.assertFalse(target.exists())
        link.unlink()
        pipe = self.root / 'src/pipe'
        os.mkfifo(pipe)
        with self.assertRaises(ValueError):
            copy_source(self.root, target)
        self.assertFalse(target.exists())
        pipe.unlink()
        with self.assertRaises(ValueError):
            copy_source(self.root, self.root / 'src/copy')
        self.assertFalse((self.root / 'src/copy').exists())
        (self.root / 'LICENSE').unlink()
        with self.assertRaises(FileNotFoundError):
            copy_source(self.root, target)
        self.assertFalse(target.exists())
        print('source-copy: links, special files, selected-tree overlap and missing source refuse before destination creation')

    def test_copy_failure_propagates(self):
        with patch('source_copy_fixture.shutil.copytree', side_effect=OSError('Synthetic copy failure')):
            with self.assertRaises(OSError):
                copy_source(self.root, self.root / '.tequio/tmp/copy')
        print('source-copy: actual copy failure propagates instead of reporting success')
