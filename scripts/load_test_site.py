"""Act as several people using the site at once, and time every request. Reads pages only (GET); no sign-in, nothing is stored.

    python scripts/load_test_site.py http://127.0.0.1:8001 --people 12 --seconds 60

Each person opens the search page, searches in plain words, opens one of the first decisions with everything the reader asks for,
looks at who cites it, then searches for a case name; between steps they pause for 2 to 6 seconds, as a reader does. No two people
search for the same thing at the same time. `--people 1` gives the numbers to compare with. A person who meets an error goes on
with the next step. A run is stopped early when more than a tenth of the requests fail, so that a struggling site is left alone (a
page the site does not have, 404, is shown but not counted for that).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import time
from collections.abc import Coroutine

import httpx

TOPICS = [
    "officer ignored evidence of risk to children", "best interests of the child", "duty of fairness", "procedural fairness letter not sent",
    "state protection in Mexico", "internal flight alternative not reasonable", "misrepresentation in a study permit application",
    "credibility findings based on minor inconsistencies", "delay in processing a permanent residence application", "removal order deferral",
    "humanitarian and compassionate hardship", "extrinsic evidence not disclosed to applicant", "medical inadmissibility excessive demand",
    "sponsorship of a spouse genuine marriage", "criminal inadmissibility serious criminality", "stay of removal irreparable harm",
    "translation errors at the refugee hearing", "failure to consider country condition documents", "exclusion for war crimes complicity",
    "cessation of refugee status passport", "visa officer did not explain the refusal", "standard of review reasonableness",
    "incompetent counsel at the hearing", "gender based persecution", "sur place claim", "residency obligation appeal", "danger opinion",
    "abuse of process", "work permit labour market impact assessment", "temporary resident permit refused", "bias of the decision maker",
]
NAMES = ["Vavilov", "Baker v Canada", "Kanthasamy", "Khosa", "Dunsmuir", "Mason v Canada", "2019 SCC 65", "Huruglica", "Singh v Canada", "Ezokola", "Chieu", "2015 SCC 61"]
STATS = "/api/about/stats"


class Finished(Exception):
    """The time is up, or too much has failed."""


class Test:
    def __init__(self, base: str, seconds: float, pause: float) -> None:
        self.base, self.ends, self.pause = base, time.time() + seconds, pause
        self.took: dict[str, list[float]] = {}
        self.failed: dict[str, list[str]] = {}
        self.steps: dict[str, list[float]] = {}
        self.stopped = False

    async def get(self, web: httpx.AsyncClient, name: str, path: str, **params: object) -> httpx.Response | None:
        began = time.perf_counter()
        problem, answer = "", None
        try:
            answer = await web.get(self.base + path, params=params or None)
            if answer.status_code >= 400:
                problem = str(answer.status_code)
        except httpx.HTTPError as error:
            problem = type(error).__name__
        self.took.setdefault(name, []).append(time.perf_counter() - began)
        if problem:
            self.failed.setdefault(name, []).append(problem)
            asked = sum(map(len, self.took.values()))
            if asked > 50 and sum(p != "404" for found in self.failed.values() for p in found) > asked / 10:
                self.stopped = True
            return None
        return answer

    async def step(self, name: str, *requests: Coroutine) -> list[httpx.Response | None]:
        if self.stopped or time.time() > self.ends:
            for request in requests:
                request.close()
            raise Finished
        began = time.perf_counter()
        answers = await asyncio.gather(*requests)
        self.steps.setdefault(name, []).append(time.perf_counter() - began)
        if self.pause:
            await asyncio.sleep(random.uniform(0.5, 1.5) * self.pause)
        return answers

    async def search(self, web: httpx.AsyncClient, name: str, query: str) -> list[int]:
        """The list, then its counts, as the page asks for them."""
        found, _ = await self.step(
            name,
            self.get(web, "search list", "/analytics/search/cases", query=query, sort_by="relevance", limit=50, facets=0, citation_stats=0),
            self.get(web, "landmark list", "/api/landmark-cases", q=query),
        )
        ids = [row["case_id"] for row in found.json()["results"]] if found else []
        if ids:
            await self.step(
                name + ": counts",
                self.get(web, "cited-by counts", "/analytics/search/citation-stats", ids=",".join(map(str, ids))),
                self.get(web, "filter counts", "/analytics/search/facets", query=query, facets=0, citation_stats=0),
            )
        return ids

    async def person(self, number: int) -> None:
        topics, names = random.Random(number).sample(TOPICS, len(TOPICS)), random.Random(number).sample(NAMES, len(NAMES))
        async with httpx.AsyncClient(timeout=60, follow_redirects=True, headers={"user-agent": "load-test"}) as web:
            await asyncio.sleep(random.uniform(0, self.pause))
            turn = 0
            while True:
                await self.step("open the search page", *[self.get(web, name, path) for name, path in (
                    ("search page", "/data-explorer?tab=search&group=research"), ("about", STATS), ("about", "/api/about/library"),
                    ("ministers", "/analytics/search/ministers"))])
                await self.step("type a few letters", self.get(web, "tag suggestions", "/analytics/search/tags", q=topics[turn % len(topics)][:5], limit=10))
                ids = await self.search(web, "search by topic", topics[turn % len(topics)])
                if ids:
                    case = random.choice(ids[:10])
                    await self.step("open a decision", *[self.get(web, name, path) for name, path in (
                        ("decision text", f"/cases/{case}/reader-data?evidence=0"), ("decision details", f"/analytics/search/cases/{case}"),
                        ("decision summary", f"/api/cases/{case}/summary"), ("law references", f"/cases/{case}/statute-references"),
                        ("evidence summary", f"/cases/{case}/evidence-summary"))])
                ids = await self.search(web, "search by name", names[turn % len(names)])
                if ids:
                    await self.step("see who cites it", self.get(web, "who cites it", f"/api/citation-intelligence/{ids[0]}/overview"))
                    await self.step("see who cites it: table", self.get(web, "who cites it: table", f"/api/citation-intelligence/{ids[0]}/table"))
                turn += 1


def table(title: str, rows: dict[str, list[float]], failed: dict[str, list[str]]) -> dict[str, dict[str, object]]:
    print(f"\n{title:28}{'times':>7}{'middle':>9}{'19 of 20':>10}{'slowest':>9}  failed")
    out: dict[str, dict[str, object]] = {}
    for name, took in rows.items():
        took = sorted(took)
        most = took[min(len(took) - 1, int(len(took) * 0.95))]
        problems = ", ".join(sorted(set(failed.get(name, []))))
        out[name] = {"times": len(took), "middle": round(statistics.median(took), 2), "p95": round(most, 2), "slowest": round(took[-1], 2), "failed": len(failed.get(name, []))}
        print(f"{name:28}{len(took):>7}{statistics.median(took):>8.2f}s{most:>9.2f}s{took[-1]:>8.2f}s  {len(failed.get(name, [])) or ''} {problems}")
    return out


async def run(test: Test, people: int) -> None:
    done = await asyncio.gather(*[test.person(number) for number in range(people)], return_exceptions=True)
    for problem in done:
        if not isinstance(problem, Finished):
            raise problem


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("site")
    parser.add_argument("--people", type=int, default=12)
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--pause", type=float, default=4, help="average seconds a person waits between steps")
    parser.add_argument("--save", help="also write the numbers to this file")
    args = parser.parse_args()
    if not 1 <= args.people <= 30:
        raise SystemExit("--people must be 1 to 30")
    test = Test(args.site.rstrip("/"), args.seconds, args.pause)
    began = time.time()
    asyncio.run(run(test, args.people))
    asked = sum(map(len, test.took.values()))
    print(f"{args.people} people, {time.time() - began:.0f} s, {asked} requests, {sum(map(len, test.failed.values()))} failed" + (" (STOPPED EARLY)" if test.stopped else ""))
    result = {"people": args.people, "steps": table("what a person waits for", test.steps, {}), "requests": table("request", test.took, test.failed)}
    if args.save:
        with open(args.save, "w", encoding="utf-8") as out:
            json.dump(result, out, indent=1)


if __name__ == "__main__":
    main()
