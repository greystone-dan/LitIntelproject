"""Demo view and full view of one site.

``ILIT_DEMO_VIEW=1`` makes the demo view the default for every visitor: the main intelligence tabs, FC Activity,
judge profiles, Workbench, the API listing and the write endpoints are closed. A visitor holding a
valid signed ``ilit_view`` cookie gets the full view, which is the site as it was before this switch, with judge
profiles on. With ``ILIT_DEMO_VIEW`` unset nothing here changes anything (everyone sees the full site, as today).

The cookie is only checked here. It is issued by the login added in a later change; until then no visitor can hold
one, so a site running with ``ILIT_DEMO_VIEW=1`` is the demo view for everybody. A cookie is valid only when
``ILIT_VIEW_SECRET`` is set (32 characters or more), its signature matches, and it has not expired. A missing or
short secret means no cookie is ever valid: the check fails closed.

``ILIT_RESEARCH_DEMO=1`` (with ``ILIT_DEMO_VIEW=1``) narrows the demo view to Home and Research for the research alpha: no Coming
Soon tab, tour button, Live reader or FC Activity, and no greyed or "coming soon" leftovers. It hides and never deletes; unset it
and the plain demo view is back. The signed-in view is not touched by it.

Two roles: ``owner`` sees everything; ``claude`` is a working session for a Claude thread and can only read, plus
the explicit list of POST routes that do not write the database (``CLAUDE_READ_ONLY_POSTS``).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
from contextvars import ContextVar
from pathlib import Path

from .query_syntax import parse_query

VIEW_COOKIE = "ilit_view"
ROLES = ("owner", "claude")
_TRUE = {"1", "true", "yes", "on"}
_MIN_SECRET = 32
_DEFAULT_LIFETIME = 12 * 3600

_role: ContextVar[str | None] = ContextVar("ilit_view_role", default=None)

# Demo view: these answer 404. Anything not listed stays open, as today.
_DEMO_CLOSED = re.compile(
    r"^(?:"
    r"/workbench(?:/.*)?"
    r"|/docs(?:/.*)?|/redoc(?:/.*)?|/openapi\.json"
    r"|/live-analysis/(?:analyze|resolve|issue-matches)|/memo-citation-check|/api/deidentify(?:/.*)?|/api/reidentify|/deidentify|/precedent-finder"
    r"|/research|/citation-map|/discussion-units-sandbox(?:/.*)?|/citation-pass|/statutes"
    r"|/cases/[^/]+/citation-pass(?:/detail)?"
    r"|/api/fc-activity/(?:judges|counsel|case|flow)|/api/fc-history|/fc-history"
    r"|/ingest(?:/.*)?|/citation-metrics/recompute|/a2aj(?:/.*)?"
    r"|/saved-searches(?:/.*)?|/saved-searches-ui"
    r"|/testing|/prototype(?:/.*)?|/lab|/tag-finder|/search/tags/similar|/quick-search|/inventory|/roadmap/internal\.json"
    r")/?$"
)

# Role "claude": POST routes that read and never write the database. Everything else that is not GET/HEAD is refused.
CLAUDE_READ_ONLY_POSTS = frozenset(
    {
        "/search",
        "/search/chunks",
        "/search/chunks/grouped",
        "/search/chunks/local",
        "/search/chunks/paragraphs",
        "/live-analysis/analyze",
        "/live-analysis/resolve",
        "/live-analysis/issue-matches",
        "/live-analysis/reader",
        "/live-analysis/reader-text",
        "/live-analysis/lookup",
        "/live-analysis/pinpoints",
        "/memo-citation-check",
        "/api/deidentify",
    }
)

_DEMO_PAGE_HEAD = """<style id="demoViewOff">
.fcx-card:has(#fcxJudges),.fcx-card:has(#fcxCounsel){display:none!important}
.pv-badge{margin-left:6px;padding:1px 6px;border:1px solid currentColor;border-radius:2px;font-size:16px;font-weight:600;letter-spacing:.06em;vertical-align:middle}
.pv-note{margin:0 0 14px;padding:10px 14px;border:1px solid #8a5a00;background:#fff6e0;color:#3d2a00;border-radius:2px;font-size:16px}
a[data-demo-greyed]{color:#3d4a57!important;opacity:.65!important;pointer-events:none!important;cursor:default!important;text-decoration:none!important}
span.v6-link.v6-link-off{background:#ecebe4!important;border-color:#cdd5dc!important;color:#3d4a57!important;cursor:default!important;opacity:1!important}
[data-tab="citation-intelligence"],[data-tab="fc-history"],[data-v6-isub="fc"],#v6SaveWb,#saveCurrentSearch,a[href*="tab=fc-history"],a[href^="/workbench"],a[href^="/saved-searches"]{display:none!important}
/* Home and Coming Soon share one frame: no repeat of the site name above the page, one card, the page's own title */
main.center-pane:has(>#homeAboutPanel:not([hidden]),>#comingSoonPanel:not([hidden]),>#fcAnalyticsPanel:not([hidden]))>.page-header>:not(#researchViews){display:none!important}
#comingSoonPanel.panel-card{padding:0;overflow:hidden}
#comingSoonPanel .cs-frame.cs-frame-flat{display:block;width:100%}
#comingSoonPanel .cs-frame[hidden]{display:none}
#researchViews .tab[data-nav-group="csoon"]{font-size:16px}
#fcAnalyticsPanel>.page-header>.eyebrow{display:none}
#fcAnalyticsPanel>.page-header>h2{font:600 30px/1.2 "Newsreader",Georgia,serif;margin:0 0 8px}
#fcAnalyticsPanel>.page-header>p{font-size:16px;line-height:1.55;color:var(--ink,#1c2630);max-width:none}
</style>
<script id="demoViewRedirect">
window.ILIT_DEMO_VIEW=true;
(function(){try{var u=new URL(location.href),t=u.searchParams.get('tab');
if(t==='citation-intelligence'||t==='fc-history'||t==='fc-analytics'||t==='judge-profile'||t==='judge-outcomes'||t==='judge'){
['tab','imm','judge','minister'].forEach(function(k){u.searchParams.delete(k)});history.replaceState(null,'',u.pathname+u.search+u.hash)}}catch(e){}})();
</script>
"""


def demo_view_on() -> bool:
    return os.getenv("ILIT_DEMO_VIEW", "").strip().lower() in _TRUE


def research_demo_on() -> bool:
    """The research demo: the demo view cut down to Home and Research (search, then the reader with Citation Intelligence).

    ``ILIT_RESEARCH_DEMO=1`` on top of ``ILIT_DEMO_VIEW=1``. Nothing is deleted: Coming Soon, the tour, the Live reader and FC
    Activity stay in the code and come back when the switch is unset. The signed-in (full) view is never changed by it.
    """
    return demo_view_on() and os.getenv("ILIT_RESEARCH_DEMO", "").strip().lower() in _TRUE


def current_role() -> str | None:
    """The role of this request's cookie, or None for a visitor without a valid one."""
    return _role.get()


def is_full_view() -> bool:
    """True for every visitor while the demo view is off, and for a holder of a valid cookie while it is on."""
    return (not demo_view_on()) or _role.get() is not None


def _secret() -> bytes | None:
    secret = os.getenv("ILIT_VIEW_SECRET", "")
    return secret.encode("utf-8") if len(secret) >= _MIN_SECRET else None


def _lifetime() -> int:
    try:
        return max(60, int(os.getenv("ILIT_VIEW_SECONDS", str(_DEFAULT_LIFETIME))))
    except ValueError:
        return _DEFAULT_LIFETIME


def _sign(role: str, issued_at: str, secret: bytes) -> str:
    return hmac.new(secret, f"{role}.{issued_at}".encode("ascii"), hashlib.sha256).hexdigest()


def make_view_cookie(role: str, now: int | None = None) -> str:
    """Build a signed cookie value. Raises if the secret is missing or short, or the role is unknown."""
    secret = _secret()
    if secret is None:
        raise ValueError("ILIT_VIEW_SECRET must be set to at least 32 characters")
    if role not in ROLES:
        raise ValueError("unknown role")
    issued_at = str(int(time.time() if now is None else now))
    return f"{role}.{issued_at}.{_sign(role, issued_at, secret)}"


def read_view_cookie(value: str | None, now: int | None = None) -> str | None:
    """The role a cookie grants, or None when it is absent, malformed, forged or expired."""
    secret = _secret()
    if not value or secret is None:
        return None
    parts = value.split(".")
    if len(parts) != 3:
        return None
    role, issued_at, signature = parts
    if (
        role not in ROLES
        or not issued_at.isascii()
        or not issued_at.isdigit()
        or len(issued_at) > 20
        or not signature.isascii()
        or not hmac.compare_digest(signature, _sign(role, issued_at, secret))
    ):
        return None
    age = int(time.time() if now is None else now) - int(issued_at)
    return role if 0 <= age <= _lifetime() else None


_SERVER_READER_PATHS = frozenset({"/live-analysis/reader", "/live-analysis/reader-text"})


_WORKBENCH_PATH = re.compile(r"^/workbench(?:/.*)?$")

# Research demo: the pages it hides from the menu are closed too, so a signed-in member cannot reach them by typing the
# address. Live analysis (it takes an uploaded document; the alpha has none) and FC Activity (its charts and data).
_RESEARCH_DEMO_CLOSED = re.compile(r"^(?:/live-analysis(?:/.*)?|/api/fc-activity(?:/.*)?)/?$")


def is_demo_closed(path: str) -> bool:
    if research_demo_on() and _RESEARCH_DEMO_CLOSED.match(path):
        return True
    if research_demo_on() and _WORKBENCH_PATH.match(path):
        return False  # the research demo shows the Workbench (its own page and /workbench/api/*)
    if os.getenv("ILIT_BROWSER_LIVE") == "1" and path.rstrip("/") in _SERVER_READER_PATHS:
        return True  # the in-browser reader replaces the server one in the demo: no route takes a document
    return bool(_DEMO_CLOSED.match(path))


def explorer_statistics_refused(path: str, query_string: bytes) -> bool:
    """Demo view: /analytics/explorer counts the whole library (RAD and RPD included) and splits by outcome, so a visitor
    gets only the one call the Data Explorer page makes on load (ranked by court, one row, default split).
    Anything else answers 404, so no wider slice of the library leaves the site."""
    if path.rstrip("/") != "/analytics/explorer":
        return False
    from urllib.parse import parse_qs

    params = parse_qs((query_string or b"").decode("latin-1"), keep_blank_values=True)
    # The route reads the last value of a repeated parameter and this check must not read a different one, so a repeated
    # parameter, an extra parameter, a missing limit (the route would return 50 rows) or any limit but 1 is refused.
    if set(params) != {"group_by", "limit"} or any(len(values) != 1 for values in params.values()):
        return True
    return params["group_by"] != ["court"] or params["limit"] != ["1"]


_FC_PERSON_PARAMS = ("judge", "counsel")


def fc_person_filter_refused(path: str, query_string: bytes) -> bool:
    """Demo view: the FC Activity routes refuse a judge or counsel filter, so no per-judge or per-counsel slice leaves the site."""
    if not path.startswith("/api/fc-activity"):
        return False
    from urllib.parse import parse_qs

    params = parse_qs(query_string.decode("latin-1"), keep_blank_values=False)
    return any(name in params for name in _FC_PERSON_PARAMS)


_OUTCOME_PARAMS = ("decision_outcome", "government_outcome")


def search_judge_slice_refused(path: str, query_string: bytes) -> bool:
    """Demo view: the Search tab keeps its Judge box, but a judge filter is refused when combined with an outcome filter
    on ANY path (one check on the query string, so no export, table or stats route can rebuild one judge's granted or
    dismissed numbers), and on the facet counts. Typed in the search box ("judge:Smith outcome:dismissed") or picked as a
    topic ("Application dismissed"), a judge and a result are the same two filters."""
    from urllib.parse import parse_qs

    params = parse_qs(query_string.decode("latin-1"), keep_blank_values=False)
    searches = [value for name in ("query", "q") for value in params.get(name, ())]
    typed = [parse_query(value) for value in searches if "judge" in params or "judge:" in value.lower()]
    if "judge" not in params and not any(search["filters"]["judge"] for search in typed):
        return False
    if path.rstrip("/") == "/analytics/search/facets":
        return True
    if any(name in params for name in _OUTCOME_PARAMS) or any(search["filters"]["outcome"] for search in typed):
        return True
    from .filter_index import result_topic_names, slug, split_tags

    topics = [*(tag for value in params.get("tags", ()) for tag in split_tags(value)[0]), *(" ".join(search["terms"]) for search in typed)]
    return any(slug(topic) in result_topic_names() for topic in topics)


def claude_may(method: str, path: str) -> bool:
    if method in ("GET", "HEAD", "OPTIONS"):
        return True
    return method == "POST" and path.rstrip("/") in CLAUDE_READ_ONLY_POSTS


# Small "Dev" link in the bottom corner of the demo (clear of the menu), for visitors who are not signed in. No script.
_DEV_LINK = (
    '<a id="devLink" href="/signin" rel="nofollow" style="position:fixed;bottom:6px;right:10px;z-index:50;'
    'font:16px "IBM Plex Sans",system-ui,sans-serif;color:#1c2630;text-decoration:underline;opacity:1">Dev</a>'
)


def apply_demo_view_to_page(html: str) -> str:
    """Hide the main intelligence tabs and the Workbench and FC links in the Data Explorer page for the demo view."""
    if is_full_view():
        return html
    html = re.sub(
        r'<button[^>]*data-tab="(?:citation-intelligence|fc-history|judge-profile|fc-analytics|soon-home|dev-[a-z-]+)"[^>]*>.*?</button>',
        "", html, flags=re.S,
    )
    # Intelligence / Statistics and Development groups, the Workbench link and every Experimental button belong to the dev side.
    html = re.sub(r'<button[^>]*data-group="(?:intel|dev)"[^>]*>.*?</button>', "", html, flags=re.S)
    html = re.sub(r'<button[^>]*id="(?:siteExperimentalToggle|readerExperimentalToggle)"[^>]*>.*?</button>', "", html, flags=re.S)
    html = re.sub(r'<a[^>]*class="primary-link"[^>]*href="/workbench"[^>]*>.*?</a>', "", html, flags=re.S)
    research = research_demo_on()
    head = _DEMO_PAGE_HEAD
    if research:
        for hidden in ("#v6SaveWb,", 'a[href^="/workbench"],'):  # the research demo shows the Workbench
            head = head.replace(hidden, "", 1)
        head += _RESEARCH_DEMO_HEAD
    html = html.replace("</head>", head + "</head>", 1)
    if research:
        html = _drop_coming_soon_tab(html)
        html = _add_workbench_link(html)
    else:
        html = _add_coming_soon_tab(html)
    html = _swap_demo_home(html)
    if research:
        html = _research_demo_home(html)
    else:
        html = _demo_fc_activity_header(html)
    html = html.replace(_BRAND_SYSTEM, _BRAND_TOOL)
    html = grey_closed_links(html)
    at = html.rfind("</body>")
    return html if at < 0 else html[:at] + _DEV_LINK + html[at:]


_BRAND_SYSTEM = "Immigration Litigation Intelligence System"
_BRAND_TOOL = "Immigration Litigation Intelligence Tool"  # the demo's top bar says Tool, as its page title does
_FC_HEADER = (
    "<h2>FC Analytics</h2><p>Outcomes, timing, motions, judges and counsel across the classified Federal Court docket. "
    "Every chart follows the filters; click a bar, year, judge or counsel to drill in.</p>"
)
_FC_HEADER_DEMO = (
    "<h2>FC Activity</h2><p>Outcomes, timing and motions across the Federal Court\u2019s immigration docket. "
    "Every chart follows the filters.</p>"
)


def _demo_fc_activity_header(html: str) -> str:
    """Demo view: the panel is titled as its tab (FC Activity), and its intro names only the charts the demo shows."""
    return html.replace(_FC_HEADER, _FC_HEADER_DEMO, 1)


_HOME_START = '<section id="homeAboutPanel"'
_HOME_END = '<section id="aboutPanel"'


def _swap_demo_home(html: str) -> str:
    """Demo view: the shorter Home (home_about_demo.html) replaces the full Home. The signed-in site keeps the full one."""
    start, end = html.find(_HOME_START), html.find(_HOME_END)
    if start < 0 or end < start:
        return html
    fragment = (Path(__file__).resolve().parent / "pages" / "home_about_demo.html").read_text(encoding="utf-8")
    return html[:start] + _HOME_START + ' class="panel-card search-layout" hidden>\n' + fragment + "</section>\n" + html[end:]


def demo_about_page_html() -> str:
    """Demo view: the first Coming Soon sub-tab is the "Where iLit is going" page (demo notice, what works, the phases)."""
    return (Path(__file__).resolve().parent / "pages" / "coming_soon_demo_about.html").read_text(encoding="utf-8")


# Research demo (ILIT_RESEARCH_DEMO=1): the pages a visitor sees are Home and Research. Hidden with CSS and by leaving the
# Coming Soon tab out of the page; every file behind them stays in the repository.
_RESEARCH_DEMO_HEAD = """<style id="researchDemo">
/* The top bar already names the site, so the page does not repeat its name, a label and a grey line above the search */
main.center-pane>.page-header>:not(#researchViews){display:none!important}
main.center-pane>.page-header{margin:0;padding:0}
/* No small grey text: the site name, the menu, the browse links and the sign-in link read at body size in dark ink */
.brand-sub{font-size:16px!important;letter-spacing:.02em!important;text-transform:none!important;color:#1c2630!important}
.research-nav button,.research-nav a{font-size:16px!important}
.research-nav button:not(.active),.research-nav a:not(.active){color:#1c2630!important}
.sp-quick,.sp-quick span{font-size:16px!important;color:#1c2630!important}
.sp-quick .sp-quick-link{font-size:16px!important}
#devLink{font-size:16px!important;color:#1c2630!important;opacity:1!important}
/* The full Citation Intelligence page is closed in the demo; the panel inside the reader is the feature, so no greyed label */
span.v6-link.v6-link-off{display:none!important}
/* The reader's yellow COMING SOON tape (on the Outline) is a development marker */
.v6-tape{display:none!important}
/* Links to pages the demo closes (Saved searches, Open Citation Map) are left out rather than shown greyed */
a[data-demo-greyed]{display:none!important}
/* Reader side panel: labels and captions at 14px in dark ink instead of 12 to 13px grey */
.v6-sec>h4,.v6-ol,.v6-ctile span,.v6-ot,.v6-srcline{font-size:16px!important;color:#1c2630!important}
/* The statute "i" button opens a placeholder page that only says Coming soon */
.v6-ibtn[data-v6-i="stat"]{display:none!important}
</style>
"""

_TOUR_BUTTON = re.compile(r'<button\b[^>]*data-ilit-tour-start[^>]*>.*?</button>', re.S)
_HOME_SOON_BAND = re.compile(r'<section class="ha-sec ha-soon" id="homeButtons">.*?</section>\s*', re.S)
_HOME_ADDS_OLD = ", the Court's record on every file, and a preview of a citation check for a document you paste."
_HOME_ADDS_NEW = ", and the Court's record on every file."


def _drop_coming_soon_tab(html: str) -> str:
    """Research demo: no Coming Soon tab. The Home sub-tab button that pointed at the roadmap goes too, as in the plain demo."""
    return re.sub(r'<button[^>]*data-tab="roadmap-overview"[^>]*>.*?</button>', "", html, flags=re.S)


def _add_workbench_link(html: str) -> str:
    """Research demo: Workbench sits in the top bar after Research. It is a page of its own, not a tab of this one."""
    return re.sub(
        r'(<button[^>]*data-group="research"[^>]*>.*?</button>)',
        lambda m: m.group(1) + '\n<a class="primary-link" href="/workbench">Workbench</a>',
        html, count=1, flags=re.S,
    )


# Workbench page in the research demo: Home, Research and Workbench in the top bar, the two document tools (Live analysis and
# De-identifier) and the "coming soon" cards left out of sight, small grey text made readable. Nothing is removed from the page's
# own source; the pieces are hidden here so they can come back.
_WB_TAPE = '<span class="tape"><b>COMING SOON</b></span>'
_WB_SWAPS = (
    ("Immigration Litigation Intelligence System", "Immigration Litigation Intelligence Tool"),
    ('<a href="/data-explorer?tab=judge-profile">Intelligence / Statistics</a>\n', ""),
    ("const VIEWS=['home','live','deid'];", "const VIEWS=['home'];"),
    ("pinned decisions, notes, and the two document tools.", "pinned decisions and notes."),
    (" Documents you open in Live analysis or the De-identifier are never saved.", " Anyone who enters the same name sees the same list."),
    ("<h2>Case list</h2>" + _WB_TAPE, "<h2>Case list</h2>"),
    ('<div class="card"><header><div class="ttlrow"><h2>Deadlines</h2>', '<div class="card hidden"><header><div class="ttlrow"><h2>Deadlines</h2>'),
    ('<div class="card"><header><div class="ttlrow"><h2>Shared Team Space</h2>', '<div class="card hidden"><header><div class="ttlrow"><h2>Shared Team Space</h2>'),
)
_WB_CSS = """<style id="researchDemoWorkbench">
.subtabs,#view-live,#view-deid,.demo-flag,#appView>.eyebrow,#appView>.lead{display:none!important}
.brand-sub{font-size:16px!important;color:#1c2630!important}
.topnav a{font-size:16px!important;color:#1c2630}.topnav a.active{color:#fff}
.hint,.pin .meta,.soc small,.mini,.timeline,.chk,.demo-note,.empty{font-size:16px!important;color:#1c2630!important}
label.fl{font-size:16px!important;color:#1c2630!important}
.pill{font-size:16px!important;border-radius:2px!important}
.tile span,.userpill,.userpill .linkbtn,.btn,.btn.small,.linkbtn{font-size:16px!important}
.tile span,.userpill{color:#1c2630!important}
#tiles>:nth-child(4){display:none}#tiles{grid-template-columns:repeat(3,minmax(0,1fr))!important}
#compareGo,[data-pick],a[href*="tab=fc-history"],a[href*="tab=judge-profile"]{display:none!important}
</style>
"""


def research_workbench_page(html: str) -> str:
    """The Workbench page for a visitor of the research demo; the signed-in view and the plain demo get the page unchanged."""
    if not research_demo_on() or is_full_view():
        return html
    for old, new in _WB_SWAPS:
        html = html.replace(old, new)
    return html.replace("</head>", _WB_CSS + "</head>", 1)


def _research_demo_home(html: str) -> str:
    """Research demo: Home loses what points at hidden pages (the tour, "See what is coming", the pasted-document preview)."""
    html = _TOUR_BUTTON.sub("", html)
    html = _HOME_SOON_BAND.sub("", html, count=1)
    html = html.replace(_HOME_ADDS_OLD, _HOME_ADDS_NEW, 1)
    # With the tour button gone, Search the library is the one button, so it takes the filled style.
    return html.replace('class="ha-btn ha-alt" href="/data-explorer?tab=search', 'class="ha-btn" href="/data-explorer?tab=search', 1)


_ANCHOR = re.compile(r'<a\b([^>]*?)\shref=(["\'])(/[^"\']*)\2([^>]*)>', re.I)
EMBED_CSS = (
    ".pv-embedded #devLink,.pv-embedded .page-header:has(>#researchViews)>:not(#researchViews){display:none!important}"
)
GREY_CSS = "a[data-demo-greyed]{color:#3d4a57!important;opacity:.65!important;pointer-events:none!important;cursor:default!important;text-decoration:none!important}"


def grey_closed_links(html: str) -> str:
    """Demo view: a link whose target the demo closes keeps its text but is greyed and not clickable (no href)."""

    def fix(match):
        path = match.group(3).replace("&amp;", "&").split("?")[0].split("#")[0]
        if not is_demo_closed(path):
            return match.group(0)
        rest = match.group(1) + match.group(4)
        return f'<a{rest} aria-disabled="true" tabindex="-1" title="Not available in the demo" data-demo-greyed>'

    return _ANCHOR.sub(fix, html)


_DEMOS_SECTION = re.compile(r'<section id="s6">.*?</section>\s*', re.S)


def drop_demos_section(html: str) -> str:
    """Demo view: the "Try it" demos move to the Future concepts subtab, so the Roadmap page no longer embeds them."""
    return html if is_full_view() else _DEMOS_SECTION.sub("", html, count=1)


_PREVIEW_NOTE = (
    '<div class="pv-note" role="note"><strong>PREVIEW.</strong> Demonstration only. Not to be used for work yet.</div>'
)

_COMING_SOON_BUTTON = '<button type="button" data-group="csoon" aria-pressed="false" aria-controls="researchViews">Coming Soon</button>'


def _cs_tab(key: str, label: str, panel: str) -> str:
    return (
        f'<button class="tab" type="button" data-nav-group="csoon" data-tab="{key}" aria-pressed="false" '
        f'aria-controls="{panel}" hidden>{label}</button>'
    )


_COMING_SOON_TABS = "\n".join(
    [
        _cs_tab("cs-roadmap", "Where iLit is going", "comingSoonPanel"),
        _cs_tab("cs-live", 'Live reader<span class="pv-badge">PREVIEW</span>', "comingSoonPanel"),
        _cs_tab("cs-fc", 'FC Activity<span class="pv-badge">PREVIEW</span>', "fcAnalyticsPanel"),
    ]
)

# Runs inside the explorer's own script, after the pitch navigation, so it can use pitchSoon, researchGroups and friends.
_COMING_SOON_SCRIPT = (
    "Object.assign(pitchSoon,{"
    "'cs-roadmap':{name:'Where iLit is going',text:'',kind:'page',target:'/roadmap/coming-soon',group:'csoon',navTab:'cs-roadmap',flat:true},"
    "'cs-live':{name:'Live reader',text:'',kind:'page',target:'/live-analysis',group:'csoon',navTab:'cs-live',flat:true},"
    "'cs-fc':{name:'FC Activity',text:'',kind:'panel',target:'fc-analytics',group:'csoon',navTab:'cs-fc'}});\n"
    "for(const k of ['roadmap-overview','roadmap-tour'])pitchSoon[k]=pitchSoon['cs-roadmap'];\n"
    "pitchSoon['roadmap-demos']=pitchSoon['cs-roadmap'];\n"
    "researchGroups.csoon=['soon'];lastGroupTabs.csoon='cs-roadmap';pitchLabels.csoon='Coming soon';pitchCleanStart.csoon='cs-roadmap';\n"
)
_SCRIPT_MARKER = "function restoreResearchNavigation(){"


def _add_coming_soon_tab(html: str) -> str:
    """Demo view: Home is About only; a Coming Soon tab holds Where iLit is going, Live reader and FC Activity."""
    html = re.sub(r'<button[^>]*data-tab="roadmap-overview"[^>]*>.*?</button>', "", html, flags=re.S)
    html = re.sub(r'(<button[^>]*data-group="research"[^>]*>.*?</button>)', lambda m: m.group(1) + "\n" + _COMING_SOON_BUTTON, html, count=1, flags=re.S)
    html = re.sub(r'(<nav id="researchViews".*?)(</nav>)', lambda m: m.group(1) + _COMING_SOON_TABS + "\n" + m.group(2), html, count=1, flags=re.S)
    if html.count(_SCRIPT_MARKER) == 1:
        html = html.replace(_SCRIPT_MARKER, _COMING_SOON_SCRIPT + _SCRIPT_MARKER, 1)
    html = html.replace(
        '<section id="fcAnalyticsPanel" class="panel-card search-layout fcx" hidden>',
        '<section id="fcAnalyticsPanel" class="panel-card search-layout fcx" hidden>' + _PREVIEW_NOTE,
        1,
    )
    return html

_BANNER_STYLE = "margin:0 0 14px;padding:18px 22px;border:1px solid #d9c48a;background:#fdf8e8;color:#1c2630;border-radius:2px;font-size:16px;line-height:1.55"


def _live_banner(*lines: str) -> str:
    """The Live reader's demonstration notice: one headline, then each sentence on its own line."""
    return (
        f'<div id="demoLiveBanner" role="note" style="{_BANNER_STYLE}">'
        "<strong>Demonstration only. Not to be used for work yet.</strong><ul>"
        + "".join(f"<li>{line}</li>" for line in lines)
        + "</ul></div>"
    )


LIVE_ANALYSIS_BANNER = _live_banner(
    "Use public or made-up documents only: no real client or case information.",
    "Your document is read in memory, not saved, and not sent to any AI or third party.",
    "Results are experimental and unchecked.",
)

# The in-browser page reads the draft in the browser and sends only the cited case and statute names to the site.
LIVE_ANALYSIS_BANNER_PRIVATE = _live_banner(
    "Use public or made-up documents only: no real client or case information.",
    "Your document\u2019s text is read in your browser and not saved. Only the names of cited cases and statutes are sent to the site to look them up.",
    "It is not sent to any AI model or passed on to any other service (the connection is carried by Cloudflare).",
    "Results are experimental and unchecked.",
)

_DEMO_LIVE_BAR = (
    '<header class="topbar">\n'
    '<a class="brand-home" id="brandHome" href="/data-explorer?tab=about&amp;group=info" title="Back to Home" aria-label="ILIT, Immigration Litigation Intelligence Tool: back to Home"><span class="brand-name">iLit</span><span class="brand-sub">Immigration Litigation Intelligence Tool</span></a>\n'
    '<nav class="research-nav primary-groups" aria-label="Primary navigation">\n'
    '<a class="primary-link" href="/data-explorer?tab=about&amp;group=info">Home</a>\n'
    '<a class="primary-link" href="/data-explorer?tab=search&amp;group=research">Research</a>\n'
    '<a class="primary-link active" href="/data-explorer?tab=cs-live&amp;group=csoon" aria-current="page">Coming Soon</a>\n'
    "</nav>\n</header>"
)


LIVE_PATH_DIAGRAM = (
    '<style id="laPathCss">'
    '.la-path{margin:14px 0;border:1px solid #cdd5dc;border-radius:2px;background:#ffffff;color:#1c2630;font-size:16px;line-height:1.5}'
    '.la-path summary{cursor:pointer;padding:10px 14px;font-weight:600;font-size:16px;background:#f3f5f7;border-radius:2px}'
    '.la-path[open] summary{border-bottom:1px solid #cdd5dc;border-radius:2px 6px 0 0}'
    '.la-path .lp-body{padding:14px}'
    '.la-path .lp-flow{display:flex;flex-wrap:wrap;gap:8px;align-items:stretch}'
    '.la-path .lp-step{flex:1 1 150px;min-width:140px;border:1px solid #cdd5dc;border-radius:2px;background:#f3f5f7;padding:9px 11px}'
    '.la-path .lp-step b{display:block;margin-bottom:2px}'
    '.la-path .lp-step small{color:#3d4a57;font-size:16px}'
    '.la-path .lp-arrow{align-self:center;color:#3d4a57}'
    '.la-path .lp-not{margin-top:12px;padding:9px 12px;border:1px solid #cdd5dc;border-left:3px solid #8a5a00;border-radius:2px;background:#ffffff}'
    '.la-path .lp-not ul{margin:4px 0 0 18px;padding:0}'
    '.la-path .lp-note{margin-top:10px;color:#3d4a57;font-size:16px}'
    '@media(max-width:640px){.la-path .lp-arrow{display:none}}'
    '</style>'
    '<details class="la-path" id="laPath"><summary>Where your document goes</summary><div class="lp-body">'
    '<div class="lp-flow">'
    '<div class="lp-step"><b>1. Your browser</b><small>You choose a file or paste text.</small></div><span class="lp-arrow" aria-hidden="true">&rarr;</span>'
    '<div class="lp-step"><b>2. This site\u2019s server (reached through Cloudflare)</b><small>The file or text is sent over an encrypted connection to the site\u2019s own computer.</small></div><span class="lp-arrow" aria-hidden="true">&rarr;</span>'
    '<div class="lp-step"><b>3. Read in memory</b><small>The text is pulled out and checked with fixed rules for case citations and statutes.</small></div><span class="lp-arrow" aria-hidden="true">&rarr;</span>'
    '<div class="lp-step"><b>4. Library lookup</b><small>Citations are matched against the public case library. The library is only read, never changed.</small></div><span class="lp-arrow" aria-hidden="true">&rarr;</span>'
    '<div class="lp-step"><b>5. Back to you</b><small>The result comes back to this page. The server then drops your document.</small></div>'
    '</div>'
    '<div class="lp-not"><b>What does not happen</b><ul>'
    '<li>The document is not saved by the site and is not added to the library.</li>'
    '<li>It is not sent to any AI model, and not passed on to any other service (the connection itself is carried by Cloudflare).</li>'
    '</ul></div>'
    '<p class="lp-note">This is how the Preview works today. Use public or made-up documents only.</p>'
    '</div></details>'
)


_PRIVATE_NOTICES = re.compile(
    r'(<div class="la-privacy".*?</div>)(<details class="la-path" id="laPathPrivate"[^>]*>.*?</details>)', re.S
)
_NOTICE_FOLD_CSS = (
    "details.la-fold{margin:0 0 14px;border:1px solid #cdd5dc;border-radius:2px;background:#ffffff}"
    "details.la-fold>summary{cursor:pointer;padding:10px 14px;font-weight:600;font-size:16px;color:#1b4f8f}"
    "details.la-fold[open]>summary{border-bottom:1px solid #cdd5dc}"
    "details.la-fold>.la-privacy,details.la-fold>.la-path{margin:12px 14px}"
)


def fold_private_notices(html: str) -> str:
    """Demo view, in-browser Live Analysis: the privacy note and the path strip sit behind one closed link, so the
    demonstration banner is the only notice before the paste box. Their text is unchanged; it says exactly what is sent."""
    return _PRIVATE_NOTICES.sub(
        lambda m: '<details class="la-fold" id="laNotices"><summary>Where your document goes, and what is sent</summary>'
        + m.group(1) + m.group(2) + "</details>",
        html, count=1,
    )


# Demo view: the page is titled as its tab (Live reader) and asks for public or made-up documents from its first line.
_LIVE_READER_WORDS = (
    ('<div class="eyebrow">Workbench</div><h2>Live Analysis</h2>', "<h2>Live reader</h2>"),
    ("&larr; Back to Live Analysis", "&larr; Back to Live reader"),
    (
        "Bring a memo, factum or decision and read it the way the case reader shows a decision: its case citations and statute "
        "references marked in the text, with the cited paragraph, the Act's provision text and the library's cited-by counts in the margin.",
        "Drop in a public or made-up memo, factum or decision and read it the way the site shows a decision. The cases and statutes "
        "it cites are marked, with the cited paragraph, the provision text and the cited-by count beside them.",
    ),
    (
        "Headings and paragraph numbers in an uploaded document are worked out from line shape (a heuristic), not read from the "
        "file's own styles. The case information panels that rely on a stored decision (judge and discussion units) are not available for your own text.",
        "Headings and paragraph numbers in an uploaded document are estimated from how the lines look, so some may be wrong. "
        "Panels that rely on a stored decision are not available for your own text.",
    ),
)
# Demo view: the input page fills the width like the other tabs, with the notice beside the boxes. The reader is untouched.
_LIVE_READER_CSS = (
    '#liveAnalysisPanel,#liveAnalysisPanel input,#liveAnalysisPanel textarea,#liveAnalysisPanel button{font-family:"IBM Plex Sans","Segoe UI",system-ui,Arial,sans-serif}'
    '#liveAnalysisPanel .page-header h2{font:600 30px/1.2 "Newsreader",Georgia,serif;margin:0 0 10px}'
    "#liveAnalysisPanel .page-header p{font-size:16px;line-height:1.55;margin:0 0 28px;max-width:none;color:#1c2630}"
    "#demoLiveBanner strong{display:block;font-size:17px;margin-bottom:8px}"
    "#demoLiveBanner ul{margin:0;padding-left:1.2em}#demoLiveBanner li{margin-bottom:6px}"
    "#liveAnalysisPanel .la-drop{padding:44px 18px}#liveAnalysisPanel .la-paste textarea{min-height:220px}"
    "#liveAnalysisPanel .la-note{font-size:16px;max-width:none}"
    "html.pv-embedded body:not(.live-doc-open){background:#ffffff}"
    "html.pv-embedded body:not(.live-doc-open) main.center-pane{padding:0}"
    "html.pv-embedded #liveAnalysisPanel{border:0;border-radius:0;padding:48px;background:transparent;box-shadow:none}"
    "@media(max-width:999px){html.pv-embedded #liveAnalysisPanel{padding:24px 16px}}"
    "@media(min-width:1000px){"
    "#liveAnalysisPanel:not([hidden]){display:grid;grid-template-columns:minmax(0,1fr) 440px;grid-template-rows:auto auto 1fr;column-gap:48px;align-items:start}"
    "#liveAnalysisPanel>*{grid-column:1;max-width:none}"
    "#liveAnalysisPanel>.page-header{grid-column:1/-1}"
    "#liveAnalysisPanel>.la-inputs{grid-row:2/span 2}"
    "#liveAnalysisPanel>#demoLiveBanner{grid-column:2;grid-row:2;margin:0}"
    "#liveAnalysisPanel>#laNotices,#liveAnalysisPanel>#laPath{grid-column:2;grid-row:3;margin:12px 0 0;align-self:start}"
    "}"
)


def apply_demo_view_to_live_page(html: str) -> str:
    """Live Analysis for the demo view: three-tab top bar, the 'not for work yet' banner, no Workbench pin button, a Dev link."""
    if is_full_view():
        return html
    html = re.sub(r'<header class="topbar">.*?</header>', lambda _m: _DEMO_LIVE_BAR, html, count=1, flags=re.S)
    private = 'id="laPathPrivate"' in html
    html = html.replace('<div class="la-privacy"', (LIVE_ANALYSIS_BANNER_PRIVATE if private else LIVE_ANALYSIS_BANNER) + ('' if 'id="laPathPrivate"' in html else LIVE_PATH_DIAGRAM) + '<div class="la-privacy"', 1)
    html = fold_private_notices(html)
    for old, new in _LIVE_READER_WORDS:
        html = html.replace(old, new, 1)
    html = html.replace("</head>", '<style id="demoViewOff">#laPinAll,#laPinMsg{display:none!important}' + _NOTICE_FOLD_CSS + _LIVE_READER_CSS + GREY_CSS + EMBED_CSS + '</style><script>if(window.self!==window.top)document.documentElement.classList.add("pv-embedded")</script></head>', 1)
    html = grey_closed_links(html)
    at = html.rfind("</body>")
    return html if at < 0 else html[:at] + _DEV_LINK + html[at:]


# Thin black bar for a signed-in visitor on every HTML page. No script. Sign out clears the cookie and returns to the demo.
_BAR_MAX = 8 * 1024 * 1024
_BODY_TAG = re.compile(rb"<body\b[^>]*>", re.I)


def dev_bar_html(role: str) -> bytes:
    return (
        '<div id="devViewBar" style="background:#111;color:#fff;font:600 16px/1 system-ui,sans-serif;letter-spacing:.08em;'
        'padding:6px 12px;display:flex;justify-content:space-between;align-items:center;position:relative;z-index:2147483000">'
        f'<span>DEV VIEW \u00b7 {role}</span>'
        '<a href="/signin/logout" rel="nofollow" style="color:#fff;font-weight:400;letter-spacing:0;text-decoration:underline">Sign out</a></div>'
    ).encode("utf-8")


def add_dev_bar(body: bytes, role: str) -> bytes:
    match = _BODY_TAG.search(body)
    return body if match is None else body[: match.end()] + dev_bar_html(role) + body[match.end():]


def _cookie_from_scope(scope) -> str | None:
    for name, value in scope.get("headers") or []:
        if name == b"cookie":
            for part in value.decode("latin-1").split(";"):
                key, _, val = part.strip().partition("=")
                if key == VIEW_COOKIE:
                    return val
    return None


class SiteViewMiddleware:
    """Pure ASGI. Sets the visitor's role, closes the demo view's routes, limits the claude role."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not demo_view_on():
            return await self.app(scope, receive, send)
        role = read_view_cookie(_cookie_from_scope(scope))
        token = _role.set(role)
        try:
            path, method = scope.get("path", ""), scope.get("method", "GET")
            if role is None and (
                is_demo_closed(path)
                or fc_person_filter_refused(path, scope.get("query_string", b""))
                or explorer_statistics_refused(path, scope.get("query_string", b""))
                or search_judge_slice_refused(path, scope.get("query_string", b""))
            ):
                return await self._refuse(send, 404, "Not Found", private=False)
            if role == "claude" and not claude_may(method, path):
                return await self._refuse(send, 403, "This session may read but not change the site.", private=True)
            send = self._vary(send, private=role is not None)
            if role is not None and method == "GET":
                send = self._bar(send, role)
            return await self.app(scope, receive, send)
        finally:
            _role.reset(token)

    @staticmethod
    def _bar(send, role: str):
        """Add the DEV VIEW bar to a 200 text/html response that is uncompressed and not a download. The body is held until
        complete (the site has no streaming HTML), up to _BAR_MAX; anything larger passes through untouched."""
        held: list = []
        chunks: list[bytes] = []

        async def wrapped(message):
            if message["type"] == "http.response.start" and not held:
                headers = {n.lower(): v for n, v in message.get("headers") or []}
                ctype = headers.get(b"content-type", b"").lower()
                eligible = (
                    message.get("status") == 200
                    and ctype.startswith(b"text/html")
                    and b"content-encoding" not in headers
                    and b"content-disposition" not in headers
                )
                if eligible:
                    held.append(message)
                    return
                await send(message)
                return
            if held and message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
                if sum(map(len, chunks)) > _BAR_MAX:                           # too big: send what we hold, untouched
                    await send(held.pop())
                    for ch in chunks[:-1]:
                        await send({"type": "http.response.body", "body": ch, "more_body": True})
                    await send({**message, "body": chunks[-1]})
                    chunks.clear()
                    return
                if message.get("more_body"):
                    return
                start, body = held.pop(), add_dev_bar(b"".join(chunks), role)
                headers = [(n, v) for n, v in start.get("headers") or [] if n.lower() != b"content-length"]
                headers.append((b"content-length", str(len(body)).encode()))
                await send({**start, "headers": headers})
                await send({"type": "http.response.body", "body": body})
                return
            await send(message)

        return wrapped

    @staticmethod
    def _vary(send, private: bool):
        async def wrapped(message):
            if message["type"] == "http.response.start":
                headers, vary = [], []
                for n, v in message.get("headers") or []:
                    if n.lower() == b"vary":
                        vary += [x.strip() for x in v.split(b",") if x.strip()]
                    else:
                        headers.append((n, v))
                if b"cookie" not in {x.lower() for x in vary}:
                    vary.append(b"Cookie")
                headers.append((b"vary", b", ".join(vary)))
                if private:
                    headers = [(n, v) for n, v in headers if n.lower() != b"cache-control"]
                    headers.append((b"cache-control", b"private, no-store"))
                message = {**message, "headers": headers}
            await send(message)

        return wrapped

    async def _refuse(self, send, status: int, detail: str, private: bool):
        body = json.dumps({"detail": detail}).encode("utf-8")
        headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"vary", b"Cookie")]
        if private:
            headers.append((b"cache-control", b"private, no-store"))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})
