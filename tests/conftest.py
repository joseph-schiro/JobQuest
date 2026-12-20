import os
import tempfile

# Point JobQuest at a throwaway data dir before any jobquest module is imported.
os.environ["JOBQUEST_DATA_DIR"] = tempfile.mkdtemp(prefix="jobquest-test-")

from jobquest.db import init_db  # noqa: E402

init_db()
