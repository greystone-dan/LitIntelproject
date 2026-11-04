"""Make the setting line for the full-view PIN. Run on the P5: ``python scripts/set_dev_pin.py``.

Asks for the PIN twice (nothing shown, never on the command line), prints one line ``ILIT_DEV_PIN_HASH=...`` to put in
the site's settings, and writes nothing else. The hash of a 4-digit PIN is easy to reverse, so keep that line on the P5
only. Do not use a PIN you use anywhere else.
"""

from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.pin_login import hash_pin


def main() -> int:
    first = getpass.getpass("New PIN (digits, at least 4): ")
    if not (first.isascii() and first.isdigit()) or len(first) < 4:
        print("The PIN must be at least 4 digits.")
        return 1
    if getpass.getpass("Type it again: ") != first:
        print("They did not match.")
        return 1
    print("ILIT_DEV_PIN_HASH=" + hash_pin(first))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
