"""Pages for cases by side: the search (``/cases-by-side``), one issue (``/cases-by-side/issue/<name>``) and one case (``/cases-by-side/case/<id>``).

Drawn on the server from ``backend/cases_by_side.py``; everything is a plain link or a fold, so the pages work without scripts.
"""

from __future__ import annotations

from html import escape
from typing import Any
from urllib.parse import urlencode

from ..appeal_history import note_for_cited
from ..cases_by_side import GOVERNMENT, INDIVIDUAL, JUDGE, case_address, issue_address
from .cited_case import _plural, _shell

EXAMPLES = ("officer ignored evidence", "bias", "police would not help", "hiding from family", "honest mistake on a form", "delay in claiming")
VAVILOV_DAY, KANTHASAMY_DAY = "2019-12-19", "2015-12-10"
REVIEW_AREA, OLD_HARDSHIP_POINT = "How courts review decisions", "Unusual, undeserved or disproportionate hardship"
_LEAD = "See which cases individuals rely on and which ones the government relies on, issue by issue. Each case comes with the sentence where the judge says who cited it and why."
_HEADS = {INDIVIDUAL: "Individuals cite", GOVERNMENT: "The government cites"}
_CASE_HEADS = {INDIVIDUAL: "Individuals cite it for", GOVERNMENT: "The government cites it for"}

_STYLE = """
.lead{margin:16px 0 0;max-width:760px}.back{margin:0 0 16px}section{margin-top:38px}
.find{display:flex;gap:10px;margin:22px 0 0;max-width:860px}.find input{flex:1;min-width:0;padding:13px 16px;font:inherit;font-size:18px;background:#fff;border:1px solid var(--ink);border-radius:5px}
.find button{padding:0 24px;font:inherit;font-weight:600;color:#fff;background:var(--ink);border:0;border-radius:5px;cursor:pointer}
.try{margin:12px 0 0}.try a{display:inline-block;margin-right:16px}
.issues{width:100%;margin:10px 0 0;background:none;border:0;border-top:2px solid var(--ink)}.issues th,.issues td{padding:13px 20px 13px 0;text-align:left;white-space:normal;border-bottom:1px solid var(--border)}.issues th{font-weight:600}
.issues td p{margin:4px 0 0}.issues th+th,.issues td+td{width:170px;white-space:nowrap}
.areas{columns:2;column-gap:48px;margin-top:14px}.areas details{break-inside:avoid;padding:11px 0;border-bottom:1px solid var(--border)}summary{cursor:pointer}.areas summary{font:600 19px/1.35 "Newsreader",serif}.areas p{margin:7px 0 0 18px}
.sides{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:0 48px;margin-top:14px}.sides h3{margin:0;padding-bottom:8px;font:600 21px/1.3 "Newsreader",serif;border-bottom:4px solid #b4632a}.sides .g h3{border-color:var(--teal)}
.use{padding:16px 0;border-bottom:1px solid var(--border)}.use p{margin:8px 0 0}.use .top{display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px 16px;margin:0}.use h4{flex:1 1 220px;margin:0;font:600 17px/1.4 "IBM Plex Sans",sans-serif}.use h4 a{color:var(--ink);text-decoration:none}.use h4 a:hover{text-decoration:underline}
.use .said{margin-top:9px;overflow-wrap:anywhere}.use .from{font-weight:600}.warn{color:#9b1c1c;font-weight:600}.use details,.once{margin-top:11px}.once>summary{font-weight:600}
.judges{margin-top:20px;padding:16px 22px;background:var(--surface);border:1px solid var(--border)}.judges>summary{font-weight:600}
@media(max-width:760px){.sides{grid-template-columns:minmax(0,1fr);gap:28px}.areas{columns:1}.find input{font-size:16px;padding:12px}.find button{padding:0 16px}.issues th+th,.issues td+td{width:auto;padding-right:10px;white-space:normal;display:table-cell}}
"""


def _reader(case_id: int, paragraph: int | None = None) -> str:
    return f"/data-explorer?tab=search&amp;case_id={case_id}" + (f"&amp;paragraph={paragraph}" if paragraph else "")


def _decisions(count: int) -> str:
    return _plural(count, "decision", "decisions")


def _sentence(use: dict[str, Any]) -> str:
    place = f", paragraph {use['paragraph']}" if use["paragraph"] else ""
    label = f"<p>{escape(use['label'])}</p>" if use["label"] else ""
    return (
        f'<p class="said">{escape(use["before"])}<mark>{escape(use["cite"])}</mark>{escape(use["after"])}</p>'
        f'<p class="from"><a href="{_reader(use["decision"], use["paragraph"])}">{escape(use["title"])}, {escape(use["citation"])}{place}</a></p>{label}'
    )


