"""Home > About: the one-page introduction that opens the site and the main tour."""

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from backend import routes
from backend.main import app
from backend.pages.pitch_nav import pitch_soon_info

PAGES = Path(__file__).resolve().parents[1] / "backend" / "pages"


def _html() -> str:
    return routes._data_explorer_page_html()


def test_home_is_the_first_tab_with_about_and_coming_soon_sub_tabs():
    html = _html()
    header = html.split('<header class="topbar">', 1)[1].split("</header>", 1)[0]
    assert re.search(r'data-group="info"[^>]*>Home</button>', header)
    assert ">Coming soon</button>" not in header and ">About</button>" not in header
    assert re.search(r'data-nav-group="info" data-tab="about"[^>]*aria-controls="homeAboutPanel"[^>]*>About</button>', html)
    assert re.search(r'data-nav-group="info" data-tab="roadmap-overview"[^>]*>Coming soon</button>', html)
    assert pitch_soon_info()["roadmap-overview"]["group"] == "info"   # the public preview now sits under Home


def test_the_old_about_page_is_kept_under_development():
    html = _html()
    assert re.search(r'data-nav-group="dev" data-tab="dev-about"[^>]*aria-controls="aboutPanel"[^>]*>About \(stored\)</button>', html)
    assert 'id="aboutPanel"' in html and 'id="aboutOverviewPane"' in html and 'id="aboutHowPane"' in html   # stored, not deleted
    assert "activeResearchPanels.about='homeAboutPanel'" in html and "activeResearchPanels['dev-about']='aboutPanel'" in html
    assert "'about-how':'dev-about'" in html   # old How it works addresses open the stored page


def test_home_about_says_what_daniel_approved():
    page = (PAGES / "home_about.html").read_text(encoding="utf-8")
    assert page.count('id="homeAbout"') == 1
    assert "Welcome to iLit" in page and "ool</h1>" in page                       # the title page: the full name, with the capitals picked out
    assert "A comprehensive library of immigration litigation, designed for the CBSA Hearings and Litigation Division." in page
    assert "More data.<br>Better insights.<br>Improved outcomes." in page
    assert "decisions and counting" in page and "About 3 minutes" not in page      # Daniel: the button must not promise a length
    assert "other government stakeholders" in page and "Lawyers" not in page       # Who it is for: the Division, and other government partners
    assert "Not affiliated with the Government of Canada" in page.replace("not affiliated", "Not affiliated")
    assert "private website on a personal computer" in page
    assert "Automatic daily updates are not switched on yet" in page                 # the import tools are built, not scheduled
    assert "Federal Court activity records" in page and "Case A cites Case B" in page and "Statutes cited" in page
    assert "Where files go" in page and "What happens to those files" not in page   # one graph; the files-by-step funnel is gone
    assert "The website, in three parts" not in page                                 # Daniel removed the three-parts section
    assert "CanLII" in page                                                          # named once, in What it adds / What iLit is not
    assert "data-ilit-tour-start" in page and 'id="homeSeeComing"' in page


def test_home_counts_are_read_live_not_typed_in():
    page = (PAGES / "home_about.html").read_text(encoding="utf-8")
    assert "fetch('/api/about/stats')" in page and "fetch('/api/about/library')" in page
    for key in ("cases", "citations", "fcFiles", "fcDecisions"):
        assert f'data-home="{key}"' in page


def test_home_is_not_a_presentation_and_the_tour_button_sits_on_the_title_page():
    steps = json.loads((PAGES / "site_tour_steps.json").read_text(encoding="utf-8"))["steps"]
    assert not [step["id"] for step in steps if step["id"].startswith("home-")]       # the reader moves through About themselves
    assert steps[0]["url"] == "/data-explorer?tab=about" and steps[0]["target"] == "#homeIntro"   # the tour starts on the title page
    page = (PAGES / "home_about.html").read_text(encoding="utf-8")
    assert 'id="homeIntro"' in page
    assert page.count("data-ilit-tour-start") == 1 and page.count('id="homeButtons"') == 1
    assert "data-ilit-tour-short" not in page and "Short tour" not in page             # one tour, one button
    assert page.index("data-ilit-tour-start") < page.index('id="homeAboutIntro"')   # Take the tour is on the title page, above everything else
    assert page.index('id="homeButtons"') > page.index('id="homeNot"')                # See what is coming closes the page


