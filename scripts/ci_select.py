"""Pick which CI jobs a pull request needs, from the files it changes (standard library only)."""

# Why: the full test suite plus the database jobs cost about 11 billed minutes per
# push (measured 10-17 Dec 2026), even for a documentation fix. This script reads the pull request's changed
# files and works out the smallest safe set of jobs:
#
# * a documentation or data file needs only the tests whose text names it (some
#   tests read README.md or docs/ files), usually none;
# * comment-only or whitespace-only Python changes need no tests (compared as a
#   parsed syntax tree, so a changed docstring or string still counts as a change);
# * a Python change needs the tests that import the changed file, directly or
#   through other files, plus tests whose text names the changed file;
# * a non-Python file (data, templates, JSON) needs the tests of any Python file or
#   test whose text names it, by file name, path or folder name;
# * a file added or deleted (other than a test file) runs everything, because some
#   tests list or count files and a deleted module has no importers left to follow;
# * anything that can change every test (requirements, test configuration, the CI
#   workflows themselves) or that touches half the tests runs everything.
#
# Pushes to main and manual runs always run everything. The script uses only the
# standard library so the select job installs nothing.
#
# Usage in a workflow (after a checkout with fetch-depth 2):
#     python scripts/ci_select.py --github-output "$GITHUB_OUTPUT"

from __future__ import annotations

import argparse
import ast
import fnmatch
import os
import re
import subprocess
import sys
import warnings
from dataclasses import dataclass, field
from pathlib import Path

warnings.simplefilter("ignore")  # old files carry harmless escape-sequence warnings

SKIP_DIRS = {".git", "venv", ".venv", "node_modules", "data", "__pycache__", ".pytest_cache"}

# Folder names too common to count as a "mention" of a changed data or document file.
GENERIC_DIRS = {"docs", "tests", "scripts", "backend", "site_assets", "data", "config", "alembic"}

# A change to any of these can affect every test, so everything runs.
RUN_EVERYTHING = (
    "requirements*.txt",
    "conftest.py",
    "tests/conftest.py",
    "pytest.ini",
    "pyproject.toml",
    "setup.cfg",
    "tox.ini",
    ".github/workflows/tests.yml",
    ".github/workflows/pgvector-tests.yml",
    "scripts/ci_select.py",
)

# The tests the PostgreSQL workflow runs (see .github/workflows/pgvector-tests.yml).
PGVECTOR_TESTS = {
    "tests/test_cases_docket_number_migration.py",
    "tests/test_pgvector_integration.py",
    "tests/test_contextual_intelligence.py",
    "tests/test_v2_pipeline_runner.py",
}

# If this share of the test files would run anyway, run all of them (no point selecting).
FULL_SHARE = 0.5


@dataclass
class Change:
    path: str
    status: str  # A, M, D, R
    old_text: str | None = None  # contents before the change (for modified files)


@dataclass
class Decision:
    run_everything: bool = False
    tests: list[str] = field(default_factory=list)
    run_migrations: bool = False
    run_pgvector: bool = False
    reason: str = ""

    @property
    def run_pytest(self) -> bool:
        return self.run_everything or bool(self.tests)


def matches(path: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatch(path, pattern) for pattern in patterns)


def is_test_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return path.startswith("tests/") and name.startswith("test_") and name.endswith(".py")


def python_files(root: Path) -> list[str]:
    found = []
    for current, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if name.endswith(".py"):
                found.append(Path(current, name).relative_to(root).as_posix())
    return sorted(found)


