#!/usr/bin/env python
"""Speed and stability probe for the iLit site (read-only; standard library only).

It signs in the way a member does, then times the pages and calls the visible site uses (Home, Research search, the
reader and its side panels, Citation Intelligence, Workbench reads), tries many users at once, and sends odd input. It
writes nothing to the database: every request is a GET, except the sign-in itself.

    python scripts/speed_probe.py --base http://127.0.0.1:8002 --secret-file C:\\ilit\\claude_test_login.txt \
        --login member --guard-url http://127.0.0.1:8001/health/ready --out-dir D:\\ilit_intake\\speed_2027-01-01

Sign-in: ``--login member`` posts the file's text as the shared/test password to /login and asks not to be recorded in
the usage log; ``--login token`` posts it as the x-ilit-dev-token header to /signin/token. The secret is read from the
file only; it is never printed or saved in the results.

Live guard: while it runs, ``--guard-url`` (normally the live site's /health/ready) is polled every 2 seconds. If three
polls in a row are slower than ``--guard-ms`` or not 200, the probe stops at once and says so. Phases (``--phases``):
single (one user, cold then warm), terms (search timed word by word), ramp (N users at once, browser-like pauses), odd (strange input), repeat (the same
search many times), burst (several sign-ins at once; member login only).
"""

from __future__ import annotations

import argparse
import http.client
import json
import random
import statistics
import sys
import threading
import time
import urllib.parse
from pathlib import Path

QUERIES = [
    "Vavilov", "procedural fairness", "Dunsmuir", "reasonableness", "humanitarian and compassionate",
    "Mason v Canada", "visa officer", "applicant", "2019 FC 1234", "Baker", "credibility", "Charter section 7",
    "Canada (Minister of Citizenship and Immigration) v. Vavilov", "Chieu", "judicial review stay of removal",
]
ODD_QUERIES = [
    "", " ", "a", "é", "\u00c9cole", "x" * 2000, "x " * 3000, "'; DROP TABLE cases; --", '" OR 1=1 --', "%", "%%%%", "_",
    "\\", "\u0000", "\u202e", "😀⚖️", "<script>alert(1)</script>", "../../etc/passwd", "((((", "))))", '"unbalanced',
    "*" * 50, "a AND OR NOT b", "&limit=1", "v.", "2019 FC", "FC FC FC FC FC FC FC FC", "1" * 40, "-1", "NaN",
    "Vavilov " * 200,
]
ODD_PARAMS = [
    "limit=0", "limit=-1", "limit=100000", "limit=abc", "offset=-5", "offset=999999999", "offset=99999999999999999999",
    "year=abc", "year=1800", "year=99999", "year_from=2030&year_to=1990", "sort_by=zzz", "court=XYZ", "court=FC&court=FCA",
    "tags=" + "a," * 400, "facets=maybe", "cites_case_id=-1", "cites_case_id=abc", "search_full_text=true",
]
ODD_IDS = ["0", "-1", "abc", "1.5", "99999999", "9223372036854775807", "9223372036854775808", "1%00", "1;select", "%20"]


class Client:
    """One browser-like user: one kept-open connection and its cookies."""

    def __init__(self, base: str, timeout: float = 60.0):
        u = urllib.parse.urlsplit(base)
        self.https = u.scheme == "https"
        self.host, self.port = u.hostname, u.port or (443 if self.https else 80)
        self.timeout = timeout
        self.cookies: dict[str, str] = {}
        self.conn = None

    def _connect(self):
        cls = http.client.HTTPSConnection if self.https else http.client.HTTPConnection
        self.conn = cls(self.host, self.port, timeout=self.timeout)

    def request(self, method: str, path: str, body: bytes | None = None, headers: dict | None = None):
        """(status, seconds, bytes, body_bytes, response_headers); status 0 = failed to get an answer."""
        h = {"User-Agent": "ilit-speed-probe/1", "Accept": "*/*", "Host": self.host if self.port in (80, 443) else f"{self.host}:{self.port}"}
        if self.cookies:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        h.update(headers or {})
        if body is not None:
            h.setdefault("Content-Type", "application/x-www-form-urlencoded")
        t0 = time.perf_counter()
        for attempt in (0, 1):
            try:
                if self.conn is None:
                    self._connect()
                self.conn.request(method, path, body=body, headers=h)
                r = self.conn.getresponse()
                data = r.read()
                dt = time.perf_counter() - t0
                for v in r.headers.get_all("Set-Cookie") or []:
                    k, _, rest = v.partition("=")
                    val = rest.split(";", 1)[0]
                    if val == "" or "Max-Age=0" in v or "expires=Thu, 01 Jan 1970" in v:
                        self.cookies.pop(k, None)
                    else:
                        self.cookies[k] = val
                if r.headers.get("Connection", "").lower() == "close":
                    self.conn.close(); self.conn = None
                return r.status, dt, len(data), data, r.headers
            except (http.client.HTTPException, OSError) as exc:
                try:
                    self.conn.close()
                except Exception:
                    pass
                self.conn = None
                if attempt == 1 or isinstance(exc, TimeoutError):
                    return 0, time.perf_counter() - t0, 0, repr(exc)[:120].encode(), {}
        return 0, time.perf_counter() - t0, 0, b"", {}

    def get(self, path: str):
        return self.request("GET", path)


