"""The iLit visual style as one stylesheet, shared by every page that carries it.

``ilit_style.css`` holds the colours, the type and the parts that repeat. Pages that are built from a Python
string put it in with ``inject_style(html)``, last in the head so it wins where two rules meet. The Data Explorer
page does the same for itself in ``data_explorer.py`` (before the phone layout). Written down in docs/DESIGN.md.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

_CSS = Path(__file__).resolve().parent / "ilit_style.css"


@lru_cache(maxsize=1)
def style_css() -> str:
    return _CSS.read_text(encoding="utf-8")


def style_tag() -> str:
    return '<style id="ilitStyle">\n' + style_css() + "</style>\n"


def inject_style(html: str) -> str:
    """Put the style block before the first ``</head>``; a page with no head is left as it is."""
    return html.replace("</head>", style_tag() + "</head>", 1)
