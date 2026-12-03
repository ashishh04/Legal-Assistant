"""The dashboards computed in the app (D1-D4 and the case dashboard): the pack's measures, each user's rows only, and
every change made in the app at the next refresh, with no dashboard server."""
import csv

import pytest
from fastapi.testclient import TestClient

from ferrero.analytics import DECIDED, WINS, FilterError, Filters, board, case_board
from ferrero.assistant.agent import Assistant
from ferrero.casemodel import CaseModel
from ferrero.records import CaseRecords
from ferrero.web.app import create_app

from conftest import DEMO_TODAY, PACK, sign_in


def pack(table: str) -> list[dict[str, str]]:
    with (PACK / "csv" / f"{table}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def kpis(result: dict) -> dict:
    return {k["key"]: k["value"] for k in result["kpis"]}


def money(rows: list[dict[str, str]], column: str) -> float:
    return sum(float(r[column] or 0) for r in rows)


@pytest.fixture
def case_model():  # fresh per test: the records lay their changes over it
    return CaseModel(PACK / "csv", DEMO_TODAY)


@pytest.fixture
def records(settings, case_model):
    return CaseRecords(settings, case_model)


def test_the_case_overview_follows_the_pack_measures(case_model):
    rows = pack("fact_case")
    today = DEMO_TODAY.isoformat()  # 2026-11-05: 30 days back is 2026-10-06, ahead 2026-12-05
    open_rows = [r for r in rows if r["status"] == "Open"]
    d1 = board(case_model, case_model.principal("U-08"), "D1", Filters())
    k = kpis(d1)
    assert k["open"] == len(open_rows) == 37
    assert k["new30"] == sum(1 for r in rows if r["opened_date"] >= "2026-10-06")
    assert k["hearings30"] == sum(1 for r in open_rows if r["next_hearing_date"] and today <= r["next_hearing_date"] <= "2026-12-05")
    assert k["overdue"] == sum(1 for r in open_rows if r["next_action_due"] and r["next_action_due"] < today)
    assert k["closed_ytd"] == sum(1 for r in rows if r["status"] == "Closed" and r["closed_date"] >= "2026-01-01")
    assert sum(s["value"] for s in d1["charts"]["by_stage"]) == 37
    assert [s["label"] for s in d1["charts"]["by_stage"]][:2] == ["Intake", "Investigation"]  # in the order cases move
    assert sum(sum(r["values"].values()) for r in d1["charts"]["ageing"]["rows"]) == 37
    assert len(d1["charts"]["new_by_month"]["rows"]) == 12 and d1["charts"]["new_by_month"]["rows"][-1]["label"] == "2026-11"


def test_the_leadership_view_follows_the_pack_measures(case_model):
    rows, invoices = pack("fact_case"), pack("fact_invoice")
    k = kpis(board(case_model, case_model.principal("U-01"), "D2", Filters()))  # Head of Legal: every country
    assert k["claimed"] == money(rows, "claim_amount_aed")
    assert k["recovered"] == money(rows, "recovered_amount_aed")
    assert k["awarded_settled"] == money(rows, "awarded_amount_aed") + money(rows, "settlement_amount_aed")
    assert k["spend"] == money(invoices, "amount_aed")
    wins, decided = sum(r["outcome"] in WINS for r in rows), sum(r["outcome"] in DECIDED for r in rows)
    assert k["win_rate"] == pytest.approx(wins / decided)
    assert k["recovery_rate"] == pytest.approx(k["recovered"] / k["awarded_settled"])


def test_intake_and_outcomes_follow_the_pack_measures(case_model):
    mail, apps = pack("fact_mailbox"), pack("fact_appstore")
    ops = case_model.principal("U-08")
    d3 = kpis(board(case_model, ops, "D3", Filters()))
    assert d3["conversion"] == pytest.approx(sum(m["triage_status"] == "Linked to case" for m in mail) / len(mail))
    assert d3["takedowns"] == sum(a["status"] == "Removed" for a in apps)
    d4 = board(case_model, ops, "D4", Filters())
    assert kpis(d4)["takedown_success"] == pytest.approx(
        sum(a["status"] == "Removed" for a in apps)
        / sum(a["status"] in ("Removed", "Rejected by store", "Re-listed", "Takedown requested") for a in apps))
    assert sum(r["cases"] for r in d4["charts"]["league"]) == len(pack("fact_case"))


def test_each_user_sees_only_their_own_rows(case_model):
    omar = case_model.principal("U-05")  # Legal-KSA
    d1 = board(case_model, omar, "D1", Filters())
    assert kpis(d1)["open"] == 9
    assert {r["label"] for r in d1["charts"]["by_country"]} == {"KSA"}
    assert d1["options"]["country"] == ["KSA"]
    d3 = board(case_model, omar, "D3", Filters())
    assert {r["label"] for r in d3["charts"]["reports_by_country_mark"]["rows"]} == {"KSA"}
    assert case_board(case_model, omar, "TM-2024-428") is None  # a UAE case
    procurement = case_board(case_model, case_model.principal("U-10"), "TM-2024-428")
    assert procurement is not None and procurement["charts"]["documents"] is None  # no documents for this role


def test_the_slicers_narrow_every_figure(case_model):
    ops = case_model.principal("U-08")
    uae = board(case_model, ops, "D1", Filters(country="UAE"))
    assert {r["label"] for r in uae["charts"]["by_country"]} == {"UAE"}
    assert kpis(uae)["open"] == sum(1 for r in pack("fact_case") if r["status"] == "Open" and r["country"] == "UAE")
    assert [r["label"] for r in board(case_model, ops, "D2", Filters(year=2025))["charts"]["money_by_year"]] == ["2025"]
    marked = board(case_model, ops, "D3", Filters(mark="MK-01"))
    assert {s for r in marked["charts"]["reports_by_country_mark"]["rows"] for s, v in r["values"].items() if v} == {"VELORA"}
    with pytest.raises(FilterError):
        Filters.of(None, None, None, "last year")


def test_a_change_in_the_app_shows_at_the_next_refresh(records, case_model):
    ops = case_model.principal("U-08")
    before = kpis(board(case_model, ops, "D1", Filters()))
    options = records.register_options(ops)
    new = records.register_case(ops, {
        "mark_id": options["marks"][0]["mark_id"], "infringer_name": "Shelf Copy Trading",
        "infringer_type": options["infringer_types"][0], "case_type": options["case_types"][0], "country": "UAE",
        "source_channel": options["sources"][0], "priority": "High", "lead_counsel_id": "U-04",
        "next_action": "Test purchase"})["case_id"]
    after = kpis(board(case_model, ops, "D1", Filters()))
    assert (after["open"], after["new30"]) == (before["open"] + 1, before["new30"] + 1)
    records.delete_case(ops, new, "Entered by mistake")
    assert kpis(board(case_model, ops, "D1", Filters()))["open"] == before["open"]  # deleted: gone from the figures


def test_dashboards_over_http(settings, index):
    app = create_app(settings, Assistant(settings, CaseModel(PACK / "csv", DEMO_TODAY), index))
    with TestClient(app) as anon:
        assert anon.get("/api/analytics/D1").status_code == 401
    with TestClient(app) as c:
        sign_in(c, "U-05")
        d1 = c.get("/api/analytics/D1").json()
        assert (d1["board"], d1["as_of"], kpis(d1)["open"]) == ("D1", DEMO_TODAY.isoformat(), 9)
        assert c.get("/api/analytics/d3").json()["board"] == "D3"
        assert c.get("/api/analytics/D9").status_code == 404
        assert c.get("/api/analytics/D2", params={"year": "abc"}).status_code == 400
        assert c.get("/api/analytics/case/TM-2024-428").status_code == 404  # a UAE case: not Omar's
        sign_in(c, "U-08")
        case = c.get("/api/analytics/case/tm-2024-428").json()
        assert kpis(case)["claimed"] == 3_334_000 and case["case"]["case_id"] == "TM-2024-428"
        assert case["charts"]["documents"]["total"] >= 1
        assert "dashboards" not in c.get("/api/meta").json()  # nothing points at a dashboard server any more
