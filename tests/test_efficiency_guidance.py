"""Resolve source guidance links; semantic workflow review is independent."""
from pathlib import Path
import re
import unittest
from urllib.parse import unquote, urlsplit


class GuidanceLinks(unittest.TestCase):
    def test_owned_guidance_relative_links_resolve(self):
        root = Path(__file__).resolve().parents[1]
        skills = ('tequio-build', 'tequio-check', 'tequio-specialists',
                  'tequio-status', 'tequio-handoff', 'tequio-pickup')
        resolved = 0
        for skill in skills:
            source = root / 'skills' / skill / 'SKILL.md'
            # These skills use inline Markdown links, not embedded HTML or a
            # generated link manifest. Ignore code fences to avoid fake examples.
            prose = re.sub(r'```.*?```', '', source.read_text(), flags=re.S)
            for raw in re.findall(r'!?\[[^\]]*\]\(([^)]+)\)', prose):
                target = raw.split()[0].strip('<>')
                parsed = urlsplit(target)
                if parsed.scheme or parsed.netloc or not parsed.path:
                    continue
                with self.subTest(skill=skill, target=target):
                    path = (source.parent / unquote(parsed.path)).resolve()
                    self.assertTrue(path.is_relative_to(root), 'Source link escapes repository')
                    self.assertTrue(path.is_file(), 'Source link target is missing')
                    resolved += 1
        self.assertGreater(resolved, 0, 'No real source link was exercised')
        print('guidance links: actual relative targets in all six owned source skills resolve within repository')
