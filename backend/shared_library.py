"""The shared JRU library: decisions saved for everyone on the team, with each note showing who wrote it.

Sign-in is the Workbench demo sign-in: a typed name kept in a cookie, no password. So the author label is only
the name someone typed, and anyone who can reach the site and types a name can read and write here. Because of that
the library stays closed until ``ILIT_SHARED_LIBRARY=1`` is set on the machine that runs the site (Daniel's call,
ideally once the site sits behind real sign-in). Nothing here calls a model or an outside service.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .database import Case, SharedLibraryItem, SharedLibraryNote, get_db
from .workbench import current_owner, display_name, live_cited_by, outcome_labels, paragraph_texts

router = APIRouter()

LIBRARY = "jru"
MAX_ITEMS = 5000
MAX_NOTES_PER_ITEM = 300
_NO_STORE = {"Cache-Control": "no-store"}


def shared_library_open() -> bool:
	return os.environ.get("ILIT_SHARED_LIBRARY", "").strip().lower() in {"1", "true", "yes", "on"}


class Member:
	def __init__(self, owner: str, name: str) -> None:
		self.owner = owner
		self.name = name


def member(request: Request) -> Member:
	if not shared_library_open():
		raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="The shared library is not open yet.")
	owner = current_owner(request)
	return Member(owner, display_name(request, owner))


def _json(payload: Any, code: int = 200) -> JSONResponse:
	return JSONResponse(payload, status_code=code, headers=_NO_STORE)


def _clean(text: str | None) -> str | None:
	return (text or "").strip() or None


# ------------------------------------------------------------------ payloads


def note_payload(note: SharedLibraryNote, me: Member, quote: str | None) -> dict[str, Any]:
	return {
		"id": note.id,
		"item_id": note.item_id,
		"paragraph": note.paragraph,
		"body": note.body,
		"quote": quote or "",
		"author": note.author,
		"mine": note.author_owner == me.owner,
		"created_at": note.created_at.isoformat() if note.created_at else None,
		"edited": note.updated_at is not None,
	}


def item_payload(
	item: SharedLibraryItem, case: Case | None, me: Member, *, cited_by: int | None, outcome: str | None, notes: int, paragraph_notes: int
) -> dict[str, Any]:
	return {
		"id": item.id,
		"case_id": item.case_id,
		"title": case.title if case else "(decision no longer in the library)",
		"citation": case.citation if case else None,
		"court": case.court if case else None,
		"date": case.date.isoformat() if case and case.date else None,
		"cited_by": cited_by if case else None,
		"outcome": outcome,
		"why": item.why or "",
		"why_by": item.why_by or "",
		"folder": item.folder or "",
		"added_by": item.added_by,
		"mine": item.added_owner == me.owner,
		"added_at": item.added_at.isoformat() if item.added_at else None,
		"notes": notes,
		"paragraph_notes": paragraph_notes,
	}


def _counts(db: Session, item_ids: list[int]) -> dict[int, tuple[int, int]]:
	if not item_ids:
		return {}
	rows = db.execute(
		select(
			SharedLibraryNote.item_id,
			func.count().filter(SharedLibraryNote.paragraph.is_(None)),
			func.count().filter(SharedLibraryNote.paragraph.is_not(None)),
		)
		.where(SharedLibraryNote.item_id.in_(item_ids))
		.group_by(SharedLibraryNote.item_id)
	).all()
	return {int(i): (int(general), int(para)) for i, general, para in rows}


def list_payload(db: Session, me: Member) -> list[dict[str, Any]]:
	items = db.scalars(
		select(SharedLibraryItem).where(SharedLibraryItem.library == LIBRARY).order_by(SharedLibraryItem.added_at.desc(), SharedLibraryItem.id.desc())
	).all()
	case_ids = [i.case_id for i in items]
	cases = {c.id: c for c in db.scalars(select(Case).where(Case.id.in_(case_ids or [0]))).all()}
	cited = live_cited_by(db, case_ids)
	outcomes = outcome_labels(db, case_ids)
	counts = _counts(db, [i.id for i in items])
	return [
		item_payload(
			i, cases.get(i.case_id), me, cited_by=cited.get(i.case_id, 0), outcome=outcomes.get(i.case_id),
			notes=counts.get(i.id, (0, 0))[0], paragraph_notes=counts.get(i.id, (0, 0))[1],
		)
		for i in items
	]


def detail_payload(db: Session, item: SharedLibraryItem, me: Member) -> dict[str, Any]:
	case = db.get(Case, item.case_id)
	notes = db.scalars(
		select(SharedLibraryNote).where(SharedLibraryNote.item_id == item.id).order_by(SharedLibraryNote.created_at, SharedLibraryNote.id)
	).all()
	quotes = paragraph_texts(case, {n.paragraph for n in notes if n.paragraph})
	general = [n for n in notes if n.paragraph is None]
	by_paragraph = sorted((n for n in notes if n.paragraph is not None), key=lambda n: (n.paragraph, n.id))
	payload = item_payload(
		item, case, me,
		cited_by=live_cited_by(db, [item.case_id]).get(item.case_id, 0),
		outcome=outcome_labels(db, [item.case_id]).get(item.case_id),
		notes=len(general), paragraph_notes=len(by_paragraph),
	)
	payload["note_list"] = [note_payload(n, me, None) for n in general]
	payload["paragraph_note_list"] = [note_payload(n, me, quotes.get(n.paragraph)) for n in by_paragraph]
	return payload


# ------------------------------------------------------------------ requests


class SaveRequest(BaseModel):
	case_id: int
	folder: str | None = Field(default=None, max_length=80)
	why: str | None = Field(default=None, max_length=2000)


class ItemUpdate(BaseModel):
	why: str | None = Field(default=None, max_length=2000)
	folder: str | None = Field(default=None, max_length=80)


class NoteRequest(BaseModel):
	body: str = Field(min_length=1, max_length=5000)
	paragraph: int | None = Field(default=None, ge=1, le=100000)


class NoteUpdate(BaseModel):
	body: str = Field(min_length=1, max_length=5000)


def _item(db: Session, item_id: int) -> SharedLibraryItem:
	item = db.scalar(select(SharedLibraryItem).where(SharedLibraryItem.id == item_id, SharedLibraryItem.library == LIBRARY))
	if item is None:
		raise HTTPException(status_code=404, detail="That decision is not in the shared library.")
	return item


def _note(db: Session, note_id: int) -> SharedLibraryNote:
	note = db.get(SharedLibraryNote, note_id)
	if note is None:
		raise HTTPException(status_code=404, detail="That note was not found.")
	return note


# ------------------------------------------------------------------ routes


@router.get("/workbench/api/shared/me", include_in_schema=False)
def shared_me(request: Request) -> JSONResponse:
	"""Whether the shared library is open, and who is signed in (a closed library is a normal answer, not an error)."""
	if not shared_library_open():
		return _json({"open": False})
	try:
		owner = current_owner(request)
	except HTTPException:
		return _json({"open": True, "signed_in": False})
	return _json({"open": True, "signed_in": True, "display": display_name(request, owner)})


@router.get("/workbench/api/shared/items", include_in_schema=False)
def shared_items(me: Member = Depends(member), db: Session = Depends(get_db)) -> JSONResponse:
	return _json({"items": list_payload(db, me)})


@router.get("/workbench/api/shared/state", include_in_schema=False)
def shared_state(request: Request, case_id: int, db: Session = Depends(get_db)) -> JSONResponse:
	"""For the reader's Save button: closed or signed out is a normal answer."""
	if not shared_library_open():
		return _json({"open": False})
	try:
		current_owner(request)
	except HTTPException:
		return _json({"open": True, "signed_in": False, "saved": False})
	item = db.scalar(select(SharedLibraryItem).where(SharedLibraryItem.library == LIBRARY, SharedLibraryItem.case_id == case_id))
	return _json({"open": True, "signed_in": True, "saved": item is not None, "item_id": item.id if item else None})


