"""Pages for points of law: the search (``/points-of-law``) and one point (``/points-of-law/<decision>/<paragraph>``).

Drawn on the server from ``backend/points_of_law.py``; the orders, sides and pages are plain links, so the pages work without scripts.
"""

from __future__ import annotations

import re
from datetime import date
from html import escape
from typing import Any
from urllib.parse import urlencode

from ..appeal_history import note_for_cited
from ..landmark_cases import COURT_NAMES
from ..points_of_law import MAX_FOUND, REVIEW_BEFORE_VAVILOV
from .cited_case import _plural, _shell

SORT_NAMES = {"match": "Best match", "government": "Government wins more than usual", "individual": "Individual wins more than usual", "cited": "Most cited", "recent": "Most cited lately"}
SIDE_NAMES = {"won": "Government won", "lost": "Individual won", "other": "Divided or not classified"}
EXAMPLES = ("best interests of the child", "misrepresentation innocent mistake", "police would not help them", "new evidence at the RAD", "delay in claiming", "gender guidelines", "vacating refugee status")
_LEAD = "Type an issue to see what the courts have said about it: the statement in a judge's own words, the paragraph it comes from, how many Federal Court immigration rulings rely on that paragraph, and who won them."

_STYLE = """
.find{display:flex;gap:10px;margin:22px 0 0;max-width:860px}.find input{flex:1;min-width:0;padding:13px 16px;font:inherit;font-size:18px;background:#fff;border:1px solid var(--ink);border-radius:5px}
.find button{padding:0 24px;font:inherit;font-weight:600;color:#fff;background:var(--ink);border:0;border-radius:5px;cursor:pointer}
.try{margin:12px 0 0}.try a{margin-right:16px;white-space:nowrap}
.list{margin-top:34px}.list>h2{margin-bottom:12px}
.rule{border-top:2px solid var(--ink)}.point{display:grid;grid-template-columns:minmax(0,1fr) 330px;gap:8px 40px;padding:24px 0;border-bottom:1px solid var(--border)}
.point h3{margin:0;font:500 21px/1.4 "Newsreader",serif}.point h3 a{color:var(--ink);text-decoration:none}.point h3 a:hover{text-decoration:underline}
.point p{margin:8px 0 0}.split{margin:0}.split .count{margin:0 0 8px;font-weight:600}
.split i{display:flex;height:12px;background:#b4632a}.split i b{display:block;background:var(--teal)}
.split .who{display:flex;flex-wrap:wrap;justify-content:space-between;gap:0 12px;margin-top:6px}.warn{color:#9b1c1c;font-weight:600}.split .none{height:auto;background:none;font-style:normal}
blockquote{margin:14px 0 0;padding:20px 26px;background:var(--surface);border:1px solid var(--border);font:18px/1.6 "Newsreader",serif;overflow-wrap:anywhere}
.head{display:grid;grid-template-columns:minmax(0,1fr) 330px;gap:20px 40px;align-items:start}.head h1{font-size:30px;line-height:1.3;font-weight:500}
section{margin-top:40px}.ways{margin:12px 0 0;padding:0;list-style:none}.ways li{padding:12px 0;border-bottom:1px solid var(--border)}
.sides{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:0 48px;margin-top:14px}.sides h3{margin:0;padding-bottom:8px;font:600 21px/1.3 "Newsreader",serif;border-bottom:4px solid var(--teal)}
.sides .lost h3{border-color:#b4632a}.sides .row h4,.one .row h4{margin:0;font:600 17px/1.35 "IBM Plex Sans",sans-serif}.sides .row{padding:16px 0}
@media(max-width:760px){.point,.head,.sides{grid-template-columns:minmax(0,1fr)}.sides{gap:32px}.head h1{font-size:24px}.point h3{font-size:19px}.find input{font-size:16px;padding:12px}.find button{padding:0 16px}blockquote{padding:16px;font-size:17px}.try a{display:inline-block}}
"""


def _reader(case_id: int, paragraph: int | None) -> str:
    return f"/data-explorer?tab=search&amp;case_id={case_id}" + (f"&amp;paragraph={paragraph}" if paragraph else "")


def _said_in(case_id: int, citation: str, paragraph: int | None) -> str:
    place = f", paragraph {paragraph}" if paragraph else ""
    return f'<a href="{_reader(case_id, paragraph)}">{escape(citation)}{place}</a>'


def _address(point: dict[str, Any]) -> str:
    return f"/points-of-law/{point['case_id']}/{point['paragraph']}"


def _source(point: dict[str, Any]) -> str:
    return f"{escape(point['title'])}, {escape(point['citation'])}, paragraph {point['paragraph']}"


