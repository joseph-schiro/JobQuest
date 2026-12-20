import os
import tempfile

# Point JobQuest at a throwaway data dir before any jobquest module is imported.
os.environ["JOBQUEST_DATA_DIR"] = tempfile.mkdtemp(prefix="jobquest-test-")

from jobquest.db import init_db  # noqa: E402

init_db()


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _calm_computer(monkeypatch):
    """Tests run on a real PC: don't let a game that happens to be open (or a busy graphics card) pause JobQuest."""
    from jobquest.services import power

    monkeypatch.setattr(power, "fullscreen_app", lambda: None)
    monkeypatch.setattr(power.nvml, "utilization", lambda: None)
    power._Watch.gpu_samples = []
