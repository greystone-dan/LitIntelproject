"""Pages for often-cited decisions the library does not hold: one case (``/cited-case/<slug>``) and the list of all of them.

Drawn on the server from ``backend/landmark_cases.py``; filters, sorting and pages are plain links, so the pages work without scripts.
"""

from __future__ import annotations

import re
from html import escape
from typing import Any
from urllib.parse import urlencode

from .. import site_view
from ..landmark_cases import COURT_NAMES

RESULT_NAMES = {"won": "Government won", "lost": "Individual won", "mixed": "Mixed outcome", "unknown": "Outcome not classified"}
SORT_NAMES = {"newest": "Newest first", "oldest": "Oldest first", "mentions": "Most mentions"}
_CANLII_FOLDERS = {"Federal Court": "fct", "Federal Court of Appeal": "fca"}

_STYLE = """
:root{--bg:#f3f5f7;--surface:#ffffff;--border:#cdd5dc;--ink:#1c2630;--teal:#1b4f8f;--tint:#eef4f2}
*{box-sizing:border-box}html,body{margin:0;min-height:100%}
body{background:var(--bg);color:var(--ink);font:16px/1.55 "IBM Plex Sans",sans-serif}
a{color:var(--teal)}:focus-visible{outline:2px solid var(--teal);outline-offset:2px}
.topbar{display:flex;align-items:center;flex-wrap:wrap;gap:16px;min-height:68px;padding:10px 28px;border-bottom:1px solid var(--border);background:var(--surface)}
.brand{margin-right:auto;display:flex;align-items:baseline;gap:14px;color:inherit;text-decoration:none}
.brand-name{font:700 28px/1 "Newsreader",serif}.brand-sub{font-size:16px}
.topnav{display:flex;gap:8px}.topnav a{padding:10px 16px;border-radius:2px;color:var(--ink);font-size:16px;font-weight:600;text-decoration:none}
.topnav a.active{background:var(--ink);color:#fff}
main{max-width:1080px;margin:0 auto;padding:32px 28px 64px}
h1{margin:0;font:600 36px/1.15 "Newsreader",serif}h2{margin:0;font:600 24px/1.25 "Newsreader",serif}
.cites{margin:8px 0 0;font-size:17px}.note{margin:18px 0 0;max-width:760px}
.facts{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:0 48px;margin:28px 0 36px;padding:22px 26px;background:var(--surface);border:1px solid var(--border)}
.facts p{margin:4px 0 0}.facts h2{font-size:21px}
.out{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:6px 14px;align-items:center;margin-top:12px}
.out i{display:block;height:12px;background:var(--teal);min-width:2px}.out b{font-weight:600;text-align:right}
.years{display:flex;align-items:flex-end;gap:2px;height:104px;margin-top:12px;border-bottom:1px solid var(--ink)}
.years a{flex:1 1 0;min-width:0;height:100%;display:flex;align-items:flex-end}.years i{display:block;width:100%;background:var(--teal)}
.years a:hover i,.years a:focus-visible i,.years a.on i{background:var(--ink)}
.ends{display:flex;justify-content:space-between;margin-top:4px}
.bar{display:flex;flex-wrap:wrap;gap:8px 28px;padding:12px 0;border-top:2px solid var(--ink);border-bottom:1px solid var(--border)}
.bar span{font-weight:600;margin-right:8px}.bar a{margin-right:12px;text-underline-offset:3px}.bar a.on{color:var(--ink);font-weight:700;text-decoration:none}
.row{padding:20px 0;border-bottom:1px solid var(--border)}
.row h3{margin:0;font:600 21px/1.3 "Newsreader",serif}.row h3 a{color:var(--ink);text-decoration:none}.row h3 a:hover{text-decoration:underline}
.row p{margin:4px 0 0}.row .said{margin-top:10px;padding-left:16px;border-left:3px solid var(--border);max-width:860px;overflow-wrap:anywhere}
mark{background:#f3e3ae;color:inherit;padding:1px 0}
.pager{display:flex;gap:20px;align-items:baseline;padding-top:20px}
table{width:100%;border-collapse:collapse;margin-top:16px;background:var(--surface);border:1px solid var(--border)}
th,td{padding:10px 16px;text-align:left;border-bottom:1px solid var(--border);vertical-align:top}th{border-bottom:2px solid var(--ink)}
td:nth-child(2){white-space:nowrap}td:last-child,th:last-child{text-align:right;white-space:nowrap}td a{font-weight:600}
.filter{width:420px;max-width:100%;margin-top:22px;padding:11px 14px;font:inherit;background:#fff;border:1px solid var(--border);border-radius:2px}
@media(max-width:760px){.topbar{padding:10px 16px}.brand-sub{display:none}.topnav a{padding:8px 10px}main{padding:24px 16px 48px}h1{font-size:29px}
.facts{grid-template-columns:minmax(0,1fr);gap:24px;padding:18px}td:nth-child(2),th:nth-child(2){display:none}th,td{padding:10px}}
"""