def _warning(citation: str) -> str:
    """The checked list of Federal Court decisions that the Federal Court of Appeal overturned (appeal_history.py)."""
    note = note_for_cited(citation)
    return f'<p class="warn">{escape(note)}</p>' if note else ""


def _split(point: dict[str, Any], usual: float) -> str:
    """How many rulings cite the point and which side won them, as a bar."""
    decided = point["won"] + point["lost"]
    count = f'<p class="count">Cited by {_plural(point["rulings"], "immigration ruling", "immigration rulings")}</p>'
    if not decided:
        return f'<div class="split">{count}</div>'
    share = round(100 * point["share"])
    lean = {"won": "The government wins these more than usual.", "lost": "The individual wins these more than usual.", "": ""}[point["leans"]]
    return (
        f'<div class="split">{count}<i role="img" aria-label="Government won {point["won"]:,}, individual won {point["lost"]:,}"><b style="width:{100 * point["share"]:.1f}%"></b></i>'
        f'<div class="who"><span>Government won {point["won"]:,} ({share}%)</span><span>Individual won {point["lost"]:,}</span></div>{f"<p>{lean}</p>" if lean else ""}</div>'
    )


def _card(point: dict[str, Any], usual: float) -> str:
    also = f' <a href="{_address(point)}#same">Also stated in {_plural(point["also"], "other paragraph", "other paragraphs")}</a>' if point.get("also") else ""
    return (
        f'<article class="point"><div><h3><a href="{_address(point)}">{escape(point["statement"])}</a></h3>'
        f'<p><a href="{_reader(point["case_id"], point["paragraph"])}">{_source(point)}</a>{also}</p>{_warning(point["citation"])}</div>{_split(point, usual)}</article>'
    )


def search_html(query: str, sort: str, points: list[dict[str, Any]], found: int, about: dict[str, Any], usual: float) -> str:
    """`points`: those to show, in order; `found`: how many answer the search in any order."""
    form = (
        '<form class="find" action="/points-of-law" method="get" role="search">'
        f'<input type="search" name="q" value="{escape(query)}" maxlength="300" aria-label="Issue" placeholder="Type an issue"{"" if query else " autofocus"}><button>Search</button></form>'
    )
    tries = "" if query else '<p class="try">' + " ".join(f'<a href="/points-of-law?{urlencode({"q": q})}">{escape(q)}</a>' for q in EXAMPLES) + "</p>"
    cards = "".join(_card(point, usual) for point in points)
    if query and not found:
        listed = "<section class=\"list\"><h2>No point of law matches this search</h2><p>Try fewer words, or the words a judge would use. The <a href=\"/data-explorer?tab=search\">Research page</a> searches the full text of every decision.</p></section>"
    elif query:
        def order(key: str, label: str) -> str:
            address = escape("/points-of-law?" + urlencode({"q": query, **({"sort": key} if key != "match" else {})}))
            return f'<a href="{address}"{" class=on aria-current=true" if key == sort else ""}>{label}</a>'

        none = "" if points else "<p>None of the points found leans that way clearly.</p>"
        listed = (
            f'<section class="list"><h2>{f"The {found} closest points of law" if found >= MAX_FOUND else _plural(found, "point of law", "points of law")}</h2>'
            f'<div class="bar"><div><span>Show</span>{"".join(order(key, label) for key, label in SORT_NAMES.items())}</div></div>{cards}{none}</section>'
        )
    else:
        listed = f'<section class="list"><h2>Relied on most in the last twelve months</h2><div class="rule"></div>{cards}</section>'
    body = (
        f'<h1>Points of law</h1><p class="note">{_LEAD}</p>{form}{tries}{listed}'
        f'<section><h2>How to read this page</h2><p class="note">The statements are taken word for word from Federal Court immigration rulings that cite the paragraph. Nothing is written or reworded by a computer. '
        f"The government won {round(100 * usual)}% of the {about['won'] + about['lost']:,} rulings with a clear result, so that is the usual share. "
        "A count shows who won the rulings that cite a paragraph. It does not show that the paragraph decided them, and one ruling can cite it only to say that it does not apply.</p>"
        '<p class="note">Read the paragraph before you rely on it. iLit warns you when the Federal Court of Appeal overturned the decision, but it cannot tell you that a point is still good law.</p></section>'
    )
    return _shell("Points of law", body, _STYLE)


def _day(day: str | None) -> str:
    if not day:
        return ""
    when = date.fromisoformat(day)
    return f"{when:%B} {when.day}, {when.year}"