@router.post("/workbench/api/shared/items", include_in_schema=False)
def shared_save(body: SaveRequest, me: Member = Depends(member), db: Session = Depends(get_db)) -> JSONResponse:
	case = db.get(Case, body.case_id)
	if case is None:
		raise HTTPException(status_code=404, detail="That decision is not in the library.")
	item = db.scalar(select(SharedLibraryItem).where(SharedLibraryItem.library == LIBRARY, SharedLibraryItem.case_id == body.case_id))
	created = item is None
	if item is None:
		if db.scalar(select(func.count()).select_from(SharedLibraryItem).where(SharedLibraryItem.library == LIBRARY)) >= MAX_ITEMS:
			raise HTTPException(status_code=422, detail="The shared library is full.")
		why = _clean(body.why)
		item = SharedLibraryItem(
			library=LIBRARY, case_id=body.case_id, why=why, why_by=me.name if why else None, why_owner=me.owner if why else None,
			folder=" ".join((body.folder or "").split())[:80] or None, added_by=me.name, added_owner=me.owner,
		)
		db.add(item)
		db.commit()
	return _json({**detail_payload(db, item, me), "created": created}, 201 if created else 200)


@router.get("/workbench/api/shared/items/{item_id}", include_in_schema=False)
def shared_detail(item_id: int, me: Member = Depends(member), db: Session = Depends(get_db)) -> JSONResponse:
	return _json(detail_payload(db, _item(db, item_id), me))


