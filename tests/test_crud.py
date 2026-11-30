"""Deleting and restoring: cases, evidence, follow-ups, trademark comparisons, notifications and user accounts.

A deletion hides the record everywhere (lists, figures, reminders, the assistant's data and document search) and is
recorded with its reason; nothing is erased, and the administrator can restore it.
"""
import dataclasses
from datetime import date

import pytest
from fastapi.testclient import TestClient

from ferrero.assistant.agent import Assistant
from ferrero.casemodel import CaseModel
from ferrero.records import CaseRecords, RecordError
from ferrero.security import Principal, role_for_group
from ferrero.web import views
from ferrero.web.app import create_app

from conftest import DEMO_TODAY, PACK, TEST_PASSWORD

JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF" + bytes(range(256)) * 8
JPEG2 = b"\xff\xd8\xff\xe0\x00\x10JFIF" + bytes(reversed(range(256))) * 8
ADMIN = Principal("U-00", "Platform Administrator", "Platform administrator", "Platform-Admin",
                  role_for_group("Platform-Admin"))
ADMIN_PASSWORD = "Admin-pass-2026-x"


@pytest.fixture
def case_model():  # fresh per test: the records lay their changes over it
    return CaseModel(PACK / "csv", DEMO_TODAY)


@pytest.fixture
def records(settings, case_model):
    return CaseRecords(settings, case_model)


@pytest.fixture
def people(case_model):
    return {name: case_model.principal(uid) for name, uid in
            {"ops": "U-08", "sara": "U-04", "youssef": "U-07", "omar": "U-05", "procurement": "U-10",
             "head": "U-01"}.items()}


def photo(records, who, case_id="TM-2026-417", data=JPEG, name="shelf.jpg"):
    import io
    return records.add_evidence(who, case_id, io.BytesIO(data), name, {"category": "Product photo"})


# ---------- cases ----------
def test_who_may_delete_a_case(records, case_model, people):
    case = case_model.case("TM-2026-417")  # owned by Youssef (Legal-UAE)
    assert records.can_delete_case(people["youssef"], case)            # the owner
    assert records.can_delete_case(people["ops"], case)                # Legal Operations
    assert records.can_delete_case(people["head"], case)               # Leadership
    assert records.can_delete_case(ADMIN, case)                        # the administrator
    assert not records.can_delete_case(people["sara"], case)           # another counsel on the team
    assert not records.can_delete_case(people["procurement"], case)    # read-only role
    with pytest.raises(RecordError, match="Only the case owner") as e:
        records.delete_case(people["sara"], "TM-2026-417", "Duplicate")
    assert e.value.status == 403
    with pytest.raises(RecordError, match="reason"):
        records.delete_case(people["youssef"], "TM-2026-417", "  ")
    with pytest.raises(RecordError) as e:  # Omar can't see a UAE case at all
        records.delete_case(people["omar"], "TM-2026-417", "Duplicate")
    assert e.value.status == 404


