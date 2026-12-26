"""The generated documents must match the code."""
import subprocess
import sys
from pathlib import Path


def test_generated_documents_are_current():
    root = Path(__file__).resolve().parents[2]
    r = subprocess.run([sys.executable, str(root / "tools" / "build_docs.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