def read_secret(path: str) -> str:
    """The password from the file: the text after "password:" if the file has such a line, else its last non-empty line."""
    lines = [ln.strip() for ln in Path(path).read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
    for ln in lines:
        if ln.lower().startswith("password") and ":" in ln:
            return ln.split(":", 1)[1].strip()
    return lines[-1] if lines else ""


def sign_in(c: Client, mode: str, secret: str) -> tuple[bool, str]:
    if mode == "member":
        body = urllib.parse.urlencode({"username": "Claude test", "password": secret, "usage": "no"}).encode()
        st, dt, _, data, hdr = c.request("POST", "/login", body)
        ok = st in (302, 303) and any(k.startswith("ilit_") for k in c.cookies)
        return ok, f"member sign-in {st} in {dt*1000:.0f} ms"
    st, dt, _, data, hdr = c.request("POST", "/signin/token", b"", {"x-ilit-dev-token": secret, "Content-Type": "text/plain"})
    ok = st in (200, 204, 302, 303) and bool(c.cookies)
    return ok, f"token sign-in {st} in {dt*1000:.0f} ms"


class Guard(threading.Thread):
    """Polls the live site's health; sets ``tripped`` if it slows down or fails three times in a row."""

    def __init__(self, url: str | None, limit_ms: float):
        super().__init__(daemon=True)
        self.url, self.limit, self.stop_flag, self.tripped = url, limit_ms / 1000, threading.Event(), threading.Event()
        self.samples: list[tuple[float, float, int]] = []
        self.reason = ""

    def run(self):
        if not self.url:
            return
        c = Client(self.url)
        path = urllib.parse.urlsplit(self.url).path or "/health/ready"
        bad = 0
        while not self.stop_flag.wait(2.0):
            st, dt, *_ = c.get(path)
            self.samples.append((time.time(), dt, st))
            bad = bad + 1 if (st != 200 or dt > self.limit) else 0
            if bad >= 3:
                self.reason = f"live health was slow or failing 3 polls in a row (last {st}, {dt*1000:.0f} ms)"
                self.tripped.set()
                return

    def summary(self, since: float = 0.0) -> dict:
        s = [x for x in self.samples if x[0] >= since]
        if not s:
            return {"polls": 0}
        ts = sorted(x[1] for x in s)
        return {"polls": len(s), "p50_ms": round(statistics.median(ts) * 1000), "max_ms": round(ts[-1] * 1000),
                "non200": sum(1 for x in s if x[2] != 200)}


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    return v[min(len(v) - 1, int(q * len(v)))]


class Recorder:
    def __init__(self):
        self.lock = threading.Lock()
        self.rows: list[tuple[str, int, float, int]] = []   # label, status, seconds, bytes

    def add(self, label: str, res):
        with self.lock:
            self.rows.append((label, res[0], res[1], res[2]))

    def table(self) -> list[dict]:
        by: dict[str, list] = {}
        for label, st, dt, n in self.rows:
            by.setdefault(label, []).append((st, dt, n))
        out = []
        for label, rs in sorted(by.items()):
            ts = [r[1] for r in rs]
            out.append({
                "call": label, "n": len(rs), "p50_ms": round(pct(ts, .5) * 1000), "p95_ms": round(pct(ts, .95) * 1000),
                "max_ms": round(max(ts) * 1000), "kb": round(statistics.median([r[2] for r in rs]) / 1024, 1),
                "errors_5xx": sum(1 for r in rs if r[0] >= 500), "failed": sum(1 for r in rs if r[0] == 0),
                "client_4xx": sum(1 for r in rs if 400 <= r[0] < 500),
                "statuses": {str(k): sum(1 for r in rs if r[0] == k) for k in sorted({r[0] for r in rs})},
            })
        return out


def q(s: str) -> str:
    return urllib.parse.quote(s, safe="")


def find_cases(c: Client, n: int) -> list[int]:
    ids: list[int] = []
    for query in ["Vavilov", "procedural fairness", "visa officer", "Mason", "credibility", "humanitarian", "reasonableness"]:
        for court in ("FC", "FCA", "SCC"):
            st, _, _, data, _ = c.get(f"/analytics/search/cases?query={q(query)}&court={court}&limit=10&facets=0&citation_stats=0")
            if st == 200:
                try:
                    ids += [int(r["case_id"]) for r in json.loads(data).get("results", []) if "case_id" in r]
                except (ValueError, KeyError, TypeError):
                    pass
    seen, out = set(), []
    for i in ids:
        if i not in seen:
            seen.add(i); out.append(i)
    random.shuffle(out)
    return out[:n]


def case_calls(cid: int) -> list[tuple[str, str]]:
    """The reader and its side panels for one case, as the page calls them."""
    return [
        ("reader page", f"/case-reader-ui/{cid}"),
        ("reader data", f"/cases/{cid}/reader-data"),
        ("reader paragraph-assessments", f"/cases/{cid}/paragraph-assessments"),
        ("reader evidence-summary", f"/cases/{cid}/evidence-summary"),
        ("CI overview", f"/api/citation-intelligence/{cid}/overview"),
        ("CI table", f"/api/citation-intelligence/{cid}/table?page=1&page_size=8"),
        ("CI timeline", f"/api/citation-intelligence/{cid}/timeline"),
        ("CI statutes", f"/api/citation-intelligence/{cid}/statutes?limit=8"),
        ("CI courts", f"/api/citation-intelligence/{cid}/courts"),
        ("CI outcomes", f"/api/citation-intelligence/{cid}/outcomes"),
        ("CI similar", f"/citation-map/cases/{cid}/similar?limit=6&min_shared=2"),
        ("CI authority signals", f"/citation-map/cases/{cid}/authority-signals?limit=4&context_limit=1"),
        ("CI neighborhood", f"/citation-map/cases/{cid}/neighborhood?limit=20"),
    ]


SEARCH_CALLS = lambda term: [  # noqa: E731
    ("search (results+facets)", f"/analytics/search/cases?query={q(term)}&limit=50"),
    ("search (results only)", f"/analytics/search/cases?query={q(term)}&limit=50&facets=0&citation_stats=0"),
    ("search suggestions", f"/analytics/search/cases?query={q(term[:6])}&limit=5&facets=0&citation_stats=0&suggest=1"),
    ("search tag suggestions", f"/analytics/search/tags?q={q(term[:5])}&limit=12"),
    ("citation case-name lookup", f"/api/citation-intelligence/cases?title={q(term)}&limit=12"),
    ("citation search", f"/api/citation-intelligence/search?q={q(term)}&limit=12"),
]
PAGE_CALLS = [
    ("Home / research shell", "/data-explorer"), ("Research tab", "/data-explorer?tab=search&group=research"),
    ("search choices (tag)", "/analytics/search/choices?group=tag&q=ref"), ("Workbench page", "/workbench"), ("workbench me", "/workbench/api/me"),
    ("workbench pins", "/workbench/api/pins"), ("workbench cases", "/workbench/api/cases"),
    ("workbench summary", "/workbench/api/summary"), ("saved searches", "/saved-searches"),
    ("about stats", "/api/about/stats"), ("about library", "/api/about/library"), ("version", "/api/version"),
]


def signed_in_client(base, mode, secret) -> Client:
    c = Client(base)
    ok, msg = sign_in(c, mode, secret)
    if not ok:
        raise SystemExit(f"could not sign in again ({msg}); stopping")
    return c


def phase_single(base, mode, secret, rec, ids, rounds):
    c = signed_in_client(base, mode, secret)
    for label, path in PAGE_CALLS:
        for i in range(rounds):
            rec.add(f"{label} [{'cold' if i == 0 else 'warm'}]", c.get(path))
    for term in QUERIES:
        for label, path in SEARCH_CALLS(term):
            for i in range(2):
                rec.add(f"{label} [{'cold' if i == 0 else 'warm'}]", c.get(path))
    for cid in ids[:8]:
        for label, path in case_calls(cid):
            for i in range(2):
                rec.add(f"{label} [{'cold' if i == 0 else 'warm'}]", c.get(path))


def user_flow(base, mode, secret, ids, guard, rec, stop_at, think):
    c = Client(base)
    ok, _ = sign_in(c, mode, secret)
    if not ok:
        rec.add("SIGN-IN FAILED", (0, 0.0, 0))
        return
    rnd = random.Random()
    while time.time() < stop_at and not guard.tripped.is_set():
        def step(label, path):
            rec.add(label, c.get(path))
            if think and not guard.tripped.is_set():
                time.sleep(rnd.uniform(0.3, think))
        step("Home / research shell", "/data-explorer")
        term = rnd.choice(QUERIES)
        for label, path in SEARCH_CALLS(term)[:4]:
            step(label, path)
        cid = rnd.choice(ids)
        for label, path in case_calls(cid):
            step(label, path)
        step("workbench pins", "/workbench/api/pins")
        step("workbench summary", "/workbench/api/summary")


def phase_ramp(base, mode, secret, ids, guard, levels, seconds, think):
    results = []
    for n in levels:
        if guard.tripped.is_set():
            break
        rec, since = Recorder(), time.time()
        stop_at = since + seconds
        threads = [threading.Thread(target=user_flow, args=(base, mode, secret, ids, guard, rec, stop_at, think)) for _ in range(n)]
        for t in threads:
            t.start(); time.sleep(0.2)
        for t in threads:
            t.join(seconds + 120)
        tab = rec.table()
        allts = [r[2] for r in rec.rows if r[1] != 0]
        results.append({"users": n, "requests": len(rec.rows), "p50_ms": round(pct(allts, .5) * 1000), "p95_ms": round(pct(allts, .95) * 1000),
                        "errors_5xx": sum(1 for r in rec.rows if r[1] >= 500), "failed": sum(1 for r in rec.rows if r[1] == 0),
                        "live_health": guard.summary(since), "slowest": sorted(tab, key=lambda r: -r["p95_ms"])[:8]})
        time.sleep(5)
    return results


TERMS = QUERIES + ["immigration", "the", "decision", "officer", "refugee", "Charter", "stay", "visa", "appeal", "PRRA", "Immigration and Refugee Protection Act",
                   "Kanthasamy", "Baker v. Canada", "bias", "delay", "judicial review of a visa officer's decision", "2020 FC", "FC", "SCC", "Federal Court of Appeal"]


def phase_terms(base, mode, secret, rec, times=3):
    """Search timing word by word: which terms are the slow ones (one row per term and call, so the report names them)."""
    c = signed_in_client(base, mode, secret)
    for term in TERMS:
        for label, path in (("results+facets", f"/analytics/search/cases?query={q(term)}&limit=50"),
                            ("results only", f"/analytics/search/cases?query={q(term)}&limit=50&facets=0&citation_stats=0"),
                            ("facets only", f"/analytics/search/facets?query={q(term)}"),
                            ("suggestions", f"/analytics/search/cases?query={q(term[:8])}&limit=5&facets=0&citation_stats=0&suggest=1")):
            for _ in range(times):
                rec.add(f"term {term[:40]!r}: {label}", c.get(path))


def phase_odd(base, mode, secret, ids, rec):
    c = signed_in_client(base, mode, secret)
    for s in ODD_QUERIES:
        for label, path in [("odd search", f"/analytics/search/cases?query={q(s)}&limit=20"),
                            ("odd suggest", f"/analytics/search/cases?query={q(s)}&limit=5&facets=0&citation_stats=0&suggest=1"),
                            ("odd citation search", f"/api/citation-intelligence/search?q={q(s)}&limit=12"),
                            ("odd case-name lookup", f"/api/citation-intelligence/cases?title={q(s)}&limit=12"),
                            ("odd tag suggestions", f"/analytics/search/tags?q={q(s)}&limit=12")]:
            res = c.get(path); rec.add(label, res)
            if res[0] >= 500 or res[0] == 0:
                print(f"  ODD FAIL {label} {s[:30]!r} -> {res[0]} {res[1]*1000:.0f} ms", flush=True)
    for p in ODD_PARAMS:
        res = c.get(f"/analytics/search/cases?query=Vavilov&{p}"); rec.add("odd search parameter", res)
        if res[0] >= 500 or res[0] == 0:
            print(f"  ODD FAIL param {p[:40]!r} -> {res[0]} {res[1]*1000:.0f} ms", flush=True)
    for i in ODD_IDS:
        for label, path in [("odd reader data", f"/cases/{i}/reader-data"), ("odd reader page", f"/case-reader-ui/{i}"),
                            ("odd CI overview", f"/api/citation-intelligence/{i}/overview"), ("odd CI table", f"/api/citation-intelligence/{i}/table?page=1&page_size=8"),
                            ("odd CI timeline", f"/api/citation-intelligence/{i}/timeline")]:
            res = c.get(path); rec.add(label, res)
            if res[0] >= 500 or res[0] == 0:
                print(f"  ODD FAIL {label} id={i!r} -> {res[0]} {res[1]*1000:.0f} ms", flush=True)
    cid = ids[0]
    for p in ["page=0", "page=-1", "page=999999", "page_size=0", "page_size=100000", "page_size=abc", "year=abc"]:
        res = c.get(f"/api/citation-intelligence/{cid}/table?{p}"); rec.add("odd CI table parameter", res)
        if res[0] >= 500 or res[0] == 0:
            print(f"  ODD FAIL CI table {p} -> {res[0]}", flush=True)
    for path in ["/nope", "/%", "/..%2f..%2fetc/passwd", "/data-explorer?tab=" + "x" * 5000, "//", "/workbench/api/pins/abc", "/workbench/api/cases/99999999"]:
        res = c.get(path); rec.add("odd path", res)
        if res[0] >= 500 or res[0] == 0:
            print(f"  ODD FAIL path {path[:40]!r} -> {res[0]}", flush=True)


def phase_repeat(base, mode, secret, rec, times):
    c = signed_in_client(base, mode, secret)
    for i in range(times):                      # the same search over and over, the way someone retyping would
        rec.add("repeat: same search", c.get(f"/analytics/search/cases?query={q('procedural fairness')}&limit=50"))
    for i in range(times):                      # a quick burst of different words, as typing in the box does
        rec.add("repeat: typing suggestions", c.get(f"/analytics/search/cases?query={q('procedural fairness'[:3 + i % 12])}&limit=5&facets=0&citation_stats=0&suggest=1"))


def phase_burst(base, secret, n):
    out = []
    lock = threading.Lock()

    def one():
        c = Client(base)
        ok, msg = sign_in(c, "member", secret)
        with lock:
            out.append((ok, msg))

    ts = [threading.Thread(target=one) for _ in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(120)
    return {"tried": n, "signed_in": sum(1 for o in out if o[0]), "messages": sorted(m for _, m in out)}


def write_markdown(result: dict, path: Path) -> None:
    """A short readable summary beside the JSON: slowest calls single-user, the ramp table, and every 5xx or failed call."""
    L = [f"# Speed and stability probe of {result['base']}", "", f"Started {result['started']}, finished {result.get('finished', '')}. {result.get('sign_in', '')}.", ""]
    if result.get("stopped_early"):
        L += [f"**Stopped early: {result['stopped_early']}**", ""]
    single = result["phases"].get("single")
    if single:
        L += ["## One user, slowest calls (ms)", "", "| call | n | p50 | p95 | max | KB | statuses |", "|---|---|---|---|---|---|---|"]
        for r in sorted(single, key=lambda r: -r["p50_ms"])[:25]:
            L.append(f"| {r['call']} | {r['n']} | {r['p50_ms']} | {r['p95_ms']} | {r['max_ms']} | {r['kb']} | {r['statuses']} |")
        L.append("")
    ramp = result["phases"].get("ramp")
    if ramp:
        L += ["## Many users at once", "", "| users | requests | p50 ms | p95 ms | 5xx | failed | live health p50 / max ms |", "|---|---|---|---|---|---|---|"]
        for r in ramp:
            h = r["live_health"]
            L.append(f"| {r['users']} | {r['requests']} | {r['p50_ms']} | {r['p95_ms']} | {r['errors_5xx']} | {r['failed']} | {h.get('p50_ms', '-')} / {h.get('max_ms', '-')} |")
        for r in ramp:
            L += ["", f"Slowest calls at {r['users']} users: " + "; ".join(f"{x['call']} p95 {x['p95_ms']} ms" for x in r["slowest"][:5])]
        L.append("")
    terms = result["phases"].get("terms")
    if terms:
        L += ["## Search by term, slowest first (ms)", "", "| term and call | n | p50 | max | statuses |", "|---|---|---|---|---|"]
        for r in sorted(terms, key=lambda r: -r["p50_ms"])[:30]:
            L.append(f"| {r['call']} | {r['n']} | {r['p50_ms']} | {r['max_ms']} | {r['statuses']} |")
        L.append("")
    for name in ("odd", "repeat"):
        rows = result["phases"].get(name)
        if rows:
            bad = [r for r in rows if r["errors_5xx"] or r["failed"]]
            L += [f"## {name}: {sum(r['n'] for r in rows)} requests, {sum(r['errors_5xx'] for r in rows)} server errors, {sum(r['failed'] for r in rows)} no answer", ""]
            for r in bad:
                L.append(f"- {r['call']}: {r['errors_5xx']} server errors, {r['failed']} no answer, max {r['max_ms']} ms")
            L.append("")
    if "burst" in result["phases"]:
        L += ["## Sign-in burst", "", json.dumps(result["phases"]["burst"]), ""]
    path.write_text("\n".join(L), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, help="site to test, e.g. http://127.0.0.1:8002 or https://dev.ilit.ca")
    ap.add_argument("--secret-file", required=True)
    ap.add_argument("--login", choices=["member", "token"], default="member")
    ap.add_argument("--guard-url", default="", help="the live site's /health/ready, polled while testing")
    ap.add_argument("--guard-ms", type=float, default=2500)
    ap.add_argument("--phases", default="single,ramp,odd,repeat")
    ap.add_argument("--levels", default="1,3,6,12")
    ap.add_argument("--seconds", type=int, default=60, help="how long each ramp level runs")
    ap.add_argument("--think", type=float, default=2.0, help="longest pause between a user's steps, seconds")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--cases", type=int, default=30)
    ap.add_argument("--burst", type=int, default=6)
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args(argv)
    secret = read_secret(a.secret_file)
    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
    guard = Guard(a.guard_url or None, a.guard_ms); guard.start()
    result: dict = {"base": a.base, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "phases": {}}
    c = Client(a.base)
    ok, msg = sign_in(c, a.login, secret)
    print(msg, flush=True)
    result["sign_in"] = msg
    if not ok:
        print("Could not sign in; stopping (not retrying, to keep the wrong-password brake clear).")
        guard.stop_flag.set()
        (out / "speed_probe.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
        return 2
    ids = find_cases(c, a.cases)
    print(f"{len(ids)} sample cases", flush=True)
    result["sample_cases"] = len(ids)
    phases = a.phases.split(",")
    if "single" in phases and not guard.tripped.is_set():
        rec = Recorder(); phase_single(a.base, a.login, secret, rec, ids, a.rounds)
        result["phases"]["single"] = rec.table(); print("single done", flush=True)
    if "ramp" in phases and ids:
        result["phases"]["ramp"] = phase_ramp(a.base, a.login, secret, ids, guard, [int(x) for x in a.levels.split(",")], a.seconds, a.think)
        print("ramp done", flush=True)
    if "odd" in phases and ids and not guard.tripped.is_set():
        rec = Recorder(); phase_odd(a.base, a.login, secret, ids, rec)
        result["phases"]["odd"] = rec.table(); print("odd done", flush=True)
    if "terms" in phases and not guard.tripped.is_set():
        rec = Recorder(); phase_terms(a.base, a.login, secret, rec)
        result["phases"]["terms"] = rec.table(); print("terms done", flush=True)
    if "repeat" in phases and not guard.tripped.is_set():
        rec = Recorder(); phase_repeat(a.base, a.login, secret, rec, 30)
        result["phases"]["repeat"] = rec.table(); print("repeat done", flush=True)
    if "burst" in phases and a.login == "member" and not guard.tripped.is_set():
        result["phases"]["burst"] = phase_burst(a.base, secret, a.burst); print("burst done", flush=True)
    guard.stop_flag.set()
    result["live_guard"] = guard.summary()
    result["stopped_early"] = guard.reason if guard.tripped.is_set() else ""
    result["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    (out / "speed_probe.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    write_markdown(result, out / "speed_probe.md")
    print(json.dumps({k: v for k, v in result.items() if k != "phases"}, indent=1))
    if result["stopped_early"]:
        print("STOPPED EARLY:", result["stopped_early"])
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