def test_a_deleted_case_leaves_every_view_and_comes_back_when_restored(records, case_model, people):
    fu = records.create_follow_up(people["youssef"], "TM-2026-417",
                                  {"kind": "Internal follow-up", "title": "Check the shelf", "period_days": 3})
    before = case_model.query(people["ops"], "SELECT COUNT(*) FROM fact_case")["rows"][0][0]
    assert records.delete_case(people["youssef"], "TM-2026-417", "Registered twice") == {"case_id": "TM-2026-417",
                                                                                         "deleted": True}
    assert case_model.visible_case(people["ops"], "TM-2026-417") is None
    assert "TM-2026-417" not in {c["case_id"] for c in case_model.visible_cases(people["ops"])}
    assert case_model.query(people["ops"], "SELECT COUNT(*) FROM fact_case")["rows"][0][0] == before - 1  # the assistant's data
    assert case_model.query(people["ops"], "SELECT COUNT(*) FROM case_follow_up WHERE case_id = 'TM-2026-417'")["rows"][0][0] == 0
    assert all(i["case_id"] != "TM-2026-417" for i in records.worklist(people["ops"])["items"])
    with pytest.raises(RecordError) as e:
        records.list_follow_ups(people["youssef"], "TM-2026-417")
    assert e.value.status == 404
    with pytest.raises(RecordError):
        records.get_follow_up(people["youssef"], fu["follow_up_id"])
    assert case_model.hidden_cases() == frozenset({"TM-2026-417"})

    listed = records.deleted_items(ADMIN)
    assert [(d["kind"], d["ref_id"], d["reason"], d["deleted_by"]) for d in listed] == [
        ("case", "TM-2026-417", "Registered twice", "Youssef Nasser")]
    with pytest.raises(RecordError) as e:
        records.deleted_items(people["ops"])  # only the administrator reviews deletions
    assert e.value.status == 403
    with pytest.raises(RecordError):
        records.restore(people["ops"], "case", "TM-2026-417")

    assert records.restore(ADMIN, "case", "TM-2026-417")["restored"] is True
    assert case_model.visible_case(people["ops"], "TM-2026-417") is not None
    assert [f["follow_up_id"] for f in records.list_follow_ups(people["youssef"], "TM-2026-417")] == [fu["follow_up_id"]]
    actions = [e["action"] for e in records.audit(people["ops"], "TM-2026-417")["entries"]]
    assert actions[:2] == ["case.restored", "case.deleted"]
    assert records.audit(people["ops"], "TM-2026-417")["integrity"]["ok"] is True
    assert records.deleted_items(ADMIN) == []


def test_a_deleted_cases_number_is_never_given_out_again(records, case_model, people):
    options = records.register_options(people["ops"])
    data = {"mark_id": options["marks"][0]["mark_id"], "infringer_name": "Shelf Copy Trading",
            "infringer_type": options["infringer_types"][0], "case_type": options["case_types"][0], "country": "UAE",
            "source_channel": options["sources"][0], "priority": "Medium", "lead_counsel_id": "U-04",
            "next_action": "Test purchase"}
    first = records.register_case(people["ops"], data)["case_id"]
    records.delete_case(people["ops"], first, "Entered by mistake")
    second = records.register_case(people["ops"], data)["case_id"]
    assert second != first
    records.restore(ADMIN, "case", first)
    assert case_model.visible_case(people["ops"], first) and case_model.visible_case(people["ops"], second)


def test_reminders_stay_quiet_for_deleted_cases_and_follow_ups(settings, case_model, people):
    records = CaseRecords(settings, case_model, today=lambda: date(2026, 11, 5))
    fu = records.create_follow_up(people["youssef"], "TM-2026-417",
                                  {"kind": "Internal follow-up", "title": "Due soon", "start_date": "2026-11-01",
                                   "period_days": 6})
    records.delete_follow_up(people["youssef"], fu["follow_up_id"], "Not needed")
    records.delete_case(people["youssef"], "TM-2026-424", "Duplicate of TM-2026-417")
    records.run_reminders(date(2026, 11, 7))  # the follow-up's deadline, and the case's own, fall on or before this day
    with records.store.read() as conn:
        about = [r["case_id"] for r in conn.execute(
            "SELECT case_id FROM notifications WHERE read_at IS NULL AND (ref_id = ? OR case_id = 'TM-2026-424')",
            (fu["follow_up_id"],))]
    assert about == []


