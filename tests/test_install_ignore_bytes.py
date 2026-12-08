"""Installer ownership preserves opaque owner bytes and ordinary Git precedence."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from tequio.core import Error
from tequio.install import MARK_END, MARK_START, install, uninstall

ROOT = Path(__file__).resolve().parents[1]
BEGIN, END = MARK_START.encode('ascii'), MARK_END.encode('ascii')


class InstallIgnoreBytes(unittest.TestCase):
    def project(self, git=False):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        (root / 'owner-file').write_bytes(b'Preserve owner content\x00\xff')
        (root / 'owner-file').chmod(0o600)
        if git:
            p = subprocess.run(['git', 'init', '-q', str(root)], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
        return root

    def image(self, root):
        result = {}
        for p in sorted(root.rglob('*')):
            key = str(p.relative_to(root))
            if p.is_symlink():
                result[key] = ('link', os.readlink(p), p.lstat().st_mode & 0o777)
            elif p.is_dir():
                result[key] = ('directory', p.stat().st_mode & 0o777)
            else:
                result[key] = ('file', p.read_bytes(), p.stat().st_mode & 0o777)
        return result

    def ignored(self, root, path):
        p = subprocess.run(['git', '-C', str(root), 'check-ignore', '--no-index', '-q', '--', path],
                           capture_output=True, text=True)
        self.assertIn(p.returncode, (0, 1), p.stderr)
        return p.returncode == 0

    def test_first_install_preserves_complete_owner_prefix_and_is_idempotent(self):
        cases = (None, b'', b'build/\n', b'# local\r\nbuild/\r\n',
                 b'# mixed\r\ncache/\n\n\r\n', b'artifact\\ \n', b'artifact\\ ',
                 b'# opaque\xff\xfe\r\ntrailing  \n\n', b'owner-rule', b'owner-cr\r')
        for owner in cases:
            with self.subTest(owner=owner):
                root = self.project()
                path = root / '.gitignore'
                if owner is not None:
                    path.write_bytes(owner)
                    path.chmod(0o640)
                install(ROOT, root)
                actual = path.read_bytes()
                prefix = owner or b''
                if prefix and not prefix.endswith(b'\n'):
                    prefix += b'\n'
                self.assertEqual(actual[:len(prefix)], prefix)
                block = actual[len(prefix):]
                self.assertTrue(block.startswith(BEGIN + b'\n'))
                self.assertTrue(block.endswith(END + b'\n'))
                self.assertNotIn(b'\r', block)
                self.assertEqual(actual.count(BEGIN), 1)
                self.assertEqual(actual.count(END), 1)
                if owner is not None:
                    self.assertEqual(path.stat().st_mode & 0o777, 0o640)
                install(ROOT, root)
                self.assertEqual(path.read_bytes(), actual)

    def test_real_git_retains_escaped_trailing_space_rule_including_eof(self):
        for ending in (b'\n', b''):
            with self.subTest(ending=ending):
                root = self.project(git=True)
                owner = b'artifact\\ ' + ending
                path = root / '.gitignore'
                path.write_bytes(owner)
                (root / 'artifact ').write_text('Synthetic owner artifact')
                self.assertTrue(self.ignored(root, 'artifact '))
                install(ROOT, root)
                self.assertTrue(path.read_bytes().startswith(owner))
                self.assertTrue(self.ignored(root, 'artifact '))
                self.assertTrue(self.ignored(root, '.tequio/workspaces/private/evidence.json'))
                self.assertTrue(self.ignored(root, '.agents/skills/tequio-build/SKILL.md'))
                self.assertFalse(self.ignored(root, 'owner-file'))
                saved = path.read_bytes()
                install(ROOT, root)
                self.assertEqual(path.read_bytes(), saved)
                self.assertTrue(self.ignored(root, 'artifact '))

    def test_prefix_upgrade_preserves_span_order_bytes_legacy_cr_and_git_semantics(self):
        for begin_eol, end_eol, suffix in (
                (b'\n', b'\r\n', b'\r\n# owner tail\xfe\r\n!/legacy.txt\nsuffix\\ '),
                (b'\r\n', b'\n', b'\n# owner tail\xff\r\n!/legacy.txt\n'),
                (b'\n', b'', b'')):
            with self.subTest(begin_eol=begin_eol, end_eol=end_eol):
                root = self.project(git=True)
                install(ROOT, root, prefix='old-')
                path = root / '.gitignore'
                old = path.read_bytes()
                old_lines = [line for line in old.split(b'\n') if line.startswith(b'/')]
                prefix = b'# owner prefix\xff\r\ncache/\n\r\n\n'
                legacy = b'/owner\r\r\n'
                opaque_legacy = b'/opaque-\xff  \r\n/escaped\\ \n'
                raw = (prefix + BEGIN + begin_eol + b'/legacy.txt\r\n' + legacy + opaque_legacy
                       + b'\r\n'.join(old_lines) + b'\r\n' + END + end_eol + suffix)
                path.write_bytes(raw)
                (root / 'legacy.txt').write_text('Owner negation sample')
                self.assertEqual(self.ignored(root, 'legacy.txt'), not bool(suffix))
                install(ROOT, root, prefix='new-')
                upgraded = path.read_bytes()
                self.assertTrue(upgraded.startswith(prefix + BEGIN + begin_eol))
                self.assertTrue(upgraded.endswith(END + end_eol + suffix))
                block = upgraded[len(prefix):len(upgraded)-len(suffix) if suffix else None]
                self.assertIn(legacy, block)
                expected = set(old_lines) | {b'/legacy.txt', b'/owner\r', b'/opaque-\xff  ', b'/escaped\\ '}
                contents = []
                for line in block.split(b'\n')[1:-1 if end_eol else None]:
                    content = line[:-1] if line.endswith(b'\r') else line
                    if content.startswith(b'/'):
                        contents.append(content)
                self.assertTrue(expected <= set(contents))
                self.assertEqual(contents, sorted(set(contents)))
                self.assertIn(b'/.agents/skills/new-tequio-build/', contents)
                self.assertEqual(self.ignored(root, 'legacy.txt'), not bool(suffix))
                for private in ('.tequio/workspaces/private/evidence.json',
                                '.agents/skills/old-tequio-build/SKILL.md',
                                '.agents/skills/new-tequio-build/SKILL.md'):
                    self.assertTrue(self.ignored(root, private), private)
                install(ROOT, root, prefix='new-')
                self.assertEqual(path.read_bytes(), upgraded)
                self.assertIn(legacy, path.read_bytes())
                evidence = root / '.tequio/workspaces/retained/evidence.bin'
                evidence.parent.mkdir(parents=True)
                evidence.write_bytes(b'Private synthetic evidence\x00\xff')
                uninstall(root)
                self.assertEqual(path.read_bytes(), upgraded)
                self.assertEqual(evidence.read_bytes(), b'Private synthetic evidence\x00\xff')

    def test_malformed_marker_preflight_preserves_entire_first_and_upgrade_images(self):
        malformed = (
            BEGIN + b'\n', END + b'\n', END + b'\n' + BEGIN + b'\n',
            BEGIN + b'\n' + BEGIN + b'\n' + END + b'\n',
            BEGIN + b'\n' + BEGIN + b'\n' + END + b'\n' + END + b'\n',
            BEGIN + b'\n' + END + b'\n' + BEGIN + b'\n' + END + b'\n',
            b'inline ' + BEGIN + b'\n' + END + b'\n',
            BEGIN + b'\n' + END + b' inline\n',
            b' ' + BEGIN + b'\n' + END + b'\n',
            BEGIN + b' \r\n' + END + b'\r\n',
            BEGIN + b'\n/path/' + BEGIN + b'\n' + END + b'\n',
            BEGIN + b'\n/path/' + END + b'\n' + END + b'\n')
        for upgrade in (False, True):
            for raw in malformed:
                with self.subTest(upgrade=upgrade, raw=raw):
                    root = self.project()
                    if upgrade:
                        install(ROOT, root, prefix='old-')
                    path = root / '.gitignore'
                    path.write_bytes(b'# opaque owner\xff\r\n' + raw)
                    path.chmod(0o640)
                    before = self.image(root)
                    with self.assertRaisesRegex(Error, 'Malformed Tequio ignore block'):
                        install(ROOT, root, prefix='new-' if upgrade else '')
                    self.assertEqual(self.image(root), before)


if __name__ == '__main__':
    unittest.main()
