"""Addresses of the pages for often-cited decisions the library does not hold (see ``landmark_cases.py``)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from . import landmark_cases, v3_read
from .database import get_db
from .pages.cited_case import RESULT_NAMES, SORT_NAMES, cited_case_html, cited_cases_html


def _stored_citations() -> None:
    """The pages count from the v3 citation rows; without them there is nothing to show."""
    if not v3_read.enabled():
        raise HTTPException(status_code=404, detail="Not found")


router = APIRouter(tags=["cases"], dependencies=[Depends(_stored_citations)])


@router.get("/cited-case", response_class=HTMLResponse, include_in_schema=False)
def cited_cases_page(db: Session = Depends(get_db)) -> HTMLResponse:
    return HTMLResponse(cited_cases_html(landmark_cases.listing(db)))


@router.get("/cited-case/{slug}", response_class=HTMLResponse, include_in_schema=False)
def cited_case_page(
    slug: str, court: str = "", result: str = "", year: int | None = None, sort: str = "newest", page: int = Query(1, ge=1), db: Session = Depends(get_db)
) -> HTMLResponse:
    data = landmark_cases.page(
        db,
        slug,
        court=court if court in landmark_cases.COURT_NAMES else "",
        result=result if result in RESULT_NAMES else "",
        year=year,
        sort=sort if sort in SORT_NAMES else "newest",
        number=page,
    )
    if data is None:
        raise HTTPException(status_code=404, detail="Not found")
    return HTMLResponse(cited_case_html(data))


@router.get("/api/landmark-cases")
def find_landmark_cases(q: str = Query("", max_length=300), db: Session = Depends(get_db)) -> dict[str, list[dict]]:
    """Often-cited cases outside the library that a search names, for the line above the search results."""
    return {"results": landmark_cases.find(db, q)}