# ---------- evidence ----------
def test_deleting_and_restoring_evidence(records, case_model, people):
    item = photo(records, people["youssef"])
    eid = item["evidence_id"]
    with pytest.raises(RecordError, match="reason"):
        records.delete_evidence(people["youssef"], eid, "")
    records.delete_evidence(people["sara"], eid, "Wrong store")  # any editor on the case
    assert records.list_evidence(people["youssef"], "TM-2026-417") == []
    assert records.counts(people["youssef"], "TM-2026-417")["evidence"] == 0
    with pytest.raises(RecordError) as e:
        records.get_evidence(people["youssef"], eid)
    assert e.value.status == 404
    assert records.verify()["evidence_problems"] == []  # the file is still on file, unchanged
    assert case_model.query(people["ops"], "SELECT COUNT(*) FROM case_evidence")["rows"][0][0] == 0
    # the same file can be added again; then the deleted copy can't come back beside it
    again = photo(records, people["youssef"])
    assert again["evidence_id"] != eid
    with pytest.raises(RecordError, match="again") as e:
        records.restore(ADMIN, "evidence", eid)
    assert e.value.status == 409
    records.delete_evidence(people["youssef"], again["evidence_id"], "Keep the first copy")
    records.restore(ADMIN, "evidence", eid)
    assert [x["evidence_id"] for x in records.list_evidence(people["youssef"], "TM-2026-417")] == [eid]


def test_a_photo_in_the_current_comparison_cant_be_deleted(records, people):
    item = photo(records, people["youssef"])
    records.record_comparison(people["youssef"], "TM-2026-417", {
        "infringing_sign": "Nutelo", "evidence_id": item["evidence_id"], "visual": "High", "phonetic": "High",
        "conceptual": "Medium", "goods": "Identical", "overall": "High"})
    with pytest.raises(RecordError, match="comparison") as e:
        records.delete_evidence(people["youssef"], item["evidence_id"], "Not needed")
    assert e.value.status == 409


# ---------- follow-ups ----------
def test_deleting_and_restoring_a_follow_up(records, people):
    fu = records.create_follow_up(people["youssef"], "TM-2026-417",
                                  {"kind": "Compliance deadline", "title": "Store to remove the jars", "period_days": 30,
                                   "owner_id": "U-04"})
    fid = fu["follow_up_id"]
    assert records.counts(people["youssef"], "TM-2026-417")["follow_ups_open"] == 1
    records.delete_follow_up(people["youssef"], fid, "Set on the wrong case")
    assert records.list_follow_ups(people["youssef"], "TM-2026-417") == []
    assert records.counts(people["youssef"], "TM-2026-417")["follow_ups_open"] == 0
    assert all(i.get("follow_up_id") != fid for i in records.worklist(people["sara"])["items"])
    assert [n for n in records.notifications(people["sara"])["items"] if n["ref_id"] == fid and not n["read"]] == []
    with pytest.raises(RecordError):
        records.update_follow_up(people["youssef"], fid, {"title": "Changed"})
    records.restore(ADMIN, "follow_up", fid)
    assert [f["follow_up_id"] for f in records.list_follow_ups(people["youssef"], "TM-2026-417")] == [fid]


# ---------- trademark comparisons ----------
def test_deleting_the_current_comparison_brings_back_the_one_before(records, people):
    base = {"visual": "High", "phonetic": "High", "conceptual": "Medium", "goods": "Identical", "overall": "High"}
    first = records.record_comparison(people["youssef"], "TM-2026-417", {**base, "infringing_sign": "Nutelo"})["current"]
    second = records.record_comparison(people["youssef"], "TM-2026-417",
                                       {**base, "infringing_sign": "Nutela", "overall": "Medium"})["current"]
    after = records.delete_comparison(people["youssef"], second["comparison_id"], "Assessed the wrong product")
    assert after["current"]["comparison_id"] == first["comparison_id"]
    assert [h["comparison_id"] for h in after["history"]] == [first["comparison_id"]]
    # restored, the deleted one comes back as history: the current assessment stays current
    records.restore(ADMIN, "comparison", second["comparison_id"])
    view = records.comparison(people["youssef"], "TM-2026-417")
    assert view["current"]["comparison_id"] == first["comparison_id"]
    assert [h["comparison_id"] for h in view["history"]] == [second["comparison_id"], first["comparison_id"]]
    # with every assessment deleted there is none; restoring one makes it current again
    records.delete_comparison(people["youssef"], first["comparison_id"], "x")
    records.delete_comparison(people["youssef"], second["comparison_id"], "x")
    assert records.comparison(people["youssef"], "TM-2026-417")["current"] is None
    records.restore(ADMIN, "comparison", first["comparison_id"])
    assert records.comparison(people["youssef"], "TM-2026-417")["current"]["comparison_id"] == first["comparison_id"]