@router.patch("/workbench/api/shared/items/{item_id}", include_in_schema=False)
def shared_update(item_id: int, body: ItemUpdate, me: Member = Depends(member), db: Session = Depends(get_db)) -> JSONResponse:
	item = _item(db, item_id)
	fields = body.model_fields_set
	if "why" in fields:
		# The reason belongs to whoever gave it; if there is none yet, anyone may give one.
		if item.why and me.owner not in {item.why_owner, item.added_owner}:
			raise HTTPException(status_code=403, detail=f"{item.why_by or item.added_by} wrote that reason, so only they can change it.")
		item.why = _clean(body.why)
		item.why_by = me.name if item.why else None
		item.why_owner = me.owner if item.why else None
	if "folder" in fields:
		item.folder = " ".join((body.folder or "").split())[:80] or None
	db.commit()
	return _json(detail_payload(db, item, me))


@router.delete("/workbench/api/shared/items/{item_id}", include_in_schema=False)
def shared_remove(item_id: int, me: Member = Depends(member), db: Session = Depends(get_db)) -> JSONResponse:
	item = _item(db, item_id)
	if item.added_owner != me.owner:
		raise HTTPException(status_code=403, detail=f"{item.added_by} saved this decision, so only they can remove it.")
	others = db.scalar(
		select(func.count()).select_from(SharedLibraryNote).where(SharedLibraryNote.item_id == item.id, SharedLibraryNote.author_owner != me.owner)
	)
	if others:
		raise HTTPException(status_code=409, detail="Other people have written notes on this decision, so it stays in the library.")
	db.delete(item)
	db.commit()
	return _json({"deleted": item_id})


@router.post("/workbench/api/shared/items/{item_id}/notes", include_in_schema=False)
def shared_add_note(item_id: int, body: NoteRequest, me: Member = Depends(member), db: Session = Depends(get_db)) -> JSONResponse:
	item = _item(db, item_id)
	if db.scalar(select(func.count()).select_from(SharedLibraryNote).where(SharedLibraryNote.item_id == item.id)) >= MAX_NOTES_PER_ITEM:
		raise HTTPException(status_code=422, detail="That decision already has the most notes allowed.")
	db.add(SharedLibraryNote(item_id=item.id, paragraph=body.paragraph, body=body.body.strip(), author=me.name, author_owner=me.owner))
	db.commit()
	return _json(detail_payload(db, item, me), 201)


@router.patch("/workbench/api/shared/notes/{note_id}", include_in_schema=False)
def shared_edit_note(note_id: int, body: NoteUpdate, me: Member = Depends(member), db: Session = Depends(get_db)) -> JSONResponse:
	note = _note(db, note_id)
	if note.author_owner != me.owner:
		raise HTTPException(status_code=403, detail=f"{note.author} wrote this note, so only they can change it.")
	note.body = body.body.strip()
	note.updated_at = datetime.now(timezone.utc)
	db.commit()
	return _json(detail_payload(db, _item(db, note.item_id), me))


@router.delete("/workbench/api/shared/notes/{note_id}", include_in_schema=False)
def shared_delete_note(note_id: int, me: Member = Depends(member), db: Session = Depends(get_db)) -> JSONResponse:
	note = _note(db, note_id)
	if note.author_owner != me.owner:
		raise HTTPException(status_code=403, detail=f"{note.author} wrote this note, so only they can remove it.")
	item = _item(db, note.item_id)
	db.delete(note)
	db.commit()
	return _json(detail_payload(db, item, me))
