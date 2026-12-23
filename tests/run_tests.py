"""Run the tests inside background Blender.

    blender -b --factory-startup --python-exit-code 1 -P tests/run_tests.py [-- test_qa test_fit]
"""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

names = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [p.stem for p in sorted(HERE.glob("test_*.py"))]
suite = unittest.defaultTestLoader.loadTestsFromNames(names)
result = unittest.TextTestRunner(verbosity=2, stream=sys.stdout).run(suite)
sys.stdout.flush()
if not result.wasSuccessful() or not result.testsRun:
    raise SystemExit(1)
