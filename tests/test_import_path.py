import os
import subprocess
import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


class ImportPathTests(unittest.TestCase):
    def test_package_imports_from_repository_root_without_pythonpath(self):
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)

        result = subprocess.run(
            [sys.executable, "-c", "import hermesops"],
            check=False,
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            env=env,
        )

        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