def _ruling(row: dict[str, Any]) -> str:
    said = f'<p class="said">{escape(row["said"])}</p>' if row["said"] else ""
    place = f"paragraph {row['paragraph']}" if row["paragraph"] else ""
    about = " · ".join(part for part in (escape(row["citation"]), _day(row["day"]), place) if part)
    return f'<article class="row"><h4><a href="{_reader(row["case_id"], row["paragraph"])}">{escape(row["title"] or "Decision")}</a></h4><p>{about}</p>{_warning(row["citation"])}{said}</article>'


def point_html(data: dict[str, Any]) -> str:
    point, counts, side, usual = data["point"], data["counts"], data["side"], data["usual"]
    text = re.sub(r"^\s*\[?\d{1,4}\]?\.?\s+", "", data["text"])
    paragraphs = "<br><br>".join(escape(part) for part in re.split(r"\n+", text) if part.strip())
    old = (
        '<p class="note"><b>This is about the standard of review and is older than Vavilov (2019 SCC 65), which changed that law.</b></p>' if point["review"] == REVIEW_BEFORE_VAVILOV else ""
    )
    ways = "".join(
        f'<li>{escape(w["said"])} {_said_in(w["case_id"], w["citation"], w["paragraph"])}</li>' for w in data["wordings"]
    )
    ways = f"<section><h2>How other judges put it</h2><ul class=\"ways\">{ways}</ul></section>" if ways else ""

    def link(key: str, page: int = 1) -> str:
        kept = {**({"side": key} if key else {}), **({"page": page} if page > 1 else {})}
        return escape(_address(point) + ("?" + urlencode(kept) if kept else "") + "#rulings")

    if side:
        onward = f'<a href="{link(side, data["page"] + 1)}">Next</a>' if data["page"] < data["pages"] else ""
        back = f'<a href="{link(side, data["page"] - 1)}">Previous</a>' if data["page"] > 1 else ""
        pager = f'<nav class="pager" aria-label="Pages">{back}<span>Page {data["page"]} of {data["pages"]}</span>{onward}</nav>' if data["pages"] > 1 else ""
        rulings = f'<div class="one">{"".join(map(_ruling, data["rulings"][side]))}</div>{pager}'
    else:
        columns = []
        for key in ("won", "lost"):
            rows = data["rulings"][key]
            more = f'<p><a href="{link(key)}">All {counts[key]:,}</a></p>' if counts[key] > len(rows) else ""
            columns.append(f'<div class="{key}"><h3>{SIDE_NAMES[key]}: {counts[key]:,}</h3>{"".join(map(_ruling, rows)) or "<p>None.</p>"}{more}</div>')
        rulings = f'<div class="sides">{"".join(columns)}</div>'
    choices = "".join(
        f'<a href="{link(key)}"{" class=on aria-current=true" if key == side else ""}>{label}</a>'
        for key, label in (("", "Side by side"), *((key, f"{name} {counts[key]:,}") for key, name in SIDE_NAMES.items() if counts[key]))
    )
    same = f'<section id="same"><h2>Other paragraphs cited for the same point</h2>{"".join(_card(p, usual) for p in data["same"])}</section>' if data["same"] else ""
    beside = f'<section><h2>Other points in this decision</h2>{"".join(_card(p, usual) for p in data["beside"])}</section>' if data["beside"] else ""
    years = f"{point['first']} to {point['last']}" if point["first"] != point["last"] else str(point["first"] or "")
    body = (
        f'<p style="margin:0 0 18px"><a href="/points-of-law">Points of law</a></p><div class="head"><div><h1>{escape(point["statement"])}</h1>'
        f'<p class="cites">Said in {_said_in(point["said_case"], point["said_citation"], point["said_paragraph"])}, citing the paragraph below.</p>{old}</div>'
        f'<div>{_split(point, usual)}<p>Rulings from {years}. The government wins {round(100 * usual)}% of all immigration rulings.</p></div></div>'
        f'<section><h2>The paragraph</h2><p class="cites"><a href="{_reader(point["case_id"], point["paragraph"])}">{_source(point)}</a>, {escape(COURT_NAMES.get(point["court"], point["court"]))}</p>{_warning(point["citation"])}<blockquote>{paragraphs}</blockquote></section>'
        f'{ways}<section id="rulings"><h2>Rulings that cite it</h2><div class="bar" style="margin-top:12px"><div><span>Show</span>{choices}</div></div>{rulings}'
        f'<p>The result is that of the whole ruling. A ruling can cite the paragraph and still find that it does not apply.</p></section>{same}{beside}'
    )
    return _shell(point["statement"][:90], body, _STYLE)
