"""The generated documents must match the code."""

import re
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    "script",
    [
        "tools/build_docs.py",
        "processes/build_processes.py",
        "tools/build_architecture.py",
        "tools/business_case.py",
        "tools/buy_case.py",
    ],
)
def test_generated_files_are_current(script):
    root = Path(__file__).resolve().parents[2]
    r = subprocess.run([sys.executable, str(root / script), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_every_state_has_a_check():
    """A state or type outside the list must fail in the database, not only in Python."""
    sql = (Path(__file__).resolve().parents[2] / "db" / "core.sql").read_text(encoding="utf-8")
    columns = re.findall(
        r"^  (status|\w+_status|outcome|channel|intake_channel|payment_type|kind|component|owner_role|budget_result) VARCHAR(.*?)--",
        sql,
        re.M,
    )
    free = {"kind": 1, "payment_type": 1}  # ai_suggestion.kind: open list; posting_rule.payment_type: also * for any
    assert len(columns) > 25
    for name in {c for c, _ in columns}:
        assert sum("CHECK" not in rest for c, rest in columns if c == name) <= free.get(name, 0), name
