"""Tests for scripts/ci_select.py, which decides which CI jobs a pull request needs."""

from pathlib import Path

from scripts import ci_select
from scripts.ci_select import Change, decide


def make_repo(root: Path, files: dict[str, str]) -> None:
	for path, text in files.items():
		target = root / path
		target.parent.mkdir(parents=True, exist_ok=True)
		target.write_text(text, encoding="utf-8")


BASE = {
	"backend/core.py": "def core():\n    return 1\n",
	"backend/feature.py": "from backend import core\n\ndef feature():\n    return core.core()\n",
	"backend/other.py": "def other():\n    return 2\n",
	"scripts/tool.py": "def tool():\n    return 3\n",
	"scripts/lonely.py": "def lonely():\n    return 4\n",
	"tests/test_feature.py": "from backend import feature\n\ndef test_it():\n    assert feature.feature() == 1\n",
	"tests/test_other.py": "from backend.other import other\n\ndef test_other():\n    assert other() == 2\n",
	"tests/test_tool.py": "from scripts import tool\n\ndef test_tool():\n    assert tool.tool() == 3\n",
	"tests/test_reads_data.py": "def test_data():\n    open('site_assets/page.html')\n",
	"tests/test_pgvector_integration.py": "def test_pg():\n    pass\n",
	"tests/test_misc_a.py": "def test_a():\n    pass\n",
	"tests/test_misc_b.py": "def test_b():\n    pass\n",
	"tests/test_misc_c.py": "def test_c():\n    pass\n",
	"tests/test_misc_d.py": "def test_d():\n    pass\n",
	"tests/test_misc_e.py": "def test_e():\n    pass\n",
	"tests/test_misc_f.py": "def test_f():\n    pass\n",
	"tests/test_misc_g.py": "def test_g():\n    pass\n",
	"tests/test_misc_h.py": "def test_h():\n    pass\n",
	"tests/test_misc_i.py": "def test_i():\n    pass\n",
	"tests/test_misc_j.py": "def test_j():\n    pass\n",
	"tests/test_misc_k.py": "def test_k():\n    pass\n",
	"tests/test_misc_l.py": "def test_l():\n    pass\n",
	"tests/test_misc_m.py": "def test_m():\n    pass\n",
	"tests/test_misc_n.py": "def test_n():\n    pass\n",
	"tests/test_misc_o.py": "def test_o():\n    pass\n",
	"tests/test_misc_p.py": "def test_p():\n    pass\n",
	"alembic/env.py": "from backend.core import core\n",
	"site_assets/page.html": "<p>hi</p>\n",
	"README.md": "# hi\n",
	"docs/NOTES.md": "notes\n",
	"tests/test_docs.py": "from pathlib import Path\n\ndef test_docs():\n    Path('README.md').read_text()\n",
}


def repo(tmp_path: Path, **overrides: str) -> Path:
	make_repo(tmp_path, {**BASE, **overrides})
	return tmp_path


def test_unmentioned_documentation_needs_nothing(tmp_path):
	root = repo(tmp_path)
	decision = decide(root, [Change("docs/NOTES.md", "M"), Change("CHANGELOG.md", "M")])
	assert not decision.run_pytest and not decision.run_migrations and not decision.run_pgvector


def test_documentation_read_by_a_test_runs_that_test(tmp_path):
	root = repo(tmp_path)
	decision = decide(root, [Change("README.md", "M")])
	assert decision.tests == ["tests/test_docs.py"]


def test_comment_only_python_change_needs_nothing(tmp_path):
	old = "def other():\n    return 2\n"
	root = repo(tmp_path, **{"backend/other.py": "# a new comment\ndef other():\n    return 2  # same\n"})
	decision = decide(root, [Change("backend/other.py", "M", old_text=old)])
	assert not decision.run_pytest


