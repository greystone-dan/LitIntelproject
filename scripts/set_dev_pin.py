"""Make the setting line for the full-view PIN. Run on the P5: ``python scripts/set_dev_pin.py``.

Asks for the PIN twice (nothing shown, never on the command line), prints one line ``ILIT_DEV_PIN_HASH=...`` to put in
the site's settings, and writes nothing else. A short PIN is easy to reverse from its hash, so keep that line on the P5
only. Do not use a PIN you use anywhere else.
"""

from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.pin_login import hash_pin

MIN_LENGTH = 8


def main() -> int:
    first = getpass.getpass(f"New PIN (at least {MIN_LENGTH} characters, letters and numbers are fine): ")
    if not first.isascii() or not first.isprintable() or len(first) < MIN_LENGTH:
        print(f"The PIN must be at least {MIN_LENGTH} characters, plain keyboard characters only.")
        return 1
    if getpass.getpass("Type it again: ") != first:
        print("They did not match.")
        return 1
    print("ILIT_DEV_PIN_HASH=" + hash_pin(first))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
