import importlib
import os
import sys

import pytest

BACKEND = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend")
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)


@pytest.fixture
def server(tmp_path, monkeypatch):
    """A fresh copy of backend/app.py that keeps its data in a temp folder,
    so tests never touch the real playlist.json or music/ folder."""
    monkeypatch.setattr(sys, "argv", ["app.py", "--data", str(tmp_path)])
    sys.modules.pop("app", None)
    module = importlib.import_module("app")
    module.app.config["TESTING"] = True
    yield module
    sys.modules.pop("app", None)


@pytest.fixture
def client(server):
    return server.app.test_client()
