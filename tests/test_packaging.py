import unittest
from pathlib import Path
import sys
import os
import subprocess

ROOT = Path(__file__).resolve().parents[1]


class PackagingTests(unittest.TestCase):
    def test_browser_assets_are_available_to_the_web_entry_point(self):
        code = (
            "from echemdb_ml_pipeline.web import app_directory; "
            "from pathlib import Path; "
            "app = app_directory(); "
            "assert all((app / name).is_file() for name in "
            "('index.html', 'app.js', 'science.js', 'styles.css'))"
        )
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    unittest.main()
