import os
import subprocess
import sys
from pathlib import Path


def test_manage_py_check_starts_successfully():
    backend_dir = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment["DJANGO_SETTINGS_MODULE"] = "config.settings.test"

    result = subprocess.run(
        [sys.executable, "manage.py", "check"],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