def _overturned(case: dict[str, Any]) -> str:
    """The checked list of Federal Court decisions that the Federal Court of Appeal overturned (appeal_history.py)."""
    note = note_for_cited(case["citation"])
    return f'<p class="warn">{escape(note)}</p>' if note else ""


def _old_law(case: dict[str, Any], area: str, point: str) -> str:
    day = case["day"] or "9999"
    if area == REVIEW_AREA and day < VAVILOV_DAY:
        return "<p>Older than Vavilov (2019 SCC 65), which changed the standard of review.</p>"
    if point == OLD_HARDSHIP_POINT and day < KANTHASAMY_DAY:
        return "<p>Older than Kanthasamy (2015 SCC 61), which changed how hardship is weighed.</p>"
    return ""


def _card(card: dict[str, Any], area: str, point: str, heading: str = "", warning: bool = True) -> str:
    """One case under one side: how often, the warnings, and the sentences."""
    case, count, about = card["case"], card["decisions"], []
    if card["paragraphs"]:
        about.append(f"Mostly paragraph{'s' if len(card['paragraphs']) > 1 else ''} {' and '.join(map(str, card['paragraphs']))}")
    if card["other_side_says_no"]:
        about.append(f"The other side said it does not apply in {card['other_side_says_no']} of them.")
    if card["judge_says_no"]:
        about.append(f"The judge said it does not fit in {card['judge_says_no']} of them.")
    if count == 1 and card.get("others"):
        about.append(f"Cited once by this side. {_plural(card['others'], 'other decision uses', 'other decisions use')} it on this issue.")
    elif count == 1:
        about.append("Cited once, so check the sentence.")
    first, *rest = card["sentences"]
    more = f'<details><summary>{_plural(len(rest), "more sentence", "more sentences")}</summary>{"".join(map(_sentence, rest))}</details>' if rest else ""
    heading = heading or f'<a href="{case_address(case["id"])}">{escape(case["name"])}, {escape(case["citation"])}</a>'
    return (
        f'<article class="use"><div class="top"><h4>{heading}</h4><span>{_decisions(count)}</span></div>{_overturned(case) if warning else ""}{_old_law(case, area, point)}'
        f'{"".join(f"<p>{line}</p>" for line in about)}{_sentence(first)}{more}</article>'
    )


def _issue_rows(issues: list[dict[str, Any]]) -> str:
    rows = "".join(
        f'<tr><td><a href="{issue_address(i)}">{escape(i["name"])}</a><p>{escape(i["area"])}</p></td><td>{_decisions(i["individual"])}</td><td>{_decisions(i["government"])}</td></tr>' for i in issues
    )
    return f'<table class="issues"><tr><th scope="col">Issue</th><th scope="col">Individuals</th><th scope="col">The government</th></tr>{rows}</table>'


def front_html(query: str, issues: list[dict[str, Any]], cases: list[dict[str, Any]], every: list[dict[str, Any]], about: dict[str, Any]) -> str:
    form = (
        '<form class="find" action="/cases-by-side" method="get" role="search">'
        f'<input type="search" name="q" value="{escape(query)}" maxlength="300" aria-label="Issue or case name" placeholder="Type an issue or a case name"{"" if query else " autofocus"}><button>Search</button></form>'
    )
    if query:
        rows = "".join(
            f'<tr><td><a href="{case_address(c["id"])}">{escape(c["name"])}, {escape(c["citation"])}</a></td><td>{_decisions(c["individual"])}</td><td>{_decisions(c["government"])}</td></tr>' for c in cases
        )
        found = f'<section><h2>Cases</h2><table class="issues"><tr><th scope="col">Case</th><th scope="col">Individuals</th><th scope="col">The government</th></tr>{rows}</table></section>' if cases else ""
        if issues:
            found += f"<section><h2>Issues, closest first</h2>{_issue_rows(issues)}</section>"
        elif not cases:
            found = '<section><h2>No issue or case matches this search</h2><p>Try fewer words, or the words a judge would use. The <a href="/data-explorer?tab=search">Research page</a> searches the full text of every decision.</p></section>'
        body = found
    else:
        tries = '<p class="try">' + " ".join(f'<a href="/cases-by-side?{urlencode({"q": q})}">{escape(q)}</a>' for q in EXAMPLES) + "</p>"
        areas: dict[str, list[dict[str, Any]]] = {}
        for issue in every:
            areas.setdefault(issue["area"], []).append(issue)
        folds = "".join(
            f'<details><summary>{escape(area)}</summary>{"".join(f"""<p><a href="{issue_address(i)}">{escape(i["name"])}</a></p>""" for i in held)}</details>' for area, held in areas.items()
        )
        body = (
            f"{tries}<section><h2>Issues argued most by both sides</h2><p>The number of decisions where each side is said to cite a case on the issue.</p>{_issue_rows(issues)}</section>"
            f'<section><h2>All issues</h2><div class="areas">{folds}</div></section>'
        )
    return _shell(
        "Cases by side",
        f'<h1>Cases by side</h1><p class="lead">{_LEAD}</p>{form}{body}'
        '<section><h2>How to read this page</h2><p class="lead">The sentences are taken word for word from immigration decisions in English. Fixed rules and one reading by AI, done before the list was put on the site, sorted them by side and issue. '
        "No AI runs when you use this page. Some sentences land in the wrong place, so read the sentence before you rely on it.</p>"
        f'<p class="lead">Most of the time a judge does not say who raised a case, so the lists leave cases out. They hold {about["uses"]:,} citations from {about["decisions"]:,} of the {about["decisions_read"]:,} decisions read. '
        "Decisions with nearly the same text that were released together count once. The lists do not show who won. iLit warns you when the Federal Court of Appeal overturned a decision, but it cannot tell you that a case is still good law.</p></section>",
        _STYLE,
    )


