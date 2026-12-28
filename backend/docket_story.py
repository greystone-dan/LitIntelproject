"""Join the docket entries of one Federal Court file into its story.

Pure functions on top of ``backend/docket_reader.py``: the steps in order, how the file ended and what the file says about
why, every request with the other side's position and the Court's answer, the dates the Court set and whether the paper
arrived by then, and what is expected next. Every statement carries the ``entry`` it was read from.

What cannot be read is left out or marked ``not_seen``: a paper that is not on the docket was not necessarily missed.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from typing import Any

from backend.docket_reader import read_entry

STORY_VERSION = "docket_story_1.0.0"

_FINAL = {"granted", "granted_in_part", "dismissed", "withdrawn", "moot"}
_LEAVE = {"leave", "extension_and_leave"}
_DECISIONS = {"order", "judgment", "reasons"}
# Which subjects can answer each other when an order does not name the document it rules on.
_SAME_SUBJECT = {
    "stay_of_removal": {"stay_of_removal", "stay_of_release"},
    "stay_of_release": {"stay_of_removal", "stay_of_release"},
    "abeyance": {"abeyance", "adjournment"},
    "adjournment": {"adjournment", "abeyance"},
    "judicial_review": {"judicial_review", "consent_judgment"},
}
_ANSWERS = {
    "tribunal_record": {"tribunal_record"},
    "further_affidavits": {"affidavit"},
    "further_memorandum": {"further_memorandum", "memorandum", "written_representations"},
    "application_record": {"application_record", "respondent_record"},
    "motion_record": {"motion_record", "motion_record_response", "written_representations"},
    "reply": {"reply", "written_representations"},
}
_MOVES_DATES = {"extension_of_time", "adjournment", "abeyance", "reconsideration"}
# The step each kind of entry stands for, when it is the first of its kind.
_STEPS = {
    ("application", None): "application_filed",
    ("appearance", None): "respondent_appeared",
    ("reasons_request", None): "reasons_requested",
    ("reasons_sent", None): "reasons_received",
    ("no_reasons", None): "no_reasons",
    ("application_record", "applicant"): "applicant_record_filed",
    ("memorandum", "respondent"): "respondent_memorandum_filed",
    ("respondent_record", "respondent"): "respondent_memorandum_filed",
    ("reply", "applicant"): "reply_filed",
    ("tribunal_record", None): "tribunal_record_received",
    ("no_settlement", None): "settlement_talks_failed",
}
_WHY_CODES = ("settled", "settlement", "decision_made", "removal_cancelled", "removed_from_canada", "moot", "redetermination", "will_discontinue")


def _days(start: str | None, end: str | None) -> int | None:
    if not start or not end:
        return None
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _plus(day: str | None, days: int) -> str | None:
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat() if day else None


def _number(value: Any) -> int | None:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return None


def read_file(entries: Iterable[Mapping[str, Any]], today: date | None = None) -> dict[str, Any]:
    """The story of one file. Each entry is ``{"entry": number, "doc": number or None, "date": day, "text": words}``."""
    read: list[dict[str, Any]] = []
    for position, item in enumerate(entries, start=1):
        reading = read_entry(str(item.get("text") or ""), item.get("date"))
        reading["entry"] = _number(item.get("entry")) or position
        doc = _number(item.get("doc"))
        if doc:
            reading["doc"] = doc
        if reading["kind"] != "cancelled":
            read.append(reading)
    # Between entries of one day a decision comes after what it decides; then the Registry's own order.
    read.sort(key=lambda reading: (reading.get("date") or "9999", reading["kind"] in _DECISIONS, reading["entry"]))
    own = [reading for reading in read if reading.get("copy") != "related_file"]
    copies = [reading for reading in read if reading.get("copy") == "related_file"]

    requests = _requests(own)
    # A group's hold is ordered in the lead file; only a copy of that order is placed here.
    holds = [{**{key: value for key, value in reading.items() if key != "rulings"}, "copy": None} for reading in copies if reading["kind"] in {"order", "directions"} and {"held_in_abeyance", "abeyance_ended"} & set(reading.get("says", []))]
    steps = _steps(sorted(own + holds, key=lambda reading: (reading.get("date") or "9999", reading["kind"] in _DECISIONS, reading["entry"])), requests)
    ending = _ending(own, steps, requests) or (None if any(step["step"] in _ENDINGS for step in steps) else _lead_ending(copies, steps))
    if ending:
        if any(reading["kind"] == "application_record" for reading in copies) and any(item.get("source") == "none on the docket" for item in ending.get("why", [])):
            del ending["why"]  # the record sits in the lead file
        for request in requests:
            if "result" not in request and (request.get("filed") or "") <= ending["date"]:
                request["left_unanswered"] = "removal_cancelled" if request.get("removal_cancelled") else "file_ended_first"
    story: dict[str, Any] = {
        "version": STORY_VERSION,
        "entries_read": len(read),
        "entries_unread": sum(1 for reading in read if reading["kind"] == "unread"),
        "track": _track(own),
        "stage": _stage(steps, ending),
        "steps": steps,
        "requests": requests,
        "court_dates": _court_dates(read, steps, ending, today or date.today()),
    }
    if ending:
        story["ending"] = ending
    else:
        story["next"] = _next(own, steps, requests, story["court_dates"])
    removal = [reading for reading in own if reading.get("removal", {}).get("date") or reading.get("removal", {}).get("to")]
    if removal:
        dates = [reading["removal"]["date"] for reading in removal if reading["removal"].get("date")]
        places = [reading["removal"]["to"] for reading in removal if reading["removal"].get("to")]
        story["removal"] = {key: value for key, value in (("dates", sorted(set(dates))), ("to", max(set(places), key=places.count) if places else None)) if value}
    said = _said(own)
    if said:
        story["said"] = said
    related = sorted({name for reading in read if reading["kind"] in {"order", "directions", "judgment", "hearing"} for name in reading.get("files", [])})
    if related:
        story["other_files"] = related
    return story


# ---------------------------------------------------------------------------
# Requests: motions and informal requests, and what became of them
# ---------------------------------------------------------------------------


def _requests(read: list[dict[str, Any]]) -> list[dict[str, Any]]:
    requests: list[dict[str, Any]] = []
    asked_by_letter = {"asks_extension": "extension_of_time", "asks_adjournment": "adjournment", "asks_abeyance": "abeyance"}
    for reading in read:
        if reading["kind"] == "motion" and not reading.get("copy"):
            if reading.get("doc") and any(item.get("doc") == reading["doc"] for item in requests):
                continue
            item = {"asks": reading["asks"], "filed": reading["date"], "entry": reading["entry"], "how": "motion"}
        elif reading["kind"] == "letter" and reading.get("by") in {"applicant", "respondent"}:
            code = next((code for code in asked_by_letter if code in reading.get("says", [])), None)
            if not code or any(position["position"] != "consents" or position["who"] == reading["by"] for position in reading.get("positions", [])):
                _answer(requests, reading)  # "The Respondent consents to the motion requesting an adjournment" answers a request
                continue
            item = {"asks": asked_by_letter[code], "filed": reading["date"], "entry": reading["entry"], "how": "letter"}
        else:
            _answer(requests, reading)
            continue
        for key in ("doc", "by", "removal"):
            if reading.get(key):
                item[key] = reading[key]
        for position in reading.get("positions", []):
            if position["who"] != reading.get("by"):
                item["other_side"] = position["position"]
        requests.append(item)
    # A letter that nothing answers is correspondence; only motions stay in the list without a result.
    return [item for item in requests if item["how"] == "motion" or "result" in item]


def _pointed_to(requests: list[dict[str, Any]], docs: list[int], entries: list[int]) -> list[dict[str, Any]]:
    return [item for item in requests if (item.get("doc") and item["doc"] in docs) or (item["entry"] in entries)]


def _answer(requests: list[dict[str, Any]], reading: dict[str, Any]) -> None:
    """Attach one later entry to the request it answers: a position of the other side, or a ruling."""
    waiting = [item for item in requests if item.get("result") in {None, "reserved", "adjourned"}]
    named = _pointed_to(requests, reading.get("docs", []), reading.get("cites_entries", []))
    for position in reading.get("positions", []):
        targets = named or (waiting if len(waiting) == 1 else [])
        for item in targets:
            if item.get("by") and position["who"] not in {item["by"]}:
                item["other_side"] = position["position"]
    if reading["kind"] in {"motion_record_response"} and len(waiting) == 1 and "other_side" not in waiting[0]:
        waiting[0]["other_side"] = "opposes"
    says = reading.get("says", [])
    one = [item for item in waiting if item["how"] == "motion"]
    about = [item for item in named if item in waiting] or (one if len(one) == 1 else [])
    if "motion_withdrawn" in says or "premature" in says and reading["kind"] == "directions":
        for item in about:
            item.update(result="withdrawn" if "motion_withdrawn" in says else "premature", decided=reading["date"], decided_by_entry=reading["entry"], linked_by="names_the_request" if named else "only_open_request")
        return
    if "removal_cancelled" in says and reading["kind"] not in _DECISIONS:
        for item in waiting:
            if item["asks"] == "stay_of_removal":
                item["removal_cancelled"] = reading["date"]
    if reading["kind"] not in _DECISIONS | {"hearing", "directions", "order_time_place"}:
        return
    if reading["kind"] == "directions" and reading.get("sets_hearing"):
        for item in about:
            item["hearing"] = reading["sets_hearing"]["date"]
    for ruling in reading.get("rulings", []):
        if ruling["result"] == "terms_given" and not ruling.get("docs"):
            continue
        targets = _pointed_to(requests, ruling.get("docs", []), ruling.get("entries", []))
        how = "names_the_request"
        if not targets and ruling["on"] == "not_heard":
            targets, how = about, "only_open_request"
        if not targets:
            subjects = _SAME_SUBJECT.get(ruling["on"], {ruling["on"]})
            if ruling["on"] == "judicial_review" and ruling["result"] not in {"granted", "granted_in_part"}:
                subjects = {"judicial_review"}  # losing at the hearing is no answer to an earlier request for a consent judgment
            same = [item for item in waiting if item["asks"] in subjects]
            same = [item for item in same if item["how"] == "motion"] or same
            how = "same_subject"
            if not same and ruling["on"] == "motion" and not ruling.get("docs"):
                same, how = [item for item in waiting if item["how"] == "motion"], "only_open_request"
                if len(same) > 1:
                    same = []
            if not same and (ruling["on"] not in _LEAVE | {"judicial_review", "unnamed"} or ruling["on"] == "judicial_review" and ruling["result"] == "granted"):
                # A motion whose words do not say what it asks for: the only open one is the one answered.
                same = [item for item in waiting if item["how"] == "motion" and item["asks"] in {"unnamed", "motion"}]
                if ruling["on"] == "judicial_review":
                    same = [item for item in same if item.get("other_side") == "consents"]
                same, how = (same if len(same) == 1 else []), "only_open_request"
            if reading["kind"] in _DECISIONS and not [item for item in same if item["how"] == "motion"]:
                # The order that follows an interim ruling given at the hearing.
                same = [item for item in requests if item["asks"] in subjects and item.get("at_hearing") and _days(item["decided"], reading["date"]) in range(0, 31)]
            targets = same[-1:]
        for item in targets:
            if item["how"] == "letter" and how == "only_open_request":
                continue
            previous = item.get("result")
            if previous in _FINAL and item.get("decided_by_entry") == reading["entry"]:
                continue  # "Result: granted. The application is dismissed": the first ruling answers the request
            if previous in _FINAL and (reading["kind"] == "hearing" or previous == ruling["result"]):
                continue
            if previous in _FINAL and _days(item.get("decided"), reading["date"]) not in range(0, 31):
                continue
            item.update(result=ruling["result"], decided=reading["date"], decided_by_entry=reading["entry"], linked_by=how)
            item.pop("at_hearing", None)
            if reading["kind"] == "hearing" or ruling.get("interim"):
                item["at_hearing"] = True
            if item["asks"] in {"unnamed", "motion"} and ruling["on"] not in {"unnamed", "motion"}:
                item["asks"] = ruling["on"]


# ---------------------------------------------------------------------------
# Steps and ending
# ---------------------------------------------------------------------------


def _main_ruling(reading: dict[str, Any], requests: list[dict[str, Any]], read: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The ruling on the application itself in a decision entry (leave or judicial review), not on a motion."""
    if reading["kind"] not in _DECISIONS:
        return None
    rulings = reading.get("rulings", [])
    for ruling in rulings:
        if ruling["result"] not in _FINAL:
            continue
        asked = {item["asks"] for item in requests if item["how"] == "motion" and (item in _pointed_to(requests, ruling.get("docs", []), ruling.get("entries", [])) or item.get("decided_by_entry") == reading["entry"])}
        if ruling["result"] == "granted" and (ruling["on"] == "consent_judgment" or "consent_judgment" in asked):
            return {**ruling, "on": "judicial_review", "on_consent": True}
        if ruling["on"] in _LEAVE and ruling["result"] == "granted" and any(other["on"] == "judicial_review" and other["result"] in _FINAL for other in rulings):
            continue  # leave and the review itself decided in one order
        if ruling["result"] == "granted" and not reading.get("copy") and not reading.get("sets_hearing") and not reading.get("orders_record"):
            if ruling["on"] in _LEAVE and reading.get("final"):
                # Marked as the final decision: leave and the review granted together, or a slip of the pen.
                return {**ruling, "on": "judicial_review"} if ruling.get("with_review") else {**ruling, "on": "unclear"}
            if reading["kind"] == "judgment" and ruling["on"] not in _LEAVE | {"judicial_review", "costs", "extension_of_time"}:
                # A judgment on a letter or a motion: the review was granted, if the parties agreed to it.
                agreed = _on_consent(reading, read) or any(item.get("other_side") == "consents" for item in requests if item.get("decided_by_entry") == reading["entry"]) or any(other["kind"] in {"settlement", "letter"} and set(other.get("says", [])) & {"settlement", "settled"} for other in read)
                return {**ruling, "on": "judicial_review", "on_consent": True} if agreed or not asked & {"motion", "unnamed"} else {**ruling, "on": "unclear"}
        if ruling["on"] in _LEAVE | {"judicial_review"} and not asked - {"consent_judgment", "judicial_review", "leave", "strike_or_dismiss"} - ({"motion", "unnamed"} if reading.get("final") else set()):
            return ruling
        if ruling["result"] == "granted" and ruling["on"] == "motion" and reading.get("final") and reading.get("on_consent") and asked <= {"unnamed", "motion"}:
            return {**ruling, "on": "judicial_review", "on_consent": True}
    if reading.get("final") and rulings and rulings[0]["result"] in _FINAL:
        if rulings[0]["on"] == "unnamed":
            return {**rulings[0], "on": "judicial_review"}
        if rulings[0]["on"] == "extension_of_time" and rulings[0]["result"] == "dismissed":
            return {**rulings[0], "on": "leave", "why": "extension_refused"}
        first = rulings[0]
        asked = {first["on"]} | {item["asks"] for item in requests if item["how"] == "motion" and item.get("decided_by_entry") == reading["entry"]}
        if first["result"] == "granted" and not reading.get("copy"):
            if "strike_or_dismiss" in asked:  # a motion to end the application, granted
                return {**first, "on": "judicial_review", "result": "dismissed"}
            if "judicial_review" in asked:
                return {**first, "on": "judicial_review"}
            if "discontinuance" in asked:
                return {**first, "on": "discontinuance"}
        if first["on"] == "motion" and first["result"] == "granted" and not reading.get("copy"):
            return {**rulings[0], "on": "unclear"}
    return None


