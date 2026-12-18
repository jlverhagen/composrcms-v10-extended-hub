import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class PublicationInputs(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1]
        self.source = self.root / 'manifests/reviewed-addons.json'
        self.manifest = json.loads(self.source.read_text(encoding='utf-8'))

    def compare(self, expected):
        with tempfile.TemporaryDirectory() as work:
            target = Path(work) / 'after.json'
            target.write_text(json.dumps(self.manifest), encoding='utf-8')
            result = subprocess.run(
                [sys.executable, str(self.root / 'publisher/publication_inputs.py'),
                 str(self.source), str(target)], text=True, capture_output=True)
            if expected is None:
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, '')
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, 'changed=' + expected + '\n')

    def test_notes_and_order(self):
        self.manifest['known_limitations'] = {'fixture': 'new evidence'}
        self.manifest['addons'].reverse()
        self.manifest['addons'][0]['name'] = 'Display correction'
        self.compare('false')

    def test_source(self):
        self.manifest['reviewed_core_commit'] = 'a' * 40
        self.compare('true')

    def test_selection(self):
        self.manifest['addons'].pop()
        self.compare('true')
        self.manifest['addons'].append({'id': 'fixture_119'})
        self.compare('true')

    def test_duplicate(self):
        self.manifest['addons'].append(self.manifest['addons'][0])
        self.compare(None)

    def test_invalid_pin(self):
        self.manifest['reviewed_core_commit'] = 'main'
        self.compare(None)


if __name__ == '__main__':
    unittest.main()