# ---------- notifications ----------
def test_clearing_notifications(records, people):
    records.create_follow_up(people["youssef"], "TM-2026-417",
                             {"kind": "Internal follow-up", "title": "One", "period_days": 30, "owner_id": "U-04"})
    records.create_follow_up(people["youssef"], "TM-2026-421",
                             {"kind": "Internal follow-up", "title": "Two", "period_days": 30, "owner_id": "U-04"})
    items = records.notifications(people["sara"])["items"]
    mine = [n for n in items if n["kind"] == "assigned"]
    assert len(mine) == 2
    assert records.dismiss(people["sara"], [mine[0]["id"]]) == 1
    left = {n["id"] for n in records.notifications(people["sara"])["items"]}
    assert mine[0]["id"] not in left and mine[1]["id"] in left
    assert records.dismiss(people["youssef"], [mine[1]["id"]]) == 0  # not someone else's
    records.mark_read(people["sara"], None)
    assert records.dismiss(people["sara"], None) >= 1  # every read one
    assert records.notifications(people["sara"])["items"] == []
    records.run_reminders()  # a cleared reminder is not sent again
    assert mine[1]["id"] not in {n["id"] for n in records.notifications(people["sara"])["items"]}


# ---------- documents of a deleted case ----------
def test_a_deleted_cases_documents_leave_the_search_and_the_list(settings, index, people):
    case_model = CaseModel(PACK / "csv", DEMO_TODAY)
    records = CaseRecords(settings, case_model)
    ops = case_model.principal("U-08")
    hits = index.search(ops, "settlement", case_id="TM-2024-421")
    assert hits, "the pack's settlement agreement is searchable"
    listed = {d["case_id"] for d in views.documents(index, ops)["documents"]}
    assert "TM-2024-421" in listed
    case = case_model.case("TM-2024-421")
    owner = case_model.principal(case["lead_counsel_id"])
    records.delete_case(owner, "TM-2024-421", "Test")
    hidden = case_model.hidden_cases()
    assert index.search(ops, "settlement", case_id="TM-2024-421", hidden_cases=hidden) == []
    assert "TM-2024-421" not in {d["case_id"] for d in views.documents(index, ops, hidden)["documents"]}
    name = hits[0].file_name
    assert index.document_meta(ops, name) is not None and index.document_meta(ops, name, hidden) is None


# ---------- over HTTP, with the administrator ----------
@pytest.fixture
def client(settings, index, fake_claude):
    s = dataclasses.replace(settings, admin_password=ADMIN_PASSWORD)
    with TestClient(create_app(s, Assistant(s, CaseModel(PACK / "csv", DEMO_TODAY), index, client=fake_claude.client()))) as c:
        c.headers["X-Ferrero"] = "1"
        yield c


