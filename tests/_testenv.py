"""Imported first by every test module: points NEXUS at a throwaway data directory.

nexus.config reads these variables at import time, so this must run before any `nexus` import.
"""
import os
import tempfile

if "NEXUS_TEST_TMP" not in os.environ:
    _tmp = tempfile.mkdtemp(prefix="nexus-test-")
    os.environ["NEXUS_TEST_TMP"] = _tmp
    os.environ["NEXUS_DATA_DIR"] = os.path.join(_tmp, "data")
    os.environ["NEXUS_STATE_DIR"] = os.path.join(_tmp, "state")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["NEXUS_NO_DESKTOP_NOTIFY"] = "1"  # never pop real notifications during tests