def test_home_coming_soon_is_the_new_preview_and_the_old_one_is_kept_under_development():
    client = TestClient(app)
    page = client.get("/roadmap/coming-soon")
    assert page.status_code == 200
    assert "Where iLit is going" in page.text and "personal proof of concept" in page.text
    assert "/roadmap/coming-soon-demo" in page.text and 'id="hz"' in page.text
    assert "Take a tour" in page.text and "ilitTour.start" in page.text and "Amber notes" not in page.text and "mock-up to workshop" not in page.text
    for key in ("cases", "citations", "files", "docket"):
        assert re.search(r'data-live=\\?"' + key + r'\\?"', page.text), key   # some sit inside a script string, with escaped quotes
    assert "fetch('/api/about/stats')" in page.text and "fetch('/api/about/library')" in page.text
    demo = client.get("/roadmap/coming-soon-demo")
    assert demo.status_code == 200 and "Argument breakdown" in demo.text
    for call in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket"):
        assert call not in demo.text
    explorer = client.get("/data-explorer").text
    assert '"target": "/roadmap/coming-soon"' in explorer or "/roadmap/coming-soon" in explorer
    assert "Coming soon (stored)" in explorer and "/roadmap/preview" in explorer
    assert client.get("/roadmap/preview").status_code == 200


def test_demo_home_counts_only_federal_court_appeal_and_supreme_court():
    """Daniel (2026-11-09): the demo site says about 55k decisions, not the whole library's 75k."""
    page = (PAGES / "home_about_demo.html").read_text(encoding="utf-8")
    assert "75,677" not in page and "1.53 million" not in page
    assert "Immigration and Refugee Board" not in page
    assert page.count('data-home="cases">54,709<') == 2 and 'data-home="citations">1.34 million<' in page
    assert "set('cases',fmt(d.cases))" not in page and "big(d.citations)" not in page   # the whole-library totals are not used
    assert "set('cases',fmt(total))" in page and "d.citations_three_courts" in page
    about = (PAGES / "coming_soon_demo_about.html").read_text(encoding="utf-8")   # Coming Soon > Where iLit is going
    assert "75,677" not in about and "Immigration and Refugee Board" not in about
    assert "Federal Court, Federal Court of Appeal or Supreme Court" in about
    tour = (Path(__file__).resolve().parents[1] / "site_assets" / "tour_window" / "tour_data_demo.json").read_text(encoding="utf-8")
    assert "75,677" not in tour and "75k" not in tour


def test_about_library_counts_citations_from_the_three_courts():
    from unittest.mock import MagicMock

    from backend.analytics_service import _fetch_about_library_impl

    db = MagicMock()
    db.execute.return_value.all.return_value = [("FC", 30, 2001, 2026)]
    db.scalar.side_effect = [2, 1234]
    result = _fetch_about_library_impl(db)
    assert result["without_text"] == 2 and result["citations_three_courts"] == 1234
    sql = str(db.scalar.call_args_list[1].args[0])
    assert "JOIN cases" in sql and "cases.court IN" in sql


def test_demo_home_layout_approved_2026_11_12():
    """Daniel (2026-11-12): top box unchanged, no bubbles, a three-step How it works, a two-box library, one short disclaimer."""
    page = (PAGES / "home_about_demo.html").read_text(encoding="utf-8")
    assert "Welcome to iLit" in page and "More data.<br>Better insights.<br>Improved outcomes." in page   # the top box stays
    assert 'id="homeNot"' not in page and "ha-nots" not in page                       # the four bubbles are gone
    assert "ha-steps4" not in page and 'id="homeCitations"' not in page and 'id="homeFiles"' not in page   # old graphics gone
    order = [page.index(f'id="{key}"') for key in ("homeIntro", "homeAboutIntro", "homeHow", "homeLibrary", "homeButtons", "homeDisclaimer")]
    assert order == sorted(order)
    how = page[page.index('id="homeHow"'): page.index('id="homeLibrary"')]
    assert "Illustration, not a real decision" in how and "2024 FC 0000" in how      # the example is marked as invented
    assert "section 25 of the Act" in how and "section 96" not in how                  # never a refugee example
    assert "Nothing you type goes to an AI model." in how
    library = page[page.index('id="homeLibrary"'): page.index('id="homeButtons"')]
    assert "Record of ALL IMM cases ever filed." in library and "218" not in library
    assert "most linked to the paragraph" not in page and "comprehensive" not in page.lower()
    for key in ("courtFC", "courtSCC", "courtFCA", "cases", "citations", "fcFiles", "fcRatio"):
        assert f'data-home="{key}"' in library, key
    assert "A research aid, not legal advice. Not official." in page
    assert "takes minutes, not hours" not in page and "the aim is to answer" in page   # no unmeasured time claim


def test_demo_where_ilit_is_going_page_approved_2026_11_12():
    about = (PAGES / "coming_soon_demo_about.html").read_text(encoding="utf-8")
    assert "<h1>Where iLit is going</h1>" in about and "It is not ready to be used for real work." in about
    for words in ("Not official.", "the CBSA has not endorsed it", "It can be wrong.", "No AI when you search."):
        assert words in about, words
    assert "Phases 1 to 3 are a plan. None is approved, and phases 2 and 3 would need CBSA approval." in about
    assert "could move onto Government of Canada infrastructure" in about and "An idea: a private AI" in about
    assert "iLit writes" not in about and "Refugee" not in about
    assert about.count('target="_top"') == about.count("<a ")                          # every link leaves the frame
