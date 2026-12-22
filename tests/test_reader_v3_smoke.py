"""Local smoke test of the v3 reader on a throwaway Postgres (not run in CI). Set ILIT_V3_TEST_URL to a database holding
the ingest_v2 schema plus the fixture rows; see the PR description. Skipped otherwise."""
import os, subprocess, sys, pytest
URL = os.getenv("ILIT_V3_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="ILIT_V3_TEST_URL not set")

def test_v3_smoke():
    script = os.path.join(os.path.dirname(__file__), "v3_smoke_script.py")
    out = subprocess.run([sys.executable, script, URL], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-2000:]
    assert "case without v3 rows: 0 0 0" in out.stdout
    assert "link guard and file number: ok" in out.stdout
    assert "outcomes: ok" in out.stdout