def as_user(c, who, password=TEST_PASSWORD):
    r = c.post("/api/auth/login", json={"login": who, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["user"]


def delete(c, url, reason="Entered by mistake"):
    return c.request("DELETE", url, json={"reason": reason})


def test_delete_and_restore_over_http(client):
    as_user(client, "U-04")  # Sara: on the UAE team, but not the owner
    assert client.get("/api/cases/TM-2026-417").json()["permissions"]["delete"] is False
    r = delete(client, "/api/cases/TM-2026-417")
    assert r.status_code == 403 and r.json()["code"] == "cannot_delete"
    as_user(client, "U-07")  # Youssef owns it
    assert client.request("DELETE", "/api/cases/TM-2026-417").status_code == 400  # a reason is required
    assert delete(client, "/api/cases/TM-2026-417").json() == {"case_id": "TM-2026-417", "deleted": True}
    assert client.get("/api/cases/TM-2026-417").status_code == 404
    assert "TM-2026-417" not in {c["case_id"] for c in client.get("/api/cases").json()}
    assert client.get("/api/admin/deleted").status_code == 403
    # without the app's header, a page elsewhere can't delete with the user's cookie
    assert client.request("DELETE", "/api/cases/TM-2026-421", json={"reason": "x"},
                          headers={"X-Ferrero": ""}).status_code == 403

    as_user(client, "admin@ferrero.com", ADMIN_PASSWORD)
    deleted = client.get("/api/admin/deleted").json()
    assert [(d["kind"], d["ref_id"]) for d in deleted["records"]] == [("case", "TM-2026-417")] and deleted["users"] == []
    r = client.post("/api/admin/deleted/case/TM-2026-417/restore")
    assert r.status_code == 200 and r.json()["restored"] is True
    assert client.get("/api/cases/TM-2026-417").status_code == 200
    assert client.post("/api/admin/deleted/case/TM-2026-417/restore").status_code == 404  # already back
    assert client.post("/api/admin/deleted/nonsense/X/restore").status_code == 422


def test_follow_up_comparison_and_notification_endpoints(client):
    as_user(client, "U-07")
    fu = client.post("/api/cases/TM-2026-417/follow-ups",
                     json={"kind": "Internal follow-up", "title": "Ring the store", "period_days": 5}).json()
    assert delete(client, f"/api/follow-ups/{fu['follow_up_id']}").json()["deleted"] is True
    assert client.get("/api/cases/TM-2026-417/follow-ups").json() == []
    base = {"visual": "High", "phonetic": "High", "conceptual": "Medium", "goods": "Identical", "overall": "High"}
    cmp = client.post("/api/cases/TM-2026-417/comparison", json={**base, "infringing_sign": "Nutelo"}).json()["current"]
    view = delete(client, f"/api/comparisons/{cmp['comparison_id']}").json()
    assert view["current"] is None and view["history"] == []
    assert client.post("/api/notifications/dismiss", json={"ids": None}).status_code == 200


def test_deleting_and_restoring_an_account(client):
    as_user(client, "admin@ferrero.com", ADMIN_PASSWORD)
    r = delete(client, "/api/admin/users/U-07", "Left the company")
    assert r.status_code == 409 and r.json()["code"] == "still_owns"  # Youssef still owns open cases
    added = client.post("/api/admin/users", json={"full_name": "Rana Haddad", "email": "rana.haddad@example.com",
                                                   "job_title": "Paralegal", "entra_group": "Legal-UAE", "country": "UAE",
                                                   "password": "Temporary-pass-2026"}).json()
    uid = added["user_id"]
    assert delete(client, f"/api/admin/users/{uid}", "").status_code == 400  # a reason is required
    assert delete(client, "/api/admin/users/U-00", "x").status_code == 409  # not the administrator's own account
    assert delete(client, f"/api/admin/users/{uid}", "Joined by mistake").json() == {"user_id": uid, "deleted": True}
    assert uid not in {u["user_id"] for u in client.get("/api/admin/users").json()["users"]}
    assert [u["user_id"] for u in client.get("/api/admin/deleted").json()["users"]] == [uid]
    again = client.post("/api/admin/users", json={"full_name": "Rana H", "email": "rana.haddad@example.com",
                                                   "job_title": "Paralegal", "entra_group": "Legal-UAE", "country": "UAE",
                                                   "password": "Temporary-pass-2026"})
    assert again.status_code == 409 and again.json()["code"] == "deleted"
    r = client.post("/api/auth/login", json={"login": "rana.haddad@example.com", "password": "Temporary-pass-2026"})
    assert r.status_code == 403 and r.json()["code"] == "deleted"
    as_user(client, "admin@ferrero.com", ADMIN_PASSWORD)
    restored = client.post(f"/api/admin/deleted/user/{uid}/restore").json()
    assert restored["user"]["user_id"] == uid and restored["user"]["active"] is True
    assert as_user(client, "rana.haddad@example.com", "Temporary-pass-2026")["user_id"] == uid
