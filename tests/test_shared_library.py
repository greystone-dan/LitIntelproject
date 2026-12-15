"""The shared JRU library: closed until switched on, one library for everyone, notes carry the author's typed name."""

from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pgvector.sqlalchemy import Vector
from sqlalchemy import create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import shared_library, workbench
from backend.database import Base, Case, CaseOutcome, Citation, SharedLibraryItem, SharedLibraryNote, get_db


@compiles(Vector, "sqlite")
def _sqlite_vector_type(_type, _compiler, **_kw):
	return "JSON"


DECISION = """FEDERAL COURT

REASONS

[1] First paragraph.

[2] The officer was required to address the medical evidence directly.

[3] The application is allowed.
"""


@pytest.fixture()
def env(monkeypatch):
	monkeypatch.setenv("ILIT_SHARED_LIBRARY", "1")
	engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
	Base.metadata.create_all(engine, tables=[t.__table__ for t in (Case, CaseOutcome, Citation, SharedLibraryItem, SharedLibraryNote)])
	Session = sessionmaker(bind=engine)
	with Session() as db:
		db.add(Case(id=7, title="Doe v. Canada", court="FC", date=date(2024, 1, 2), citation="2024 FC 1", full_text=DECISION))
		db.add(CaseOutcome(case_id=7, classifier_version="v1", government_outcome="lost"))
		db.commit()
	app = FastAPI()
	app.include_router(workbench.router)
	app.include_router(shared_library.router)

	def override():
		db = Session()
		try:
			yield db
		finally:
			db.close()

	app.dependency_overrides[get_db] = override
	return app, Session


def _client(app, name):
	client = TestClient(app)
	assert client.post("/workbench/api/signin", json={"name": name}).status_code == 200
	return client


def test_library_is_closed_until_switched_on(env, monkeypatch):
	app, _ = env
	monkeypatch.delenv("ILIT_SHARED_LIBRARY")
	client = _client(app, "Sam")
	assert client.get("/workbench/api/shared/me").json() == {"open": False}
	assert client.get("/workbench/api/shared/items").status_code == 403
	assert client.post("/workbench/api/shared/items", json={"case_id": 7}).status_code == 403
	assert client.get("/workbench/api/shared/state", params={"case_id": 7}).json() == {"open": False}


def test_sign_in_is_needed_even_when_open(env):
	app, _ = env
	anon = TestClient(app)
	assert anon.get("/workbench/api/shared/me").json() == {"open": True, "signed_in": False}
	assert anon.get("/workbench/api/shared/items").status_code == 401
	assert anon.get("/workbench/api/shared/state", params={"case_id": 7}).json() == {"open": True, "signed_in": False, "saved": False}


def test_everyone_sees_one_library_with_who_saved_it(env):
	app, _ = env
	sam, priya = _client(app, "Sam"), _client(app, "Priya")
	assert sam.post("/workbench/api/shared/items", json={"case_id": 999}).status_code == 404
	saved = sam.post("/workbench/api/shared/items", json={"case_id": 7, "why": "  Best case on officer reasons.  ", "folder": "Reasonableness"})
	assert saved.status_code == 201 and saved.json()["created"] and saved.json()["why_by"] == "Sam"
	again = priya.post("/workbench/api/shared/items", json={"case_id": 7})
	assert again.status_code == 200 and not again.json()["created"] and again.json()["id"] == saved.json()["id"]
	listed = priya.get("/workbench/api/shared/items").json()["items"]
	assert len(listed) == 1
	row = listed[0]
	assert (row["added_by"], row["mine"], row["why"], row["outcome"], row["folder"]) == ("Sam", False, "Best case on officer reasons.", "Individual won", "Reasonableness")
	assert sam.get("/workbench/api/shared/items").json()["items"][0]["mine"] is True
	assert priya.get("/workbench/api/shared/state", params={"case_id": 7}).json()["saved"] is True


def test_notes_show_who_wrote_them_and_only_the_author_changes_them(env):
	app, _ = env
	sam, priya = _client(app, "Sam"), _client(app, "Priya")
	item = sam.post("/workbench/api/shared/items", json={"case_id": 7}).json()
	url = f"/workbench/api/shared/items/{item['id']}"
	detail = priya.post(f"{url}/notes", json={"body": "Same point in 2026 FC 112."}).json()
	assert [(n["author"], n["body"], n["mine"]) for n in detail["note_list"]] == [("Priya", "Same point in 2026 FC 112.", True)]
	seen = sam.get(url).json()
	assert [(n["author"], n["mine"]) for n in seen["note_list"]] == [("Priya", False)]
	note_id = detail["note_list"][0]["id"]
	assert sam.patch(f"/workbench/api/shared/notes/{note_id}", json={"body": "hijacked"}).status_code == 403
	assert sam.delete(f"/workbench/api/shared/notes/{note_id}").status_code == 403
	edited = priya.patch(f"/workbench/api/shared/notes/{note_id}", json={"body": "Changed."}).json()
	assert edited["note_list"][0]["body"] == "Changed." and edited["note_list"][0]["edited"] is True
	assert priya.get("/workbench/api/shared/items").json()["items"][0]["notes"] == 1


def test_paragraph_notes_carry_the_paragraph_text_and_sort_by_paragraph(env):
	app, _ = env
	sam = _client(app, "Sam")
	item = sam.post("/workbench/api/shared/items", json={"case_id": 7}).json()
	url = f"/workbench/api/shared/items/{item['id']}/notes"
	sam.post(url, json={"body": "On the application.", "paragraph": 3})
	detail = sam.post(url, json={"body": "Officer ignored the letter.", "paragraph": 2}).json()
	assert [n["paragraph"] for n in detail["paragraph_note_list"]] == [2, 3]
	assert detail["paragraph_note_list"][0]["quote"].startswith("The officer was required to address the medical evidence directly.")
	assert detail["note_list"] == [] and detail["paragraph_notes"] == 2
	assert sam.post(url, json={"body": "x", "paragraph": 0}).status_code == 422
	assert sam.post(url, json={"body": ""}).status_code == 422


def test_the_reason_belongs_to_its_writer_and_removal_waits_for_other_peoples_notes(env):
	app, _ = env
	sam, priya = _client(app, "Sam"), _client(app, "Priya")
	item = sam.post("/workbench/api/shared/items", json={"case_id": 7}).json()
	url = f"/workbench/api/shared/items/{item['id']}"
	given = priya.patch(url, json={"why": "Use for s. 44(2)."}).json()  # nobody had given a reason yet
	assert (given["why"], given["why_by"]) == ("Use for s. 44(2).", "Priya")
	assert _client(app, "Jordan").patch(url, json={"why": "Mine now"}).status_code == 403
	assert sam.patch(url, json={"why": "Saver may change it"}).json()["why_by"] == "Sam"
	assert priya.delete(url).status_code == 403  # only who saved it
	note = priya.post(f"{url}/notes", json={"body": "A note."}).json()["note_list"][0]
	assert sam.delete(url).status_code == 409  # Priya's note keeps it in the library
	priya.delete(f"/workbench/api/shared/notes/{note['id']}")
	assert sam.delete(url).status_code == 200
	assert sam.get("/workbench/api/shared/items").json()["items"] == []


def test_page_names_the_shared_library_and_keeps_to_the_simple_layout(env):
	app, _ = env
	html = TestClient(app).get("/workbench/library").text
	assert "JRU case library" in html and "Why it is here" in html and "Not open yet" in html
	assert "Export" not in html and "Copy citation" not in html
