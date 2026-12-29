"""Addresses of the cases by side pages (see ``cases_by_side.py``). Without the file behind them they answer 404."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse

from . import cases_by_side
from .pages.cases_by_side import case_html, front_html, issue_html


def _file() -> cases_by_side.Sides:
    sides = cases_by_side.current()
    if sides is None:
        raise HTTPException(status_code=404, detail="Not found")
    return sides


router = APIRouter(tags=["cases"])


@router.get("/cases-by-side", response_class=HTMLResponse, include_in_schema=False)
def cases_by_side_page(q: str = Query("", max_length=300), sides: cases_by_side.Sides = Depends(_file)) -> HTMLResponse:
    query = " ".join(q.split())
    issues = sides.search(query) if query else sides.argued_most()
    return HTMLResponse(front_html(query, issues, sides.cases(query) if query else [], list(sides.issues.values()), sides.about))


@router.get("/cases-by-side/issue/{slug}", response_class=HTMLResponse, include_in_schema=False)
def cases_by_side_issue_page(slug: str, sides: cases_by_side.Sides = Depends(_file)) -> HTMLResponse:
    data = sides.issue(slug)
    if data is None:
        raise HTTPException(status_code=404, detail="Not found")
    return HTMLResponse(issue_html(data))


@router.get("/cases-by-side/case/{case_id}", response_class=HTMLResponse, include_in_schema=False)
def cases_by_side_case_page(case_id: int, sides: cases_by_side.Sides = Depends(_file)) -> HTMLResponse:
    data = sides.case(case_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Not found")
    return HTMLResponse(case_html(data))


@router.get("/api/cases-by-side")
def sides_for_a_search(q: str = Query("", max_length=300)) -> dict[str, Any]:
    """The issue or the case a search is about, for the line above the search results. An empty url without one, or without the file."""
    sides, query = cases_by_side.current(), " ".join(q.split())
    found = sides.answer(query) if sides and query else None
    if not found:
        return {"url": ""}
    if case := found.get("case"):
        return {"kind": "case", "name": case["name"], "url": cases_by_side.case_address(case["id"])}
    return {"kind": "issue", "name": found["issue"]["name"], "url": cases_by_side.issue_address(found["issue"])}


@router.get("/api/cases-by-side/case/{case_id}")
def sides_of_a_case(case_id: int) -> dict[str, Any]:
    """The issues each side cites a case on, and the paragraphs named, for the panel in the reader. Empty without the file."""
    sides = cases_by_side.current()
    return sides.for_reader(case_id) if sides else {"issues": [], "more": 0, "url": ""}