def _track(read: list[dict[str, Any]]) -> str:
    """How the file reached the Court: with leave (nearly all), without it (visa offices before June 2002), or an action."""
    return next((reading["track"] for reading in read if reading["kind"] == "application" and reading.get("track")), "leave")


def _steps(read: list[dict[str, Any]], requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(step: str, reading: dict[str, Any], *, once: bool = True, **more: Any) -> None:
        if once and step in seen:
            return
        seen.add(step)
        steps.append({"date": reading["date"], "step": step, "entry": reading["entry"], **{key: value for key, value in more.items() if value is not None}})

    leave_granted = False
    no_leave_needed = _track(read) != "leave"
    for reading in read:
        kind = reading["kind"]
        if reading.get("copy") and kind not in _DECISIONS:
            continue
        name = _STEPS.get((kind, reading.get("by"))) or _STEPS.get((kind, None))
        if name and not reading.get("in_motion"):
            add(name, reading)
        if kind == "further_memorandum" and leave_granted:
            add("further_memorandum_filed", reading, once=False, who=reading.get("by"))
        if kind == "to_judge" and reading.get("sent_for") in {"leave", "disposition"}:
            add("sent_for_leave_decision", reading, once=False, no_applicant_record=True if "no_applicant_record" in reading.get("says", []) else None)
        if reading.get("orders_record") and not leave_granted and not reading.get("sets_hearing"):
            add("record_ordered_before_leave", reading)
        ruling = _main_ruling(reading, requests, read)
        if ruling is None and reading.get("orders_record") and reading.get("sets_hearing") and not leave_granted:
            ruling = {"on": "leave", "result": "granted", "implied": True}
        if ruling:
            if ruling["on"] in _LEAVE and leave_granted and "heard" in seen:
                ruling = {**ruling, "on": "judicial_review"}  # after the hearing the Registry often still writes "application for leave"
            if ruling["on"] == "discontinuance":
                add("discontinued", reading)
                continue
            if ruling["on"] == "unclear":
                add("final_order_unclear", reading, once=False)
                continue
            on_leave = ruling["on"] in _LEAVE or (not leave_granted and not no_leave_needed and ruling["result"] == "dismissed" and reading.get("on_paper") is True and "heard" not in seen)
            if on_leave and ruling["result"] in {"granted", "granted_in_part"}:
                if not leave_granted:
                    add("leave_granted", reading, once=False, implied=ruling.get("implied"))
                leave_granted = True
            elif ruling["result"] == "dismissed" and ruling["on"] not in _LEAVE and "status_review" in seen and "heard" not in seen and reading.get("on_paper") is True:
                add("dismissed_for_delay", reading)
            elif on_leave:
                add("leave_refused" if ruling["result"] == "dismissed" else f"leave_{ruling['result']}", reading, once=False, why=ruling.get("why"))
            else:
                step = f"judicial_review_{ruling['result']}"
                if reading.get("amended") and step in seen:
                    pass
                elif steps and steps[-1]["step"] == step or step in seen and any(item["step"] == step and (_days(item["date"], reading["date"]) or 0) <= 60 for item in steps):
                    pass  # the reasons and the judgment, or the endorsed and the typed order
                else:
                    add(step, reading, once=False, on_consent=True if ruling.get("on_consent") or _on_consent(reading, read) else None)
        moved = [item for item in reading.get("rulings", []) if item["on"] == "adjournment" and item["result"] == "granted"]
        if kind in {"order", "directions", "order_time_place"} and moved:
            add("hearing_adjourned", reading, once=False)
        if reading.get("sets_hearing", {}).get("date") and kind != "hearing" and (leave_granted or kind == "order_time_place"):
            add("hearing_set", reading, once=False, **{"for": reading["sets_hearing"]["date"], "place": reading["sets_hearing"].get("place")})
        if kind == "hearing":
            on = next((item for item in reading.get("rulings", []) if item["on"] in _LEAVE | {"judicial_review"}), None)
            if on:
                add("heard" if on["result"] != "adjourned" else "hearing_adjourned", reading, once=False, result=on["result"], place=reading.get("hearing", {}).get("place"), minutes=reading.get("hearing", {}).get("minutes"))
            elif reading.get("rulings"):
                add("motion_heard", reading, once=False, on=reading["rulings"][0]["on"], result=reading["rulings"][0]["result"])
        if kind in {"order", "directions"}:
            says = reading.get("says", [])
            if "abeyance_ended" in says:
                add("abeyance_ended", reading, once=False)
            elif "held_in_abeyance" in says:
                add("held_in_abeyance", reading, once=False)
            if "certified_question" in says and kind == "order":
                add("question_certified", reading)
        if kind in {"judgment", "reasons"} and "certified_question" in reading.get("says", []):
            add("question_certified", reading)
        if kind == "discontinuance" and not reading.get("partial"):
            add("discontinued", reading)
        if kind == "withdrawal" and not reading.get("docs"):
            add("withdrawn", reading)
        if kind == "notice_status" and "status_review" not in seen:
            add("status_review", reading)
        if kind == "notice_of_appeal":
            add("appealed", reading)
        if kind == "settlement":
            add("settlement_notice", reading)
    return steps


def _on_consent(reading: dict[str, Any], read: list[dict[str, Any]]) -> bool:
    """Whether the ruling was on consent: said in the entry, or a consent of both sides filed in the month before."""
    if reading.get("on_consent"):
        return True
    for other in read:
        gap = _days(other.get("date"), reading.get("date"))
        if other["kind"] == "consent" and gap is not None and 0 <= gap <= 45 and other.get("consent_to") == "judgment":
            return True
    return False


_ENDINGS = {
    "leave_refused": "leave_refused",
    "leave_withdrawn": "withdrawn",
    "dismissed_for_delay": "dismissed_for_delay",
    "leave_moot": "moot",
    "judicial_review_dismissed": "dismissed",
    "judicial_review_granted": "granted",
    "judicial_review_granted_in_part": "granted_in_part",
    "judicial_review_moot": "moot",
    "judicial_review_withdrawn": "withdrawn",
    "final_order_unclear": "unclear",
    "discontinued": "discontinued",
    "withdrawn": "withdrawn",
}


def _ending(read: list[dict[str, Any]], steps: list[dict[str, Any]], requests: list[dict[str, Any]]) -> dict[str, Any] | None:
    """How the file ended: the last final step that no granted reconsideration has undone."""
    reopened = [item["decided"] for item in requests if item["asks"] == "reconsideration" and item.get("result") == "granted"]
    set_aside = [reading["date"] for reading in read if ("reopened" in reading.get("says", []) or any(ruling["on"] == "earlier_order" for ruling in reading.get("rulings", []))) and not reading.get("final")]
    last = None
    for step in steps:
        name = _ENDINGS.get(step["step"])
        if not name:
            continue
        if last and name in {"discontinued", "withdrawn"}:
            continue  # a paper filed after the decision does not change the result
        if last and name == "unclear":
            continue
        last = {"how": name, "date": step["date"], "entry": step["entry"]}
        if step.get("on_consent"):
            last["on_consent"] = True
        if step.get("why"):
            last["why"] = [{"code": step["why"], "source": "the order"}]
    if not last:
        return None
    if any(day and day > last["date"] for day in set_aside):
        return None
    after = [day for day in reopened if day and day > last["date"]]
    if after:
        if any(step["date"] > min(after) for step in steps):
            return None  # the file went on after the Court changed its order
        last["changed_on"] = min(after)
    if last["how"] == "leave_refused" and "why" not in last:
        if any(step.get("no_applicant_record") for step in steps):
            last["why"] = [{"code": "no_applicant_record", "source": "the Registry says so"}]
        elif not any(reading["kind"] == "application_record" for reading in read):
            last["why"] = [{"code": "no_applicant_record", "source": "none on the docket"}]
    if last["how"] in {"discontinued", "withdrawn", "moot"}:
        why = []
        for reading in read:
            gap = _days(reading.get("date"), last["date"])
            if gap is None or not -30 <= gap <= 180:
                continue
            why += [{"code": code, "entry": reading["entry"], "said_by": reading.get("by")} for code in _WHY_CODES if code in reading.get("says", [])]
        said = {}
        for item in why:
            said.setdefault(item["code"], {key: value for key, value in item.items() if value})
        said.pop("will_discontinue", None)
        if said:
            last["why"] = list(said.values())
    return last


def _lead_ending(read: list[dict[str, Any]], steps: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Files that travel in a group: the decision sits in the lead file and only a copy of it is placed here."""
    unnamed = None
    for reading in reversed(read):
        if reading["kind"] == "discontinuance" and not reading.get("partial"):
            return {"how": "discontinued", "date": reading["date"], "entry": reading["entry"], "decided_in": reading.get("files", [])}
        if reading["kind"] not in _DECISIONS:
            continue
        if reading["kind"] == "judgment" and any(str(number).startswith("IMM-") for number in reading.get("files", [])):
            unnamed = {"how": "decided_in_lead_file", "date": reading["date"], "entry": reading["entry"], "decided_in": reading["files"]}
        for ruling in reading.get("rulings", []):
            if ruling.get("mixed"):
                return {"how": "decided_in_lead_file", "date": reading["date"], "entry": reading["entry"], "decided_in": reading.get("files", [])}
            if ruling["on"] in _LEAVE | {"judicial_review"} and ruling["result"] in {"dismissed", "granted_in_part", "granted"} and not (ruling["on"] in _LEAVE and ruling["result"] != "dismissed"):
                how = "leave_refused" if ruling["on"] in _LEAVE else ruling["result"]
                return {"how": how, "date": reading["date"], "entry": reading["entry"], "decided_in": reading.get("files", [])}
    heard = next((step for step in reversed(steps) if step["step"] == "heard" and step.get("result") in {"granted", "dismissed"}), None)
    if heard and any(reading["kind"] in _DECISIONS and (_days(heard["date"], reading["date"]) or 0) in range(0, 61) for reading in read):
        return {"how": heard["result"], "date": heard["date"], "entry": heard["entry"]}  # ruled on at the hearing; the order sits in the lead file
    return unnamed  # the copy names the lead file but not the result: look there


def _stage(steps: list[dict[str, Any]], ending: dict[str, Any] | None) -> str:
    names = [step["step"] for step in steps]
    if ending:
        return "ended"
    if "held_in_abeyance" in names and "abeyance_ended" not in names[names.index("held_in_abeyance"):]:
        later = names[len(names) - 1 - names[::-1].index("held_in_abeyance"):]
        if not {"leave_granted", "heard", "hearing_set"} & set(later):
            return "on_hold"
    if "heard" in names:
        return "waiting_for_judgment"
    if "leave_granted" in names:
        return "preparing_for_hearing"
    if "sent_for_leave_decision" in names or "record_ordered_before_leave" in names:
        return "waiting_for_leave_decision"
    if "applicant_record_filed" in names:
        return "leave_arguments"
    return "started"


# ---------------------------------------------------------------------------
# Dates the Court set
# ---------------------------------------------------------------------------


def _court_dates(read: list[dict[str, Any]], steps: list[dict[str, Any]], ending: dict[str, Any] | None, today: date) -> list[dict[str, Any]]:
    """Each date set by an order or direction, with the paper that answered it. A later date for the same step replaces it."""
    dates: list[dict[str, Any]] = []
    changed = [
        reading["date"] for reading in read
        if any(ruling["on"] in _MOVES_DATES and ruling["result"] in {"granted", "granted_in_part"} for ruling in reading.get("rulings", []))
        or ("schedule_changed" in reading.get("says", []) and not reading.get("orders_record"))
    ]
    heard = next((step["date"] for step in reversed(steps) if step["step"] == "heard"), None)
    motion_days = {reading["date"] for reading in read if reading["kind"] == "motion"}
    closed = min((day for day in (heard, ending["date"] if ending else None) if day), default=None)
    for reading in read:
        for deadline in reading.get("deadlines", []) if not reading.get("copy") else []:
            due = deadline.get("by") or _plus(reading["date"], deadline["within_days"])
            if not due or due < reading["date"] or (_days(reading["date"], due) or 0) > 730:
                continue  # a mistyped year, or a date that is part of the story and not a deadline
            item = {"what": deadline["what"], "due": due, "set": reading["date"], "entry": reading["entry"]}
            if deadline.get("who"):
                item["who"] = deadline["who"]
            for earlier in dates:
                if earlier["what"] == item["what"] and earlier.get("who") == item.get("who") and earlier["set"] < item["set"] and "done" not in earlier:
                    earlier["status"] = "replaced"
            dates.append(item)
    used: set[tuple[int, str]] = set()
    for item in dates:
        if item.get("status"):
            continue
        kinds = _ANSWERS.get(item["what"])
        if not kinds:
            item["status"] = "not_checked"  # cross-examinations and transcripts are rarely put on the docket
            continue
        for reading in read:
            if reading["kind"] not in kinds or reading.get("copy") == "copy" or (reading.get("in_motion") and item["what"] != "motion_record") or (reading["entry"], item["what"]) in used or (reading["date"] or "") < item["set"]:
                continue
            if item.get("who") in {"applicant", "respondent"} and reading.get("by") not in {item["who"], None}:
                continue
            if item["what"] == "further_affidavits" and (reading["date"] in motion_days or (_days(item["due"], reading["date"]) or 0) > 30):
                continue  # it supports a motion, or came long after: not the paper this date was for
            if closed and closed >= item["set"] and (reading["date"] or "") > closed:
                break  # filed after the hearing or the decision, so it answers something else
            item["done"], item["done_by_entry"] = reading["date"], reading["entry"]
            # The order says when the decision maker must send its record, so the day it was sent counts, not the day it arrived.
            sent = reading.get("dates", {}).get("sent")
            if item["what"] == "tribunal_record" and sent and item["set"] <= sent <= item["done"]:
                item["sent"] = sent
            used.add((reading["entry"], item["what"]))
            break
        if "done" in item:
            late = _days(item["due"], item.get("sent") or item["done"]) or 0
            if late <= 0:
                item["status"] = "on_time"
            elif any(item["set"] < day <= (_plus(item["done"], 60) or "") for day in changed):
                item["status"] = "dates_changed"  # more time was given, or the parties agreed on other dates: not after the date
            else:
                item["status"], item["days_after"] = "after_the_date", late  # a fact, not a fault: permission is not always written down
        elif ending and ending["date"] <= item["due"]:
            item["status"] = "file_ended_first"
        else:
            item["status"] = "ahead" if item["due"] >= today.isoformat() else "not_seen"
    return dates


# ---------------------------------------------------------------------------
# What is expected next, and what the letters say
# ---------------------------------------------------------------------------


def _next(read: list[dict[str, Any]], steps: list[dict[str, Any]], requests: list[dict[str, Any]], dates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the file waits for, from the steps seen so far. The docket may simply not have been refreshed since."""
    stage = _stage(steps, None)
    names = {step["step"] for step in steps}
    last = max((reading["date"] for reading in read if reading.get("date")), default=None)
    waits: list[dict[str, Any]] = [
        {"for": "ruling_on_request", "from": "court", "asks": item["asks"], "since": item["filed"], "entry": item["entry"]}
        for item in requests
        if item.get("result") in {None, "reserved"} and item["how"] == "motion"
    ]
    waits += [{"for": item["what"], "from": item.get("who"), "due": item["due"], "entry": item["entry"]} for item in dates if item["status"] == "ahead"]
    if stage == "on_hold":
        waits.append({"for": "end_of_hold", "from": "court"})
    elif stage == "waiting_for_judgment":
        waits.append({"for": "judgment", "from": "court", "since": max(step["date"] for step in steps if step["step"] == "heard")})
    elif stage == "preparing_for_hearing":
        hearing = [step for step in steps if step["step"] == "hearing_set"]
        waits.append({"for": "hearing", "from": "court", "on": hearing[-1]["for"]} if hearing else {"for": "hearing_date", "from": "court"})
    elif stage == "waiting_for_leave_decision":
        if "record_ordered_before_leave" in names and "tribunal_record_received" not in names:
            waits.append({"for": "tribunal_record", "from": "tribunal"})
        waits.append({"for": "leave_decision", "from": "court"})
    elif stage == "leave_arguments":
        waits.append({"for": "leave_decision", "from": "court"} if "respondent_memorandum_filed" in names else {"for": "respondent_memorandum", "from": "respondent"})
    else:
        waits.append({"for": "applicant_record", "from": "applicant"})
    return [{**{key: value for key, value in wait.items() if value is not None}, "last_entry": last} for wait in waits]


_WORTH_SAYING = {
    "settled", "settlement", "no_settlement", "decision_made", "moot", "removal_cancelled", "removed_from_canada", "no_show_for_removal", "detention",
    "self_represented", "counsel_not_acting", "cannot_reach", "late_or_defective", "refused_for_filing", "anonymity", "certified_question_proposed", "certified_question",
    "no_certified_question", "costs_ordered", "no_costs", "redetermination", "consolidated", "case_management", "no_decision_yet", "medical_reason",
}


def _said(read: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The facts that letters, notes and orders mention, once each, with who said it first and where."""
    found: dict[str, dict[str, Any]] = {}
    for reading in read:
        for code in reading.get("says", []):
            if code in _WORTH_SAYING and code not in found:
                found[code] = {key: value for key, value in (("code", code), ("said_by", reading.get("by")), ("date", reading.get("date")), ("entry", reading["entry"])) if value}
    return list(found.values())


# ---------------------------------------------------------------------------
# The story in plain words
# ---------------------------------------------------------------------------

_STEP_WORDS = {
    "application_filed": "The application for leave was filed.",
    "respondent_appeared": "The respondent filed a notice of appearance.",
    "reasons_requested": "The Registry asked the decision maker for its reasons.",
    "reasons_received": "The decision maker sent its decision and reasons.",
    "no_reasons": "The decision maker answered that there are no reasons to send.",
    "applicant_record_filed": "The applicant filed their record.",
    "respondent_memorandum_filed": "The respondent filed its argument.",
    "reply_filed": "The applicant filed a reply.",
    "sent_for_leave_decision": "The Registry sent the file to a judge.",
    "record_ordered_before_leave": "The Court ordered the decision maker's full record before deciding on leave.",
    "leave_granted": "Leave was granted.",
    "leave_refused": "Leave was refused.",
    "leave_withdrawn": "The application for leave was withdrawn.",
    "leave_moot": "The application for leave was found moot.",
    "final_order_unclear": "A final order closed the file, but the docket does not say plainly who won.",
    "tribunal_record_received": "The decision maker's full record arrived.",
    "hearing_adjourned": "The hearing was adjourned.",
    "held_in_abeyance": "The file was put on hold.",
    "abeyance_ended": "The hold was lifted.",
    "status_review": "The Court asked why the file should not be dismissed for delay.",
    "dismissed_for_delay": "The application was dismissed after a status review.",
    "judicial_review_granted": "The judicial review was granted.",
    "judicial_review_granted_in_part": "The judicial review was granted in part.",
    "judicial_review_dismissed": "The judicial review was dismissed.",
    "judicial_review_moot": "The judicial review was found moot.",
    "judicial_review_withdrawn": "The judicial review was withdrawn.",
    "question_certified": "The Court certified a question for appeal.",
    "discontinued": "The applicant discontinued the file.",
    "withdrawn": "The applicant withdrew the application.",
    "appealed": "A notice of appeal was filed.",
    "settlement_notice": "A notice of settlement was filed.",
    "settlement_talks_failed": "The parties told the Court that they had not settled.",
}
_ASKS_WORDS = {
    "stay_of_removal": "a stay of removal", "stay_of_release": "a stay of release from detention", "extension_of_time": "more time", "adjournment": "a new hearing date",
    "consent_judgment": "judgment on consent", "reconsideration": "reconsideration of an order", "confidentiality": "confidentiality or anonymity", "amendment": "an amendment",
    "strike_or_dismiss": "dismissal of the application", "discontinuance": "leave to discontinue the file", "abeyance": "a hold on the file", "consolidation": "files to be joined", "counsel": "a change of counsel of record",
    "further_evidence": "permission to file more evidence", "record": "an order about the record", "intervention": "permission to intervene", "costs": "costs",
}
_RESULT_WORDS = {
    "granted": "granted", "granted_in_part": "granted in part", "dismissed": "refused", "withdrawn": "withdrawn", "moot": "found moot", "not_heard": "not heard: the Court declined to hear it",
    "premature": "found premature", "removed_from_list": "taken off the list", "reserved": "heard, and no ruling is on the docket", "adjourned": "adjourned, and no ruling is on the docket",
    "terms_given": "answered by an order with its own terms",
}
_SIDE_WORDS = {
    "does_not_oppose": "did not oppose it", "consents": "consented", "opposes": "opposed it", "takes_no_position": "took no position",
}


def in_words(story: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The story as dated plain sentences, each with the docket entry it rests on."""
    lines: list[dict[str, Any]] = []
    for step in story["steps"]:
        name = step["step"]
        text = _STEP_WORDS.get(name)
        if name == "sent_for_leave_decision" and step.get("no_applicant_record"):
            text = "The Registry sent the file to a judge and noted that the applicant's record was never filed."
        elif name == "hearing_set":
            text = f"The hearing was set for {step['for']}" + (f" in {step['place']}." if step.get("place") else ".")
        elif name == "heard":
            text = "The judicial review was heard" + (f" in {step['place']}" if step.get("place") else "") + (f" ({step['minutes']} minutes)" if step.get("minutes") else "") + "."
        elif name == "further_memorandum_filed":
            text = f"The {step.get('who') or 'party'} filed a further argument."
        elif name == "judicial_review_granted" and step.get("on_consent"):
            text = "The judicial review was granted on consent."
        elif name == "leave_refused" and step.get("why") == "extension_refused":
            text = "The Court refused more time to start the application, which ended the file."
        if text:
            lines.append({"date": step["date"], "text": text, "entry": step["entry"]})
    for request in story["requests"]:
        who = {"applicant": "The applicant", "respondent": "The respondent"}.get(request.get("by"), "A party")
        text = f"{who} asked for {_ASKS_WORDS.get(request['asks'], 'an order')}."
        if request.get("other_side"):
            other = {"applicant": "The respondent", "respondent": "The applicant"}.get(request.get("by"), "The other side")
            text += f" {other} {_SIDE_WORDS[request['other_side']]}."
        if request.get("result") in _RESULT_WORDS:
            text += f" It was {_RESULT_WORDS[request['result']]}" + (f" on {request['decided']}." if request["result"] not in {"reserved", "adjourned"} else ".")
        elif request.get("left_unanswered") == "removal_cancelled":
            text += " The removal was cancelled and the docket shows no ruling."
        elif request.get("left_unanswered"):
            text += " The file ended before the docket shows a ruling."
        lines.append({"date": request["filed"], "text": text, "entry": request["entry"]})
    ending = story.get("ending") or {}
    if ending.get("decided_in"):
        how = {"granted": "was granted", "granted_in_part": "was granted in part", "dismissed": "was dismissed", "leave_refused": "was refused leave", "discontinued": "was discontinued"}.get(ending["how"], "was decided")
        lines.append({"date": ending["date"], "text": f"The application {how} with the lead file, {' and '.join(ending['decided_in'])}.", "entry": ending["entry"]})
    # On one day the hearing comes before the ruling, whatever the order of the entries.
    return sorted(lines, key=lambda line: (line["date"] or "", 0 if " was heard" in line["text"] else 1, line["entry"]))