from .ilit_style import style_tag


def _shell(title: str, body: str, style: str = "") -> str:
    workbench = "" if site_view.is_demo_closed("/workbench") and not site_view.is_full_view() else '<a href="/workbench">Workbench</a>'
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{escape(title)} | iLIT</title><link rel="stylesheet" href="/fonts/fonts-892db3.css"><style>{_STYLE}{style}</style>{style_tag()}</head><body>'
        '<header class="topbar"><a class="brand" href="/data-explorer?tab=about" aria-label="iLIT, back to Home"><span class="brand-name">iLit</span>'
        '<span class="brand-sub">Immigration Litigation Intelligence Tool</span></a><nav class="topnav" aria-label="Primary navigation">'
        f'<a href="/data-explorer?tab=about">Home</a><a href="/data-explorer?tab=search" class="active">Research</a>{workbench}</nav></header>'
        f"<main>{body}</main></body></html>"
    )


def canlii_url(case: dict[str, Any]) -> str | None:
    """CanLII's page for the case, when a citing decision printed its CanLII number and the court is known."""
    folder = _CANLII_FOLDERS.get(case["court"] or "")
    for citation in case["citations"]:
        match = re.fullmatch(r"(\d{4}) CanLII (\d+)", citation)
        if match and folder:
            name = f"{match[1]}canlii{match[2]}"
            return f"https://www.canlii.org/en/ca/{folder}/doc/{match[1]}/{name}/{name}.html"
    return None


def _plural(count: int, one: str, many: str) -> str:
    return f"{count:,} {one if count == 1 else many}"


def _row(row: dict[str, Any]) -> str:
    place = f"&amp;paragraph={row['paragraph']}" if row["paragraph"] else ""
    about = [row["citation"], COURT_NAMES.get(row["court"], row["court"]), str(row["date"] or ""), RESULT_NAMES[row["result"] or "unknown"]]
    if row["mentions"] > 1:
        about.append(f"{row['mentions']} mentions")
    said = ""
    if row["before"] or row["cited"]:
        number = f"<b>Paragraph {row['paragraph']}</b> " if row["paragraph"] else ""
        said = f'<p class="said">{number}{escape(row["before"])}<mark>{escape(row["cited"])}</mark>{escape(row["after"])}</p>'
    return (
        f'<article class="row"><h3><a href="/data-explorer?tab=search&amp;case_id={row["case_id"]}{place}">{escape(row["title"] or "Decision")}</a></h3>'
        f"<p>{escape(' · '.join(part for part in about if part))}</p>{said}</article>"
    )


