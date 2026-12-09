"""Synthetic lifecycle composition; actor labels do not authenticate review."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import test_lifecycle as fixtures
from tequio.core import Error, digest


class AcceptanceWorkflow(unittest.TestCase):
    setUp = fixtures.Lifecycle.setUp
    tearDown = fixtures.Lifecycle.tearDown
    task = fixtures.Lifecycle.task
    add = fixtures.Lifecycle.add
    docs = fixtures.Lifecycle.docs
    report = fixtures.Lifecycle.report
    finish = fixtures.Lifecycle.finish

    def enhanced(self, tid='A', depends=None):
        task = self.task(tid, depends=depends)
        task['acceptance_evidence'] = {'version': 1, 'permits': [['observed']]}
        return task

    def structured(self, claim, disposition='supported', evidence=True):
        with self.w.transaction() as con:
            row = con.execute('SELECT body,checks FROM tasks WHERE id=?',
                              (claim['id'],)).fetchone()
        body, checks = json.loads(row['body']), json.loads(row['checks'])
        artifact = self.w.path / 'evidence/observations' / (claim['id'] + '.txt')
        artifact.parent.mkdir(exist_ok=True)
        artifact.write_text('A bounded direct observation identifies the verified candidate and required effect.\n')
        references = [{'form': 'observed', 'path': str(artifact.relative_to(self.w.path)),
                       'sha256': digest(artifact.read_bytes()), 'locator': 'complete observation'}] if evidence else []
        report = {'version': 1, 'task': claim['id'], 'checks_hash': checks['hash'],
                  'docs_hash': body['documentation_receipt']['hash'],
                  'summary': 'Independent synthetic review distinguishes the declared combined promise from narrower prerequisite observations and binds only current evidence.',
                  'decisions': [{'clause': 1, 'disposition': disposition,
                                 'observation': 'Observed the bounded result; required combined execution remains unqualified when no direct observation is supplied.',
                                 'evidence': references}], 'findings': []}
        path = self.w.path / 'reviews' / (claim['id'] + '-structured.json')
        path.write_text(json.dumps(report))
        return str(path.relative_to(self.w.path)), artifact

    def test_component_completion_does_not_supply_combined_acceptance(self):
        self.add(self.task('A'), self.enhanced('B', ['A']))
        self.finish(self.w.claim('synthetic-author', 'A'))
        claim = self.w.claim('synthetic-author', 'B')
        self.assertTrue(self.w.verify('B', claim['token'])['passed'])
        self.docs(claim)
        path, _ = self.structured(claim, 'missing-proof', evidence=False)
        self.w.review('B', claim['token'], 'synthetic-reviewer', 'correctness', path, [])
        with self.assertRaises(Error):
            self.w.complete('B', claim['token'], 'A prerequisite passed')
        path, _ = self.structured(claim)
        self.w.review('B', claim['token'], 'synthetic-reviewer', 'correctness', path, [])
        self.w.complete('B', claim['token'], 'Current combined observation supplied')

    def test_private_artifact_drift_blocks_transitive_consumer(self):
        self.add(self.enhanced('A'), self.task('B', depends=['A']),
                 self.task('C', depends=['B']))
        claim = self.w.claim('synthetic-author', 'A')
        self.assertTrue(self.w.verify('A', claim['token'])['passed'])
        self.docs(claim)
        path, artifact = self.structured(claim)
        self.w.review('A', claim['token'], 'synthetic-reviewer', 'correctness', path, [])
        self.w.complete('A', claim['token'], 'Bounded observed prerequisite')
        self.finish(self.w.claim('synthetic-author', 'B'))
        consumer = self.w.claim('synthetic-consumer', 'C')
        self.w.release('C', consumer['token'], 'Check evidence integrity after drift')
        artifact.write_text('Changed private evidence only.\n')
        with self.assertRaises(Error):
            self.w.claim('synthetic-consumer', 'C')

    def test_disclosure_and_empty_flags_cannot_erase_report_finding(self):
        self.add(self.enhanced())
        claim = self.w.claim('synthetic-author', 'A')
        self.w.verify('A', claim['token'])
        self.docs(claim)
        path, _ = self.structured(claim)
        file = self.w.path / path
        data = json.loads(file.read_text())
        data['findings'] = ['Required outcome has not been independently established.']
        file.write_text(json.dumps(data))
        with self.assertRaises(Error):
            self.w.review('A', claim['token'], 'synthetic-reviewer', 'correctness', path, [])
        self.w.review('A', claim['token'], 'synthetic-reviewer', 'correctness', path, None)
        with self.assertRaises(Error):
            self.w.complete('A', claim['token'], 'Limitation disclosed elsewhere')

    def test_disposable_install_retains_enhanced_templates_and_runtime(self):
        from tequio.install import install
        source = Path(__file__).resolve().parents[1]
        for prefix in ('', 'sample-'):
            with self.subTest(prefix=prefix), tempfile.TemporaryDirectory() as folder:
                project = Path(folder).resolve()
                install(source, project, prefix=prefix)
                for name in ('task.json', 'release-task.json'):
                    payload = json.loads((project / '.tequio/templates' / name).read_text())
                    task = payload[0] if isinstance(payload, list) else payload
                    self.assertEqual(task['acceptance_evidence']['version'], 1)
                    self.assertEqual(len(task['acceptance']), len(task['acceptance_evidence']['permits']))
                self.assertTrue((project / '.tequio/templates/correctness-review.json').is_file())
                script = """import sys
sys.path.insert(0,sys.argv[1])
from tequio.acceptance import validate
from tequio.core import Error
validate({'acceptance':['Bounded contract'], 'acceptance_evidence':{'version':1,'permits':[['executed']]}})
try:
    validate({'acceptance':['Bounded contract'], 'acceptance_evidence':None})
except Error:
    print('installed acceptance validation observed')
else:
    raise SystemExit('invalid policy accepted')
"""
                result = subprocess.run([sys.executable, '-c', script, str(project / '.tequio/runtime')],
                                        cwd=project, capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), 'installed acceptance validation observed')
