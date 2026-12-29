"""Write the home address list that lets visits from Daniel's home network skip the site login (backend/home_access.py).

Run on the site's computer, in the site folder:

    python scripts/set_home_address.py           # ask Cloudflare for this computer's public address(es) and write the file
    python scripts/set_home_address.py --check   # say whether the file matches today's address; writes nothing
    python scripts/set_home_address.py --off     # delete the file: nobody skips the login any more

The file is ``data/home_access/addresses.txt`` (git ignores it; ``--file`` or ``ILIT_HOME_ACCESS_FILE`` names another).
The address is asked of Cloudflare at ``https://www.ilit.ca/cdn-cgi/trace``, once over IPv4 and once over IPv6; IPv6 is
kept as its /64 (the whole home network). The file it writes carries a mark that tells the running site to keep it up to
date by itself (every 15 minutes), so a new home address needs nothing from anyone. An address seen through a VPN
(Cloudflare WARP or Gateway) is never taken, and more than 4 automatic changes in 24 hours pause the automatic update until
this script is run again by hand. The site reads the file again within
seconds; no restart is needed.

The address is never printed: the output says only what was found and whether the file changed, because this output is
pasted into chat and the repository is public.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from backend import home_access


def _families(nets) -> str:
    names = [f"IPv{v}" for v in (4, 6) if any(n.version == v for n in nets)]
    return " and ".join(names) if names else "none"


def main(argv: list[str] | None = None, fetch=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--file", type=Path, default=None, help="address file (default data/home_access/addresses.txt)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="compare only; write nothing")
    group.add_argument("--off", action="store_true", help="delete the file so nobody skips the login")
    args = parser.parse_args(argv)
    path = args.file or home_access.address_file()

    if args.off:
        if path.exists():
            path.unlink()
            print("Home access OFF: the address file is deleted. Every visitor sees the sign-in page (within 10 seconds).")
        else:
            print("Home access was already off (no address file).")
        return 0

    notes: list[str] = []
    found = home_access.home_networks_now(fetch, notes)
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        current, ignored = home_access.parse(text)
        exists = True
    except OSError:
        text, current, ignored, exists = "", (), 0, False
    state = ("automatic update on" if text.startswith(home_access.AUTO_MARK)
             else "automatic update PAUSED (too many changes)" if text.startswith(home_access.PAUSED_MARK)
             else "written by hand" if exists else "missing")
    print(f"Address found through Cloudflare: {_families(found.values())}.")
    if notes:
        print("WARNING: this computer reached Cloudflare through a VPN (WARP or Gateway). That address is not used.")
    print(f"Address file: {state}, usable lines: {_families(current)}, ignored lines: {ignored}.")

    if args.check:
        if not found:
            print("CHECK: could not reach Cloudflare to compare. Nothing written.")
            return 2
        missing = [f"IPv{v}" for v, net in found.items() if net not in current]
        print("CHECK: up to date." if not missing else f"CHECK: out of date for {' and '.join(missing)}. Run without --check to fix.")
        return 0 if not missing else 1

    if not found:
        print("STOP: no usable address (Cloudflare not reached, or only through a VPN). Nothing written.")
        return 2
    result = home_access.refresh(path, fetch=lambda family, host: _fake_from(found, family), force=True)
    print({"written": "Address file written.", "unchanged": "Address file already up to date."}.get(result, f"Result: {result}."))
    after, _ = home_access.parse(path.read_text(encoding="utf-8"))
    print(f"Visits from {_families(after)} home address(es) now skip the sign-in. The site keeps the file up to date by itself.")
    return 0


def _fake_from(found, family) -> str:
    """Hand the addresses already found back to refresh(), so Cloudflare is asked only once per family."""
    import socket

    version = 4 if family == socket.AF_INET else 6
    net = found.get(version)
    return f"ip={net.network_address}\n" if net is not None else ""


if __name__ == "__main__":
    raise SystemExit(main())
