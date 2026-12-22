import os
import tempfile

import pytest

os.environ["ULTRON_TOKEN"] = "test-token"
os.environ["ULTRON_DATA_DIR"] = tempfile.mkdtemp(prefix="ultron-test-")
os.environ.pop("GEMINI_API_KEY", None)

from ultron.db import Database


@pytest.fixture
def db():
    database = Database(":memory:")
    yield database
    database.close()
