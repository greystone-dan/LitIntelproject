"""The "Take a tour" window: a recorded walk through the real site.

The tour plays from pictures of the live site taken once, with the highlights, the pointer and the
cards drawn on top. Every step (its words, highlight boxes, card position, pointer path and which
picture to show) is plain data in ``site_assets/tour_window/tour_data.json`` (the recorded screens sit
beside it in ``img/``). The window reads only that data and those pictures: no database query, no
outside request, no AI call, and nothing is written. The visitor only presses Next, Back or Exit.
``/tour-window.js`` is the small script that opens the window over any page; the window itself is the
page at ``/tour-window/``. After a re-capture, bump ``config.version`` in the data so browsers fetch the
new pictures.

Two tours share the player: ``tour_data.json`` walks the full site (signed-in view, or the site with the demo view
off), and ``tour_data_demo.json`` walks only the demo view (Home, Research, Coming Soon), recorded on 6 Nov 2026.
Its pictures are the ``d_*.webp`` files.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

_PAGES = Path(__file__).resolve().parent / "pages"
_ASSETS = Path(__file__).resolve().parent.parent / "site_assets" / "tour_window"
_IMAGE_NAME = re.compile(r"^[A-Za-z0-9_]+\.webp$")


@lru_cache(maxsize=1)
def window_html() -> str:
    return (_PAGES / "tour_window.html").read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def full_window_data() -> str:
    from .judge_feature import filter_window_data, judge_profiles_enabled

    text = (_ASSETS / "tour_data.json").read_text(encoding="utf-8")
    return text if judge_profiles_enabled(per_visitor=False) else json.dumps(filter_window_data(json.loads(text)), ensure_ascii=False)


@lru_cache(maxsize=1)
def demo_window_data() -> str:
    return (_ASSETS / "tour_data_demo.json").read_text(encoding="utf-8")


def demo_tour_active() -> bool:
    """True for a visitor who sees the demo view: the demo switch is on and they hold no valid sign-in cookie."""
    from .site_view import demo_view_on, is_full_view

    return demo_view_on() and not is_full_view()


def window_data() -> str:
    """The tour this visitor gets: the demo tour in the demo view, the full-site tour otherwise."""
    return demo_window_data() if demo_tour_active() else full_window_data()


@lru_cache(maxsize=1)
def window_steps() -> list[dict]:
    """Steps of the full-site tour."""
    return json.loads(full_window_data())["moments"]


@lru_cache(maxsize=1)
def demo_window_steps() -> list[dict]:
    return json.loads(demo_window_data())["moments"]


@lru_cache(maxsize=1)
def window_loader() -> str:
    return (_PAGES / "tour_window_loader.js").read_text(encoding="utf-8")


def window_image(name: str) -> bytes | None:
    """One recorded screen, or None for a name that is not a plain .webp in the tour's own folder."""
    if not _IMAGE_NAME.match(name):
        return None
    path = _ASSETS / "img" / name
    return path.read_bytes() if path.is_file() else None


def referenced_images() -> set[str]:
    """Every picture either tour names (used by the tests to catch a missing or an unused file)."""
    names: set[str] = set()
    for text in ((_ASSETS / "tour_data.json").read_text(encoding="utf-8"), demo_window_data()):
        data = json.loads(text)
        names.add(data["config"]["intro"]["frame"])
        for step in data["moments"]:
            names.add(step["final"])
            for action in step["actions"]:
                names.update([action["src"]] if "src" in action else [])
                names.update(action.get("frames", []))
    return {Path(name).name for name in names}
