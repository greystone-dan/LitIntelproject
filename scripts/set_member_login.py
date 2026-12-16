"""Make the settings for the site login (username plus one shared password). Run on the P5, in a terminal you type in.

    python scripts/set_member_login.py member --env C:\\ilit\\app\\.env
    python scripts/set_member_login.py test --env C:\\ilit\\app\\.env --out C:\\ilit\\claude_test_login.txt [--days 14]
    python scripts/set_member_login.py test-off --env C:\\ilit\\app\\.env

``member`` asks for the shared password twice (nothing shown, never on the command line) and sets only its hash
(``ILIT_MEMBER_PASSWORD_HASH``). ``test`` makes a random password for Claude's test sessions, writes it to ``--out``
(refused inside the repository, so it cannot be committed), and sets its hash and end date. ``test-off`` removes the two test lines. With
``--env`` the line is written into that settings file (a ``.bak`` copy is kept next to it); without it the line is only
printed. The password itself is never printed, logged or put in the repo. ``ILIT_MEMBER_LOGIN=1`` and a 32-character
``ILIT_VIEW_SECRET`` must also be in the settings file for the login to switch on.
"""

from __future__ import annotations

import argparse
import getpass
import secrets
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from backend.pin_login import hash_pin

MIN_LENGTH = 12


def update_env(path: Path, changes: dict[str, str | None]) -> None:
    """Set (or, for None, remove) KEY=value lines in a settings file, keeping every other line and a .bak copy."""
    raw = path.read_bytes().decode("utf-8") if path.exists() else ""
    newline = "\r\n" if "\r\n" in raw else "\n"
    lines = raw.splitlines()
    if path.exists():
        shutil.copyfile(path, path.with_name(path.name + ".bak"))
    done: set[str] = set()
    out: list[str] = []
    for line in lines:
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
        if key in changes:
            done.add(key)
            if changes[key] is not None:
                out.append(f"{key}={changes[key]}")
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in changes.items() if k not in done and v is not None]
    path.write_bytes((newline.join(out) + newline).encode("utf-8"))


def _emit(changes: dict[str, str | None], env: Path | None) -> None:
    if env is not None:
        update_env(env, changes)
        print(f"Updated {', '.join(changes)} in {env} (a .bak copy was kept). Restart the site to use it.")
    else:
        for key, value in changes.items():
            print(f"{key}={value}" if value is not None else f"(remove {key})")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["member", "test", "test-off"])
    ap.add_argument("--env", type=Path, help="the site's settings file to update")
    ap.add_argument("--out", type=Path, help="test: where to write the test password (outside the repository)")
    ap.add_argument("--days", type=int, default=14, help="test: days until the test password stops working")
    args = ap.parse_args(argv)

    if args.mode == "member":
        first = getpass.getpass(f"Shared password (at least {MIN_LENGTH} characters): ")
        if not first.isascii() or not first.isprintable() or len(first) < MIN_LENGTH:
            print(f"The password must be at least {MIN_LENGTH} characters, plain keyboard characters only.")
            return 1
        if getpass.getpass("Type it again: ") != first:
            print("They did not match.")
            return 1
        _emit({"ILIT_MEMBER_PASSWORD_HASH": hash_pin(first)}, args.env)
        return 0
    if args.mode == "test-off":
        _emit({"ILIT_CLAUDE_TEST_HASH": None, "ILIT_CLAUDE_TEST_EXPIRES": None}, args.env)
        return 0
    if args.out is None or not (1 <= args.days <= 60):
        print("test needs --out (a file outside the repository) and --days between 1 and 60.")
        return 1
    out = args.out.resolve()
    if out == REPO or REPO in out.parents:
        print("Refused: the test password file must be outside the repository.")
        return 1
    password = secrets.token_urlsafe(18)
    out.write_text(password + "\n", encoding="utf-8")
    expires = (date.today() + timedelta(days=args.days)).isoformat()
    _emit({"ILIT_CLAUDE_TEST_HASH": hash_pin(password), "ILIT_CLAUDE_TEST_EXPIRES": expires}, args.env)
    print(f"Test password written to {out}; it works until {expires}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
