import os
import sys
from pathlib import Path

import pytest

os.environ["P2P_DEMO"] = "1"  # the API tests use the test cases
sys.path.insert(0, str(Path(__file__).parents[1]))
from app import scenarios, seed  # noqa: E402
from app.db import DB  # noqa: E402
from app.engine import Engine  # noqa: E402


def world(full):
    db = DB()
    seed.load(db)
    e = Engine(db)
    scenarios.load_demo(e, full)
    return e


@pytest.fixture(scope="session")
def full():
    """All scenarios played to the end. Read only."""
    return world(True)


@pytest.fixture
def fresh():
    db = DB()
    seed.load(db)
    return Engine(db)