def cited_case_html(data: dict[str, Any]) -> str:
    case, filters = data["case"], data["filters"]

    def link(**changes: Any) -> str:
        kept = {k: v for k, v in {**filters, "page": None, **changes}.items() if v and not (k == "sort" and v == "newest")}
        return escape(case["url"] + ("?" + urlencode(kept) if kept else "") + "#citing")

    def choice(key: str, value: Any, label: str) -> str:
        on = (filters[key] or "") == (value or "")
        return f'<a href="{link(**{key: value})}"{" class=on aria-current=true" if on else ""}>{escape(label)}</a>'

    about = " · ".join(escape(part) for part in [case["court"] or "", str(case["year"] or ""), *case["citations"]] if part)
    source = canlii_url(case)
    read = f' <a href="{escape(source)}" target="_blank" rel="noopener noreferrer">Read it on CanLII</a>' if source else ""
    total = case["cited_by"]
    results = {key: count for key, count in data["results"].items() if count}
    widest = max(results.values(), default=1)
    outcomes = "".join(
        f'<span>{RESULT_NAMES[key]}</span><i style="width:{100 * count / widest:.1f}%"></i><b>{count:,}</b>' for key, count in results.items()
    )
    years, most = data["years"], max((count for _, count in data["years"]), default=1)
    bars = "".join(
        f'<a href="{link(year=None if filters["year"] == year else year)}" title="{year}: {_plural(count, "decision", "decisions")}" aria-label="{year}: {_plural(count, "decision", "decisions")}"'
        f'{" class=on" if filters["year"] == year else ""}><i style="height:{100 * count / most:.1f}%"></i></a>'
        for year, count in years
    )
    timeline = (
        f'<div><h2>By year</h2><div class="years">{bars}</div><div class="ends"><span>{years[0][0]}</span><span>{years[-1][0]}</span></div></div>' if years else ""
    )
    courts = "".join(choice("court", court, f"{COURT_NAMES[court]} {count:,}") for court, count in data["courts"])
    picked = f'<div><span>Year</span>{filters["year"]} <a href="{link(year=None)}">All years</a></div>' if filters["year"] else ""
    rows = "".join(_row(row) for row in data["rows"]) or '<p class="row">No decision matches these choices.</p>'
    pager = ""
    if data["pages"] > 1:
        back = f'<a href="{link(page=data["page"] - 1)}">Previous</a>' if data["page"] > 1 else ""
        onward = f'<a href="{link(page=data["page"] + 1)}">Next</a>' if data["page"] < data["pages"] else ""
        pager = f'<nav class="pager" aria-label="Pages">{back}<span>Page {data["page"]} of {data["pages"]}</span>{onward}</nav>'
    body = (
        f'<h1>{escape(case["name"])}</h1><p class="cites">{about}</p>'
        f'<p class="note">iLit does not hold the text of this decision. This page shows the decisions in the library that cite it and what each one says about it.{read}</p>'
        f'<section class="facts"><div><h2>Cited by {_plural(total, "decision", "decisions")}</h2><div class="out">{outcomes}</div>'
        f'<p>The outcome is that of the citing decision as a whole.</p></div>{timeline}</section>'
        f'<h2 id="citing">{"Decisions that cite it" if data["total"] == total else f"{data['total']:,} of {total:,} decisions"}</h2>'
        f'<div class="bar" style="margin-top:12px"><div><span>Court</span>{choice("court", "", "All")}{courts}</div>'
        f'<div><span>Outcome</span>{choice("result", "", "All")}{"".join(choice("result", key, RESULT_NAMES[key]) for key in results)}</div>'
        f'<div><span>Sort</span>{"".join(choice("sort", key, label) for key, label in SORT_NAMES.items())}</div>{picked}</div>'
        f'{rows}{pager}<p style="margin-top:32px"><a href="/cited-case">All often-cited cases that are not in the library</a></p>'
    )
    return _shell(case["name"], body)


def cited_cases_html(cases: list[dict[str, Any]]) -> str:
    rows = "".join(
        f'<tr><td><a href="{escape(c["url"])}">{escape(c["name"])}</a></td><td>{escape(c["court"] or "")}</td><td>{c["year"] or ""}</td><td>{c["cited_by"]:,}</td></tr>'
        for c in cases
    )
    body = (
        "<h1>Often-cited cases that are not in the library</h1>"
        f'<p class="note">iLit holds Federal Court and Federal Court of Appeal decisions from 2001 on. These {len(cases):,} cases, almost all of them older, are cited '
        "by decisions in the library but their text is not here. Each page lists the decisions that cite the case and what they say about it.</p>"
        '<input class="filter" type="search" id="find" placeholder="Filter by name" aria-label="Filter by name">'
        f"<table><thead><tr><th>Case</th><th>Court</th><th>Year</th><th>Cited by</th></tr></thead><tbody>{rows}</tbody></table>"
        "<script>document.getElementById('find').addEventListener('input',e=>{const q=e.target.value.trim().toLowerCase();"
        "document.querySelectorAll('tbody tr').forEach(r=>{r.hidden=!r.cells[0].textContent.toLowerCase().includes(q)})})</script>"
    )
    return _shell("Often-cited cases that are not in the library", body)
