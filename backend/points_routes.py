"""Addresses of the points of law pages (see ``points_of_law.py``). Without the points file they answer 404."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse

from . import points_of_law
from .pages.points_of_law import point_html, search_html


def _file() -> points_of_law.Points:
    points = points_of_law.current()
    if points is None:
        raise HTTPException(status_code=404, detail="Not found")
    return points


router = APIRouter(tags=["cases"])


@router.get("/points-of-law", response_class=HTMLResponse, include_in_schema=False)
def points_of_law_page(q: str = Query("", max_length=300), sort: str = "match", points: points_of_law.Points = Depends(_file)) -> HTMLResponse:
    query = " ".join(q.split())
    sort = sort if sort in points_of_law.SORTS else "match"
    found = points.search(query) if query else points.relied_on_lately()
    return HTMLResponse(search_html(query, sort, (points_of_law.ordered(found, sort) if query else found), len(found), points.about, points.usual))


@router.get("/api/points-of-law")
def points_for_a_search(q: str = Query("", max_length=300)) -> dict[str, Any]:
    """How many points of law answer a search, and the best one, for the line above the search results. 0 without the points file."""
    points, query = points_of_law.current(), " ".join(q.split())
    found = points.search(query) if points and query else []
    if not found:
        return {"count": 0}
    return {"count": len(found), "statement": found[0]["statement"], "url": "/points-of-law?" + urlencode({"q": query})}


@router.get("/points-of-law/{case_id}/{paragraph}", response_class=HTMLResponse, include_in_schema=False)
def point_of_law_page(case_id: int, paragraph: int, side: str = "", page: int = Query(1, ge=1), points: points_of_law.Points = Depends(_file)) -> HTMLResponse:
    data = points.page(case_id, paragraph, side, page)
    if data is None:
        raise HTTPException(status_code=404, detail="Not found")
    return HTMLResponse(point_html(data))