def module_name(path: str) -> str:
    parts = path[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def read(root: Path, path: str) -> str:
    try:
        return (root / path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def imports_of(path: str, text: str) -> set[str]:
    """Dotted module names a file imports (relative imports resolved)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    package = module_name(path).split(".")
    if not path.endswith("/__init__.py"):
        package = package[:-1]
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[: len(package) - node.level + 1] if node.level > 1 else package
                prefix = ".".join(base + ([node.module] if node.module else []))
            else:
                prefix = node.module or ""
            if prefix:
                found.add(prefix)
            for alias in node.names:
                found.add(f"{prefix}.{alias.name}" if prefix else alias.name)
    return found


def build_importers(root: Path, files: list[str]) -> dict[str, set[str]]:
    """Map each file to the set of files that import it."""
    by_module: dict[str, str] = {module_name(path): path for path in files}
    by_stem: dict[str, list[str]] = {}
    for path in files:
        by_stem.setdefault(path.rsplit("/", 1)[-1][:-3], []).append(path)
    importers: dict[str, set[str]] = {path: set() for path in files}
    for path in files:
        for name in imports_of(path, read(root, path)):
            target = by_module.get(name)
            if target is not None:
                importers[target].add(path)
                continue
            # Bare names (scripts put on sys.path by a test) match by file name,
            # but only when nothing in the repo has that full dotted name.
            if "." not in name:
                for candidate in by_stem.get(name, []):
                    importers[candidate].add(path)
    return importers


def only_comments_changed(change: Change, root: Path) -> bool:
    """True when a modified .py file has the same syntax tree as before."""
    if change.status != "M" or change.old_text is None or not change.path.endswith(".py"):
        return False
    try:
        old = ast.dump(ast.parse(change.old_text))
        new = ast.dump(ast.parse(read(root, change.path)))
    except SyntaxError:
        return False
    return old == new


def decide(root: Path, changes: list[Change]) -> Decision:
    real = [c for c in changes if not only_comments_changed(c, root)]
    if not real:
        return Decision(reason="comment-only changes: nothing to test")

    if any(matches(c.path, RUN_EVERYTHING) for c in real):
        return Decision(run_everything=True, run_migrations=True, run_pgvector=True,
                        reason="a change that can affect every test (requirements, test setup or CI files)")

    # A file added or deleted outside the test files can break tests that list or count
    # files (architecture inventory, asset checks), and a deleted module has no importers
    # left in the checked-out tree, so run everything.
    for change in real:
        if change.status in ("A", "D") and not is_test_file(change.path):
            return Decision(run_everything=True, run_migrations=True, run_pgvector=True,
                            reason=f"{change.path} was added or deleted: running everything")

    files = python_files(root)
    importers = build_importers(root, files)
    texts = {path: read(root, path) for path in files}
    all_tests = [path for path in files if is_test_file(path)]

    changed_python = [c.path for c in real if c.path.endswith(".py") and c.path in importers]
    seeds = set(changed_python)
    named = set()  # tests whose text names a changed file
    for change in real:
        name = change.path.rsplit("/", 1)[-1]
        stem = name[:-3] if name.endswith(".py") else name
        words = [stem]
        if not name.endswith(".py"):
            words.append(change.path)
            folder = change.path.rsplit("/", 2)[-2] if change.path.count("/") else ""
            if folder and folder not in GENERIC_DIRS:
                words.append(folder)
        pattern = re.compile("|".join(
            rf"(?<![A-Za-z0-9_]){re.escape(word)}(?![A-Za-z0-9_])" for word in words))
        if name.endswith(".py"):
            candidates = all_tests
        else:
            # Data, templates, JSON: any Python file that names it is affected.
            candidates = files
        for path in candidates:
            if path != change.path and pattern.search(texts[path]):
                if name.endswith(".py"):
                    named.add(path)
                else:
                    seeds.add(path)

    closure = set(seeds)
    queue = list(seeds)
    while queue:
        for parent in importers.get(queue.pop(), ()):
            if parent not in closure:
                closure.add(parent)
                queue.append(parent)

    tests = {path for path in closure if is_test_file(path)} | named
    tests |= {c.path for c in real if is_test_file(c.path) and c.path in importers}
    touches_alembic = any(c.path.startswith("alembic/") or c.path == "alembic.ini" for c in real)
    touches_alembic = touches_alembic or any(path.startswith("alembic/") for path in closure)

    if all_tests and len(tests) >= FULL_SHARE * len(all_tests):
        return Decision(run_everything=True, run_migrations=True, run_pgvector=True,
                        reason=f"{len(tests)} of {len(all_tests)} test files are affected: running all")

    return Decision(
        tests=sorted(tests),
        run_migrations=touches_alembic,
        run_pgvector=touches_alembic or bool(tests & PGVECTOR_TESTS),
        reason=f"{len(real)} changed file(s) reach {len(tests)} of {len(all_tests)} test files",
    )


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True, encoding="utf-8", errors="replace").stdout


def changes_from_git(root: Path, base: str, head: str) -> list[Change]:
    out = git("diff", "--name-status", "--no-renames", base, head, cwd=root)
    changes = []
    for line in out.splitlines():
        status, _, path = line.partition("\t")
        old = None
        if status == "M" and path.endswith(".py"):
            try:
                old = git("show", f"{base}:{path}", cwd=root)
            except subprocess.CalledProcessError:
                old = None
        changes.append(Change(path=path, status=status[0], old_text=old))
    return changes


def syntax_errors(root: Path, changes: list[Change]) -> list[str]:
    """Changed Python files that do not compile: caught here even when no test runs."""
    bad = []
    for change in changes:
        if change.status != "D" and change.path.endswith(".py") and (root / change.path).exists():
            try:
                compile(read(root, change.path), change.path, "exec")
            except (SyntaxError, ValueError) as error:
                bad.append(f"{change.path}: {error}")
    return bad


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="HEAD^1")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--event", default=os.environ.get("GITHUB_EVENT_NAME", "pull_request"))
    parser.add_argument("--github-output", help="file to append name=value lines to")
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    root = Path(args.root).resolve()

    if args.event != "pull_request":
        decision = Decision(run_everything=True, run_migrations=True, run_pgvector=True,
                            reason=f"{args.event} event: always runs everything")
        changes: list[Change] = []
    else:
        try:
            changes = changes_from_git(root, args.base, args.head)
        except subprocess.CalledProcessError as error:
            print(f"Could not read the change list ({error}); running everything.")
            decision = Decision(run_everything=True, run_migrations=True, run_pgvector=True,
                                reason="change list unavailable: running everything")
            changes = []
        else:
            bad = syntax_errors(root, changes)
            if bad:
                print("Syntax errors in changed files:\n" + "\n".join(bad))
                return 1
            decision = decide(root, changes)

    lines = {
        "run_pytest": str(decision.run_pytest).lower(),
        "run_everything": str(decision.run_everything).lower(),
        "run_migrations": str(decision.run_migrations).lower(),
        "run_pgvector": str(decision.run_pgvector).lower(),
        "tests": " ".join(decision.tests),
    }
    print(f"CI selection: {decision.reason}")
    for key, value in lines.items():
        shown = value if len(value) < 300 else value[:300] + " ..."
        print(f"  {key}={shown}")
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as handle:
            for key, value in lines.items():
                handle.write(f"{key}={value}\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(f"**CI selection:** {decision.reason}\n\n")
            for key, value in lines.items():
                if key != "tests":
                    handle.write(f"- {key}: {value}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