def _side(point: dict[str, Any], side: str, area: str) -> str:
    held = point[side]
    often = "".join(_card(card, area, point["name"]) for card in held["often"])
    once = "".join(_card(card, area, point["name"]) for card in held["once"])
    if once:
        once = f'<details class="once"{"" if often else " open"}><summary>Cited once ({len(held["once"])})</summary>{once}</details>'
    more = f"<p>{_plural(held['left_out'], 'more case is', 'more cases are')} not shown.</p>" if held["left_out"] else ""
    none = "" if often or once else "<p>No plain statement found. That does not mean this side has no case.</p>"
    return f'<div class="{side.lower()}"><h3>{_HEADS[side]}</h3>{often}{once}{more}{none}</div>'


def issue_html(data: dict[str, Any]) -> str:
    issue, points = data["issue"], data["points"]

    def name_of(point: dict[str, Any]) -> str:
        return point["name"] or ("Other cases on this issue" if len(points) > 1 else "Cases on this issue")

    jump = "".join(f'<a href="#p{point["id"] or 0}">{escape(name_of(point))}</a>' for point in points)
    jump = f'<nav class="bar" style="margin-top:22px" aria-label="Exact points"><div><span>Go to</span>{jump}</div></nav>' if len(points) > 1 else ""
    sections = []
    for point in points:
        judges = ""
        if point[JUDGE]:
            names = ", ".join(dict.fromkeys(escape(card["case"]["name"]) for card in point[JUDGE]))
            judges = f'<details class="judges"><summary>Cases judges cite for this in their own words: {names}</summary>{"".join(_card(card, issue["area"], point["name"]) for card in point[JUDGE])}</details>'
        sections.append(
            f'<section id="p{point["id"] or 0}"><h2>{escape(name_of(point))}</h2><div class="sides">{_side(point, INDIVIDUAL, issue["area"])}{_side(point, GOVERNMENT, issue["area"])}</div>{judges}</section>'
        )
    body = (
        f'<p class="back"><a href="/cases-by-side">Cases by side</a>, {escape(issue["area"])}</p><h1>{escape(issue["name"])}</h1>'
        f'<p class="lead">Individuals cite a case on this in {_decisions(issue["individual"])}, the government in {_decisions(issue["government"])}.</p>{jump}{"".join(sections)}'
    )
    return _shell(issue["name"], body, _STYLE)


def case_html(data: dict[str, Any]) -> str:
    case, columns = data["case"], []
    for side, cards in data["sides"].items():
        named = {card["issue"]["id"] for card in cards if card["point"]}
        shown = []
        for card in cards:
            issue, point = card["issue"], card["point"]
            what = f": {point['name']}" if point else ", in general" if issue["id"] in named else ""
            heading = f'<a href="{issue_address(issue)}{"#p" + str(point["id"]) if point else ""}">{escape(issue["name"] + what)}</a>'
            shown.append(_card(card, issue["area"], point["name"] if point else "", heading, warning=False))
        none = "<p>No plain statement found. That does not mean this side never cites it.</p>"
        columns.append(f'<div class="{side.lower()}"><h3>{_CASE_HEADS[side]}</h3>{"".join(shown) or none}</div>')
    body = (
        f'<p class="back"><a href="/cases-by-side">Cases by side</a></p><h1>How each side uses {escape(case["name"])}</h1>'
        f'<p class="lead"><a href="{_reader(case["id"])}">{escape(case["title"])}, {escape(case["citation"])}</a></p>{_overturned(case)}'
        f'<section><div class="sides">{"".join(columns)}</div></section>'
    )
    return _shell(f"How each side uses {case['name']}", body, _STYLE)