def test_changed_string_is_not_a_comment_change(tmp_path):
	old = 'def other():\n    return "a"\n'
	root = repo(tmp_path, **{"backend/other.py": 'def other():\n    return "b"\n'})
	decision = decide(root, [Change("backend/other.py", "M", old_text=old)])
	assert decision.tests == ["tests/test_other.py"]


def test_change_reaches_tests_through_importers(tmp_path):
	root = repo(tmp_path)
	decision = decide(root, [Change("backend/core.py", "M", old_text="x = 1\n")])
	assert "tests/test_feature.py" in decision.tests
	assert "tests/test_other.py" not in decision.tests
	assert decision.run_migrations  # alembic/env.py imports backend.core
	assert decision.run_pgvector


def test_script_change_runs_only_its_test(tmp_path):
	root = repo(tmp_path)
	decision = decide(root, [Change("scripts/tool.py", "M", old_text="x = 1\n")])
	assert decision.tests == ["tests/test_tool.py"]
	assert not decision.run_migrations and not decision.run_pgvector


def test_script_without_tests_runs_no_pytest(tmp_path):
	root = repo(tmp_path)
	decision = decide(root, [Change("scripts/lonely.py", "M", old_text="x = 1\n")])
	assert not decision.run_pytest


def test_changed_test_file_runs_itself(tmp_path):
	root = repo(tmp_path)
	decision = decide(root, [Change("tests/test_misc_a.py", "M", old_text="x = 1\n")])
	assert decision.tests == ["tests/test_misc_a.py"]


def test_data_file_runs_tests_that_name_it(tmp_path):
	root = repo(tmp_path)
	decision = decide(root, [Change("site_assets/page.html", "M")])
	assert decision.tests == ["tests/test_reads_data.py"]


def test_pgvector_test_change_runs_pgvector_job(tmp_path):
	root = repo(tmp_path)
	decision = decide(root, [Change("tests/test_pgvector_integration.py", "M", old_text="x = 1\n")])
	assert decision.run_pgvector and not decision.run_migrations


def test_requirements_or_ci_changes_run_everything(tmp_path):
	root = repo(tmp_path)
	for path in ("requirements.txt", "requirements-dev.txt", "tests/conftest.py",
			".github/workflows/tests.yml", "scripts/ci_select.py"):
		decision = decide(root, [Change(path, "M", old_text="x\n")])
		assert decision.run_everything and decision.run_migrations and decision.run_pgvector


def test_added_or_deleted_non_test_file_runs_everything(tmp_path):
	root = repo(tmp_path, **{"backend/new_module.py": "x = 1\n"})
	assert decide(root, [Change("backend/new_module.py", "A")]).run_everything
	assert decide(root, [Change("backend/gone.py", "D")]).run_everything
	assert decide(root, [Change("docs/NEW.md", "A")]).run_everything
	assert decide(root, [Change("site_assets/old.js", "D")]).run_everything


def test_added_test_file_runs_only_itself(tmp_path):
	root = repo(tmp_path, **{"tests/test_new.py": "def test_new():\n    pass\n"})
	decision = decide(root, [Change("tests/test_new.py", "A")])
	assert decision.tests == ["tests/test_new.py"] and not decision.run_everything


def test_alembic_change_runs_migrations(tmp_path):
	root = repo(tmp_path, **{"alembic/versions/0001_x.py": "revision = '1'\n"})
	decision = decide(root, [Change("alembic/versions/0001_x.py", "A")])
	assert decision.run_migrations and decision.run_pgvector


def test_wide_change_runs_everything(tmp_path):
	root = repo(tmp_path)
	changes = [Change(f"tests/test_misc_{c}.py", "M", old_text="x = 1\n") for c in "abcdefghijklm"]
	decision = decide(root, changes)
	assert decision.run_everything


def test_syntax_errors_are_reported(tmp_path):
	root = repo(tmp_path, **{"scripts/lonely.py": "def broken(:\n"})
	bad = ci_select.syntax_errors(root, [Change("scripts/lonely.py", "M")])
	assert bad and "scripts/lonely.py" in bad[0]
