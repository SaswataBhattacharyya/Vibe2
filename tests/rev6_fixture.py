"""Temporary production and library, with the same approval replay as Step 1."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_step_one import DECISIONS, ROOT, ProductionTest
import _library as library
from _production import atomic, json_bytes
from migrate_rev6 import initialize
from settings import all_pins, library_project


class Rev6Case(unittest.TestCase):
    setUp = ProductionTest.setUp
    approve = ProductionTest.approve
    cli = ProductionTest.cli
    state = ProductionTest.state

    def commands(self, script, *args, code=0):
        result = subprocess.run([sys.executable, str(ROOT / 'scripts' / (script + '.py')),
                                 *map(str, args)], capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
        return result.stdout

    def replay_steps(self, count=3):
        for row in DECISIONS[:count]:
            self.approve(*row)

    def separate_library(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        dest = Path(scratch.name) / 'library'
        shutil.copytree(ROOT / 'library', dest)
        return dest

    def library_production(self, *, library_dir=None, choices=None):
        doc = library_project(self.root.name, 'Lion and Mouse', choices, library=library_dir)
        for pin in all_pins(doc):
            library.pin(self.root, *pin, library=library_dir)
        initialize(self.root)
        atomic(self.root / 'project.json', json_bytes(doc))
        return doc
