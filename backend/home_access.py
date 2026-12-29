"""Home network access: visitors from the owner's home internet address skip the site login.

Daniel's call (2026-12-29): visits from his home network, including Claude working on his PC, go straight in without the
sign-in page. Visitors from anywhere else still see it.

The address list is a plain text file on the site's computer, never in the repository (the repository is public):
``data/home_access/addresses.txt`` in the site folder (git ignores ``data/home_access/``), or the file named by
``ILIT_HOME_ACCESS_FILE``. One address or network per line (``81.2.69.142`` or ``2a02:c7c:1234:5600::/64``); ``#`` starts
a comment. ``scripts/set_home_address.py`` writes it. No file, an empty file, or no usable line: nobody skips the login.

How the visitor's address is known. The site sits behind the Cloudflare tunnel, which runs on the same computer: every
real visit arrives from this machine (a loopback address) carrying ``CF-Connecting-IP``, which Cloudflare sets at its
edge to the address the visit came from. So the header is believed only when the connection itself comes from this
machine. A connection from anywhere else is judged by its own address, which cannot be faked over TCP, and is let in
only if the header names that same address. (uvicorn's proxy-header handling may already have put the last
``X-Forwarded-For`` entry, which Cloudflare appends, in place of the tunnel's address; the same rule covers that: both
come from Cloudflare and must agree.) A visit with no header, or a header that is not one address, is not let in: a
program on the site's computer that connects to it directly must still sign in like anyone else.

What skipping the login gives: the same as a signed-in member (the research demo view, the Workbench by typed name, the
bug button). Not the owner's full view: that still needs the PIN sign-in. Home visits are written to the usage log as
"home" (see ``usage_log.py``).

Lines that are not addresses, private or local addresses (they could never be a Cloudflare visitor), and networks wider
than a /24 (IPv4) or a /48 (IPv6) are ignored, so a typo cannot open the site to a whole provider.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_FILE = Path(__file__).resolve().parent.parent / "data" / "home_access" / "addresses.txt"
LABEL = "home"
RECHECK_SECONDS = 10          # the file is looked at again at most this often, so an update needs no restart
_MIN_PREFIX = {4: 24, 6: 48}

Network = ipaddress.IPv4Network | ipaddress.IPv6Network
_lock = threading.Lock()
_cache: dict = {"path": None, "mtime": None, "checked": 0.0, "networks": ()}


def address_file() -> Path:
    raw = os.getenv("ILIT_HOME_ACCESS_FILE", "").strip()
    return Path(raw) if raw else DEFAULT_FILE


def parse_line(line: str) -> Network | None:
    """The network a line names, or None when it is blank, a comment, not an address, local/private, or too wide."""
    text = line.split("#", 1)[0].strip()
    if not text:
        return None
    try:
        net = ipaddress.ip_network(text, strict=False)
    except ValueError:
        return None
    if net.version == 6 and net.network_address.ipv4_mapped is not None and net.prefixlen >= 96:
        net = ipaddress.ip_network(f"{net.network_address.ipv4_mapped}/{net.prefixlen - 96}", strict=False)
    if net.prefixlen < _MIN_PREFIX[net.version]:
        return None
    first = net.network_address
    if first.is_private or first.is_loopback or first.is_link_local or first.is_multicast or first.is_unspecified or first.is_reserved:
        return None
    return net


def parse(text: str) -> tuple[tuple[Network, ...], int]:
    """(usable networks, number of lines ignored that were not blank or comments)."""
    networks: list[Network] = []
    ignored = 0
    for line in text.splitlines():
        if not line.split("#", 1)[0].strip():
            continue
        net = parse_line(line)
        if net is None:
            ignored += 1
        elif net not in networks:
            networks.append(net)
    return tuple(networks), ignored


def networks() -> tuple[Network, ...]:
    """The home networks from the file, re-read when the file changes (looked at no more than every few seconds)."""
    path = address_file()
    now = time.monotonic()
    with _lock:
        if _cache["path"] == path and now - _cache["checked"] < RECHECK_SECONDS:
            return _cache["networks"]
        _cache["checked"] = now
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            mtime = None
        if _cache["path"] == path and _cache["mtime"] == mtime:
            return _cache["networks"]
        found: tuple[Network, ...] = ()
        if mtime is not None:
            try:
                found, ignored = parse(path.read_text(encoding="utf-8-sig", errors="replace")[:20000])
                if ignored:   # never the line itself: it may hold an address
                    logger.warning("home access: %d line(s) in the address file ignored", ignored)
            except OSError:
                found = ()
        _cache.update(path=path, mtime=mtime, networks=found)
        return found


def _peer(request) -> str:
    return request.client.host if getattr(request, "client", None) else ""


def visitor_address(request) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """The address a visit came from, or None when it cannot be told safely (see the module note)."""
    peer = _plain(_peer(request))
    raw = (request.headers.get("cf-connecting-ip") or "").strip()
    header = _plain(raw) if raw and "," not in raw else None
    if peer is None or header is None:          # every real visit comes through Cloudflare and carries the header
        return None
    if peer.is_loopback:                        # the tunnel on this machine: Cloudflare's header is the visitor
        return header
    # Not this machine. Either a direct connection (its own address counts, the header is the visitor's to fake) or
    # uvicorn has already put the last X-Forwarded-For entry, which Cloudflare adds, in place of the tunnel's address.
    # Both must name the same address, so neither header alone can let anyone in.
    return peer if peer == header else None


def _plain(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        addr = ipaddress.ip_address(text)
    except ValueError:
        return None
    if addr.version == 6 and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return addr


def is_home(request) -> bool:
    """True when the visit comes from an address in the home list. False whenever anything is missing or unclear."""
    nets = networks()
    if not nets:
        return False
    addr = visitor_address(request)
    if addr is None or addr.is_loopback:
        return False
    return any(addr.version == net.version and addr in net for net in nets)


def reset_cache() -> None:
    with _lock:
        _cache.update(path=None, mtime=None, checked=0.0, networks=())


# ------------------------------------------------------------------------------------------------ keeping it up to date
# A home internet address changes now and then (a modem restart, the provider). The site runs on a computer in the home,
# so its own public address, as Cloudflare sees it, is the home address. ``scripts/set_home_address.py`` asks Cloudflare
# for it (``https://www.ilit.ca/cdn-cgi/trace``, answered by Cloudflare itself, not by this site) once over IPv4 and once
# over IPv6 and writes the file. A file it wrote starts with AUTO_MARK; for such a file the running site asks again every
# REFRESH_SECONDS and rewrites it when the address has changed, so nobody has to. A file written by hand (no mark) is never
# touched. If Cloudflare cannot be reached, the file is left as it is. An address seen through Cloudflare WARP or Gateway
# (a VPN) is never taken. Each change is logged (never the address); more than MAX_AUTO_CHANGES in 24 hours pauses the
# automatic update, keeping the last addresses, until someone runs the script by hand.
#
# If the site's computer is ever moved off the home network (to an office, or to IT hosting), delete the file: with the
# mark, the site would otherwise let in the new network it sits on.

AUTO_MARK = "# auto: written by scripts/set_home_address.py; the site keeps it up to date"
REFRESH_SECONDS = 15 * 60
TRACE_PATH = "/cdn-cgi/trace"


def trace_host() -> str:
    return os.getenv("ILIT_HOME_ACCESS_TRACE_HOST", "").strip() or "www.ilit.ca"


def _fetch_trace(family: int, host: str, timeout: float = 8.0) -> str:
    """Cloudflare's trace page for ``host``, fetched over one address family (IPv4 or IPv6) only."""
    import http.client
    import socket
    import ssl

    class _Conn(http.client.HTTPSConnection):
        def connect(self):  # same as the parent, with the address family fixed
            af, kind, proto, _, addr = socket.getaddrinfo(self.host, self.port, family, socket.SOCK_STREAM)[0]
            sock = socket.socket(af, kind, proto)
            sock.settimeout(self.timeout)
            try:
                sock.connect(addr)
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
            except Exception:
                sock.close()
                raise

    conn = _Conn(host, 443, timeout=timeout, context=ssl.create_default_context())
    try:
        conn.request("GET", TRACE_PATH, headers={"User-Agent": "ilit-home-access", "Connection": "close"})
        response = conn.getresponse()
        return response.read(8192).decode("ascii", "replace") if response.status == 200 else ""
    finally:
        conn.close()


def home_networks_now(fetch=None, notes: list[str] | None = None) -> dict[int, Network]:
    """{4: network, 6: network} for this computer's public address(es), as Cloudflare sees them. IPv6 is widened to its /64
    (one home network); IPv4 is the single address. A family that cannot be reached, or answers something unusable, is left out.
    So is a family whose trace says the visit went through Cloudflare WARP or Gateway (a VPN): that exit address is shared
    with strangers. ``notes`` collects "vpn" for each family left out for that reason."""
    import socket

    fetch = fetch or _fetch_trace
    found: dict[int, Network] = {}
    for version, family in ((4, socket.AF_INET), (6, socket.AF_INET6)):
        try:
            text = fetch(family, trace_host())
        except Exception:
            continue
        fields = dict(row.split("=", 1) for row in text.splitlines() if "=" in row)
        if fields.get("warp", "off").strip() not in ("", "off") or fields.get("gateway", "off").strip() not in ("", "off"):
            if notes is not None:
                notes.append("vpn")
            continue
        line = fields.get("ip", "").strip()
        net = parse_line(f"{line}/{32 if version == 4 else 64}") if line and "/" not in line else None
        if net is not None and net.version == version:
            found[version] = net
    return found


PAUSED_MARK = "# auto paused: the address changed too often; run scripts/set_home_address.py by hand to look again"
CHANGES_PREFIX = "# auto changes:"
MAX_AUTO_CHANGES = 4          # automatic rewrites allowed in any 24 hours; one more pauses the automatic update
_DAY = 24 * 3600


def _changes(text: str | None) -> list[int]:
    for row in (text or "").splitlines():
        if row.startswith(CHANGES_PREFIX):
            return [int(t) for t in row[len(CHANGES_PREFIX):].split() if t.isdigit()]
    return []


def render(nets: dict[int, Network], changes: list[int] | None = None, mark: str = AUTO_MARK) -> str:
    rows = [mark]
    if changes:
        rows.append(f"{CHANGES_PREFIX} {' '.join(str(t) for t in changes)}")
    rows += [str(nets[v]) for v in (4, 6) if v in nets]
    return "\n".join(rows) + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    with _lock:
        _cache["checked"] = 0.0


def refresh(path: Path | None = None, fetch=None, force: bool = False, now: float | None = None) -> str:
    """Bring the file up to date. Returns "written", "unchanged", "manual" (a hand-written or paused file: not touched),
    "unreachable" (no usable address: not touched), or "paused" (a fifth automatic change in 24 hours: the addresses are
    left as they were and the automatic update stops until the script is run by hand). ``force`` (the script, run by hand)
    writes even over a hand-written, paused or missing file and starts the change count again."""
    path = path or address_file()
    now = time.time() if now is None else now
    try:
        current = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        current = None
    auto = current is not None and current.startswith(AUTO_MARK)
    if not force and not auto:
        return "manual"
    found = home_networks_now(fetch)
    if not found:
        return "unreachable"
    old, _ = parse(current) if auto else ((), 0)
    for net in old:   # a family not reachable this time keeps its last known network
        found.setdefault(net.version, net)
    old_nets = {net.version: net for net in old}
    if auto and found == old_nets and not force:
        return "unchanged"
    if force:
        text = render(found)
        if text == current:
            return "unchanged"
        _write(path, text)
        logger.warning("home access: address file written by hand")   # never the address itself
        return "written"
    changes = [t for t in _changes(current) if now - t < _DAY] + [int(now)]
    if len(changes) > MAX_AUTO_CHANGES:
        _write(path, render(old_nets, _changes(current), mark=PAUSED_MARK))
        logger.warning("home access: address changed %d times in 24 hours; automatic update paused, run "
                       "scripts/set_home_address.py by hand", len(changes))
        return "paused"
    _write(path, render(found, changes))
    logger.warning("home access: home address changed (%d automatic change(s) in 24 hours); file updated", len(changes))
    return "written"


_refresher = {"started": False}


def start_refresher() -> None:
    """Started once with the site. Does nothing unless the address file carries AUTO_MARK when it wakes."""
    if _refresher["started"] or os.getenv("ILIT_HOME_ACCESS_AUTO", "1").strip().lower() in {"0", "false", "no", "off"}:
        return
    _refresher["started"] = True

    def loop() -> None:
        wait = 60                     # first look a minute after the site starts, then every REFRESH_SECONDS
        while True:
            time.sleep(wait)
            wait = REFRESH_SECONDS
            try:
                refresh()
            except Exception:
                logger.warning("home access: refresh failed", exc_info=False)

    threading.Thread(target=loop, name="home-access-refresh", daemon=True).start()
