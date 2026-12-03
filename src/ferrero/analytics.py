"""Dashboards computed inside Ferrero from the live case data: no dashboard server.

The four dashboards and the case dashboard of the data pack's Dashboard_Specs (D1-D4, DS-1), with the measures of
its DAX_Measures sheet written in SQL. Every figure comes from the signed-in user's own snapshot of the case model
(``CaseModel.connect``): only the rows their role may see, with every change users have made in the app (cases
registered, moved, closed or deleted), counted to today's date (``reporting_date()``). So a dashboard, the case pages
and the assistant always agree, and a change shows at the dashboards' next refresh.
"""
from __future__ import annotations

import sqlite3
import statistics
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from .casemodel import CaseModel
from .security import Principal

BOARDS: dict[str, tuple[str, str]] = {
    "D1": ("Legal case overview", "What needs attention this week, and where every case stands"),
    "D2": ("Leadership command view", "Whether enforcement pays for itself, and where we are exposed"),
    "D3": ("Intake and triage", "Whether reports are triaged in time, and which channels become cases"),
    "D4": ("Infringers and outcomes", "Which infringers and enforcement routes deserve the next budget"),
}
STAGES = ("Intake", "Investigation", "Notice sent", "Filed", "Hearing", "Judgment", "Appeal", "Settled", "Closed")
PRIORITIES = ("Low", "Medium", "High")
AGE_BUCKETS = ("0–90 days", "91–180 days", "181–365 days", "Over 365 days")
OUTCOMES = ("Won", "Partially won", "Settled", "Takedown achieved", "Lost", "Withdrawn")  # the outcome colours' order
WINS = ("Won", "Partially won", "Settled", "Takedown achieved")
DECIDED = WINS + ("Lost",)
TRIAGE = ("New", "Triaged – monitoring", "Triaged – no action", "Linked to case", "Duplicate",
          "Dismissed – not infringing")
APP_STATUSES = ("Detected", "Reported to store", "Takedown requested", "Removed", "Re-listed", "Rejected by store")
TAKEDOWN_ATTEMPTED = ("Removed", "Rejected by store", "Re-listed", "Takedown requested")
TAKEDOWN_BUCKETS = ((7, "Up to 7 days"), (14, "8–14 days"), (30, "15–30 days"), (60, "31–60 days"), (None, "Over 60 days"))
INTAKE_STATUSES = ("Under review", "Monitoring", "Converted to case", "Merged into existing case",
                   "Rejected – insufficient evidence")


class FilterError(ValueError):
    pass


@dataclass(frozen=True)
class Filters:
    """The dashboards' slicers. None: everything the user may see."""
    country: str | None = None
    mark: str | None = None
    case_type: str | None = None
    year: int | None = None

    @classmethod
    def of(cls, country: str | None, mark: str | None, case_type: str | None, year: str | int | None) -> Filters:
        def text(v: str | None) -> str | None:
            v = (v or "").strip()
            if len(v) > 120:
                raise FilterError("Filter value too long")
            return v or None
        y = None
        if year not in (None, ""):
            try:
                y = int(year)
            except (TypeError, ValueError):
                raise FilterError("The year must be a number") from None
            if not 2000 <= y <= 2100:
                raise FilterError("The year is out of range")
        return cls(text(country), text(mark), text(case_type), y)

    def applied(self) -> dict[str, Any]:
        return {"country": self.country, "mark": self.mark, "case_type": self.case_type, "year": self.year}

    def cases(self, alias: str = "") -> tuple[str, list[Any]]:
        """WHERE clause over fact_case."""
        a = f"{alias}." if alias else ""
        clauses, params = [], []
        for column, value in (("country", self.country), ("mark_id", self.mark), ("case_type", self.case_type)):
            if value:
                clauses.append(f"{a}{column} = ?")
                params.append(value)
        if self.year:
            clauses.append(f"substr({a}opened_date, 1, 4) = ?")
            params.append(str(self.year))
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params

    def reports(self, date_column: str) -> tuple[str, list[Any]]:
        """WHERE clause over the intake tables (mailbox, intake forms, app stores): no case type there."""
        clauses, params = [], []
        for column, value in (("country", self.country), ("mark_id", self.mark)):
            if value:
                clauses.append(f"{column} = ?")
                params.append(value)
        if self.year:
            clauses.append(f"substr({date_column}, 1, 4) = ?")
            params.append(str(self.year))
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


class _Db:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def rows(self, sql: str, params: list[Any] | tuple = ()) -> list[dict[str, Any]]:
        cur = self.conn.execute(sql, params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def one(self, sql: str, params: list[Any] | tuple = ()) -> dict[str, Any]:
        found = self.rows(sql, params)
        return found[0] if found else {}

    def values(self, sql: str, params: list[Any] | tuple = ()) -> list[Any]:
        return [r[0] for r in self.conn.execute(sql, params).fetchall()]


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join("'" + v.replace("'", "''") + "'" for v in values) + ")"


def _ratio(a: float | None, b: float | None) -> float | None:
    return (a or 0) / b if b else None


def _kpi(key: str, label: str, value: Any, kind: str = "int", note: str | None = None) -> dict[str, Any]:
    return {"key": key, "label": label, "value": value, "kind": kind, "note": note}


def _months(today: date, n: int) -> list[str]:
    """The last n calendar months as YYYY-MM, oldest first, ending with the current one."""
    y, m, out = today.year, today.month, []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[::-1]


def _month_end(month: str, today: date) -> str:
    y, m = int(month[:4]), int(month[5:7])
    nxt = date(y + (m == 12), 1 if m == 12 else m + 1, 1)
    end = date.fromordinal(nxt.toordinal() - 1)
    return min(end, today).isoformat()


def _stack(rows: list[dict[str, Any]], row_key: str, col_key: str, value_key: str,
           row_order: list[str] | tuple[str, ...] | None = None,
           col_order: list[str] | tuple[str, ...] | None = None, rank_rows: bool = False) -> dict[str, Any]:
    """{series, rows: [{label, values: {series: value}}]} for stacked and grouped charts and matrices.
    ``rank_rows``: rows by their totals, largest first (else in row_order, or as they come)."""
    labels: list[str] = list(row_order) if row_order is not None else []
    cells: dict[str, dict[str, float]] = {}
    totals: dict[str, float] = {}
    for r in rows:
        lab, col, v = r[row_key], r[col_key] or "Not recorded", r[value_key] or 0
        if lab is None:
            continue
        if row_order is None and lab not in labels:
            labels.append(lab)
        cells.setdefault(lab, {})[col] = cells.get(lab, {}).get(col, 0) + v
        totals[col] = totals.get(col, 0) + v
    if rank_rows:
        labels.sort(key=lambda lab: (-sum(cells.get(lab, {}).values()), str(lab)))
    known = [c for c in (col_order or ()) if c in totals]
    series = known + sorted((c for c in totals if c not in known), key=lambda c: (-totals[c], c))
    return {"series": series,
            "rows": [{"label": lab, "values": {s: cells.get(lab, {}).get(s, 0) for s in series}} for lab in labels]}


# ---------- D1 Legal case overview ----------
def _d1(db: _Db, f: Filters, today: date) -> dict[str, Any]:
    where, p = f.cases()
    c = f"WITH c AS (SELECT * FROM fact_case{where}) "
    k = db.one(c + """SELECT
        COALESCE(SUM(status = 'Open'), 0) AS open,
        COALESCE(SUM(opened_date >= date(reporting_date(), '-30 days')), 0) AS new30,
        COALESCE(SUM(status = 'Open' AND next_hearing_date >= reporting_date()
                     AND next_hearing_date <= date(reporting_date(), '+30 days')), 0) AS hearings30,
        COALESCE(SUM(status = 'Open' AND next_action_due < reporting_date()), 0) AS overdue,
        AVG(CASE WHEN status = 'Open' THEN days_open END) AS avg_days_open,
        COALESCE(SUM(status = 'Closed' AND closed_date >= strftime('%Y-01-01', reporting_date())), 0) AS closed_ytd
        FROM c""", p)
    stage = {r["label"]: r["value"] for r in db.rows(
        c + "SELECT stage AS label, COUNT(*) AS value FROM c WHERE status = 'Open' GROUP BY stage", p)}
    by_stage = [{"label": s, "value": stage.pop(s)} for s in STAGES if s in stage]
    by_stage += [{"label": s or "Not recorded", "value": v} for s, v in sorted(stage.items(), key=lambda kv: str(kv[0]))]
    ageing = _stack(db.rows(c + """SELECT CASE WHEN days_open <= 90 THEN '0–90 days' WHEN days_open <= 180 THEN '91–180 days'
                                     WHEN days_open <= 365 THEN '181–365 days' ELSE 'Over 365 days' END AS bucket,
                                     priority, COUNT(*) AS n FROM c WHERE status = 'Open' GROUP BY 1, 2""", p),
                    "bucket", "priority", "n", AGE_BUCKETS, PRIORITIES)
    months = _months(today, 12)
    new_by_month = _stack(db.rows(c + """SELECT substr(opened_date, 1, 7) AS month, source_channel, COUNT(*) AS n FROM c
                                         WHERE substr(opened_date, 1, 7) >= ? GROUP BY 1, 2""", [*p, months[0]]),
                          "month", "source_channel", "n", months)
    upcoming = db.rows(c + """SELECT case_id, title, country, mark_name, court_name, lead_counsel, stage, next_hearing_date,
                                     next_action, next_action_due
                              FROM c WHERE status = 'Open' AND (
                                (next_hearing_date >= reporting_date() AND next_hearing_date <= date(reporting_date(), '+30 days'))
                                OR next_action_due <= date(reporting_date(), '+30 days'))
                              ORDER BY MIN(COALESCE(next_action_due, '9999'), COALESCE(next_hearing_date, '9999')), case_id
                              LIMIT 60""", p)
    for r in upcoming:
        r["overdue"] = bool(r["next_action_due"] and r["next_action_due"] < today.isoformat())
    return {
        "kpis": [
            _kpi("open", "Open cases", k["open"]),
            _kpi("new30", "New cases", k["new30"], note="last 30 days"),
            _kpi("hearings30", "Hearings", k["hearings30"], note="next 30 days"),
            _kpi("overdue", "Overdue actions", k["overdue"], note="open cases past their next action date"),
            _kpi("avg_days_open", "Average days open", k["avg_days_open"], "days", "open cases"),
            _kpi("closed_ytd", "Closed this year", k["closed_ytd"]),
        ],
        "charts": {
            "by_stage": by_stage,
            "by_country": db.rows(c + """SELECT country AS label, COUNT(*) AS value FROM c WHERE status = 'Open'
                                         GROUP BY country ORDER BY value DESC, label""", p),
            "ageing": ageing,
            "new_by_month": new_by_month,
            "upcoming": upcoming,
            "by_counsel": db.rows(c + """SELECT COALESCE(lead_counsel, 'Unassigned') AS label, COUNT(*) AS value FROM c
                                         WHERE status = 'Open' GROUP BY 1 ORDER BY value DESC, label""", p),
            "by_mark": db.rows(c + """SELECT mark_name AS label, COUNT(*) AS value FROM c WHERE status = 'Open'
                                      GROUP BY mark_name ORDER BY value DESC, label""", p),
        },
    }


# ---------- D2 Leadership command view ----------
def _d2(db: _Db, f: Filters, today: date) -> dict[str, Any]:
    where, p = f.cases()
    c = f"WITH c AS (SELECT * FROM fact_case{where}) "
    k = db.one(c + f"""SELECT COALESCE(SUM(claim_amount_aed), 0) AS claimed, COALESCE(SUM(awarded_amount_aed), 0) AS awarded,
        COALESCE(SUM(settlement_amount_aed), 0) AS settled, COALESCE(SUM(recovered_amount_aed), 0) AS recovered,
        COALESCE(SUM(outcome IN {_in(WINS)}), 0) AS wins, COALESCE(SUM(outcome IN {_in(DECIDED)}), 0) AS decided,
        AVG(CASE WHEN status = 'Closed' AND closed_date IS NOT NULL
                 THEN julianday(closed_date) - julianday(opened_date) END) AS avg_days_close
        FROM c""", p)
    spend = db.one(c + "SELECT COALESCE(SUM(i.amount_aed), 0) AS spend FROM fact_invoice i JOIN c ON c.case_id = i.case_id",
                   p)["spend"]
    awarded_settled = k["awarded"] + k["settled"]
    money = db.rows(c + """SELECT substr(opened_date, 1, 4) AS label, COALESCE(SUM(claim_amount_aed), 0) AS claimed,
                              COALESCE(SUM(awarded_amount_aed), 0) + COALESCE(SUM(settlement_amount_aed), 0) AS awarded_settled,
                              COALESCE(SUM(recovered_amount_aed), 0) AS recovered
                           FROM c GROUP BY 1 ORDER BY 1""", p)
    win_rate = db.rows(c + f"""SELECT c.country || ' · ' || COALESCE(d.court_type, 'Court not recorded') AS label,
                                  SUM(c.outcome IN {_in(WINS)}) AS wins, SUM(c.outcome IN {_in(DECIDED)}) AS decided
                               FROM c LEFT JOIN dim_court d ON d.court_id = c.court_id
                               GROUP BY 1 HAVING decided > 0""", p)
    for r in win_rate:
        r["value"] = r["wins"] / r["decided"]
    win_rate.sort(key=lambda r: (-r["value"], -r["decided"], r["label"]))
    # Open cases at each month end: opened by then, and not closed by then.
    spans = db.rows(c + "SELECT opened_date, closed_date FROM c WHERE opened_date IS NOT NULL", p)
    open_over_time = []
    for month in _months(today, 24):
        end = _month_end(month, today)
        n = sum(1 for s in spans if s["opened_date"] <= end and (not s["closed_date"] or s["closed_date"] > end))
        open_over_time.append({"label": month, "value": n, "partial": end == today.isoformat() and month == today.isoformat()[:7]})
    exceptions = []
    for r in db.rows(c + """SELECT case_id, title, country, lead_counsel, days_open, next_action_due, risk_rating,
                                   claim_amount_aed, next_hearing_date FROM c WHERE status = 'Open'""", p):
        reasons = []
        if (r["days_open"] or 0) > 365:
            reasons.append("Open over a year")
        if r["next_action_due"] and r["next_action_due"] < today.isoformat():
            reasons.append("Action overdue")
        if r["risk_rating"] == "High":
            reasons.append("High risk")
        if (r["claim_amount_aed"] or 0) > 1_000_000 and not r["next_hearing_date"]:
            reasons.append("Claim over AED 1M, no hearing")
        if reasons:
            exceptions.append({**r, "reasons": reasons})
    exceptions.sort(key=lambda r: (-len(r["reasons"]), -(r["claim_amount_aed"] or 0), r["case_id"]))
    return {
        "kpis": [
            _kpi("claimed", "Total claimed", k["claimed"], "aed"),
            _kpi("awarded_settled", "Awarded and settled", awarded_settled, "aed"),
            _kpi("recovered", "Recovered", k["recovered"], "aed"),
            _kpi("recovery_rate", "Recovery rate", _ratio(k["recovered"], awarded_settled), "pct", "recovered ÷ awarded and settled"),
            _kpi("win_rate", "Win rate", _ratio(k["wins"], k["decided"]), "pct", f"{k['wins']} of {k['decided']} decided cases"),
            _kpi("spend", "Legal spend", spend, "aed", "invoices"),
            _kpi("spend_to_recovery", "Spend to recovery", _ratio(spend, k["recovered"]), "ratio", "AED spent per AED recovered"),
            _kpi("avg_days_close", "Average days to close", k["avg_days_close"], "days"),
        ],
        "charts": {
            "money_by_year": money,
            "outcome_by_country": _stack(db.rows(c + """SELECT country, outcome, COUNT(*) AS n FROM c WHERE status = 'Closed'
                                                        GROUP BY 1, 2""", p),
                                         "country", "outcome", "n", None, OUTCOMES, rank_rows=True),
            "spend_by_firm": _stack(db.rows(c + """SELECT i.firm, i.category, SUM(i.amount_aed) AS amount FROM fact_invoice i
                                                   JOIN c ON c.case_id = i.case_id GROUP BY 1, 2""", p),
                                    "firm", "category", "amount", rank_rows=True),
            "win_rate": win_rate,
            "open_over_time": open_over_time,
            "exceptions": exceptions[:60],
            "top_infringers": db.rows(c + """SELECT COALESCE(i.infringer_name_en, MAX(c.infringer_name)) AS label,
                                                COUNT(*) AS value, COALESCE(SUM(c.recovered_amount_aed), 0) AS recovered
                                             FROM c LEFT JOIN dim_infringer i ON i.infringer_id = c.infringer_id
                                             GROUP BY c.infringer_id HAVING COUNT(*) >= 2
                                             ORDER BY value DESC, recovered DESC, label LIMIT 10""", p),
        },
    }


# ---------- D3 Infringement intake and triage ----------
def _d3(db: _Db, f: Filters, today: date) -> dict[str, Any]:
    mw, mp = f.reports("received_at")
    fw, fp = f.reports("submitted_at")
    aw, ap = f.reports("detected_date")
    m = f"WITH m AS (SELECT * FROM fact_mailbox{mw}) "
    fo = f"WITH fo AS (SELECT * FROM fact_intake_form{fw}) "
    a = f"WITH a AS (SELECT * FROM fact_appstore{aw}) "
    k = db.one(m + """SELECT COUNT(*) AS reports,
        COALESCE(SUM(received_at >= date(reporting_date(), '-30 days')), 0) AS reports30,
        COALESCE(SUM(triaged_at IS NOT NULL), 0) AS triaged,
        COALESCE(SUM(triaged_at IS NOT NULL AND sla_breached = 1), 0) AS breached,
        COALESCE(SUM(triage_status = 'New'), 0) AS backlog,
        COALESCE(SUM(triage_status = 'Linked to case'), 0) AS linked
        FROM m""", mp)
    hours = db.values(m + """SELECT (julianday(triaged_at) - julianday(received_at)) * 24 FROM m
                             WHERE triaged_at IS NOT NULL""", mp)
    apps = db.one(a + f"""SELECT COALESCE(SUM(status = 'Removed'), 0) AS removed,
        AVG(CASE WHEN removed_date IS NOT NULL AND takedown_requested_date IS NOT NULL
                 THEN julianday(removed_date) - julianday(takedown_requested_date) END) AS avg_days
        FROM a""", ap)
    months = _months(today, 12)
    days = db.values(a + """SELECT julianday(removed_date) - julianday(takedown_requested_date) FROM a
                            WHERE removed_date IS NOT NULL AND takedown_requested_date IS NOT NULL""", ap)
    buckets = []
    lower = 0
    for upper, label in TAKEDOWN_BUCKETS:
        n = sum(1 for d in days if d is not None and d >= lower and (upper is None or d <= upper))
        buckets.append({"label": label, "value": n})
        lower = (upper or 0) + 1
    triage = {r["label"]: r["value"] for r in db.rows(
        m + "SELECT triage_status AS label, COUNT(*) AS value FROM m GROUP BY 1", mp)}
    funnel = [{"label": s, "value": triage.pop(s)} for s in TRIAGE if s in triage]
    funnel += [{"label": s or "Not recorded", "value": v} for s, v in sorted(triage.items(), key=lambda kv: str(kv[0]))]
    return {
        "kpis": [
            _kpi("reports30", "Reports received", k["reports30"], note="last 30 days"),
            _kpi("sla_met", "Triage SLA met", None if not k["triaged"] else 1 - k["breached"] / k["triaged"], "pct",
                 f"{k['breached']} of {k['triaged']} triaged reports breached the SLA"),
            _kpi("median_hours", "Median time to triage", statistics.median(hours) if hours else None, "hours"),
            _kpi("backlog", "Backlog", k["backlog"], note="reports not yet triaged"),
            _kpi("conversion", "Conversion to case", _ratio(k["linked"], k["reports"]), "pct",
                 f"{k['linked']} of {k['reports']} reports became cases"),
            _kpi("takedowns", "App takedowns completed", apps["removed"]),
            _kpi("avg_days_takedown", "Average days to takedown", apps["avg_days"], "days"),
        ],
        "charts": {
            "reports_by_month": _stack(db.rows(m + """SELECT substr(received_at, 1, 7) AS month, channel, COUNT(*) AS n FROM m
                                                     WHERE substr(received_at, 1, 7) >= ? GROUP BY 1, 2""", [*mp, months[0]]),
                                       "month", "channel", "n", months),
            "by_reporter": db.rows(m + """SELECT reporter_type AS label, COUNT(*) AS value FROM m GROUP BY 1
                                          ORDER BY value DESC, label""", mp),
            "triage_funnel": funnel,
            "forms": _stack(db.rows(fo + "SELECT submitter_team, status, COUNT(*) AS n FROM fo GROUP BY 1, 2", fp),
                            "submitter_team", "status", "n", None, INTAKE_STATUSES, rank_rows=True),
            "apps_by_store": _stack(db.rows(a + "SELECT store, status, COUNT(*) AS n FROM a GROUP BY 1, 2", ap),
                                    "store", "status", "n", None, APP_STATUSES, rank_rows=True),
            "days_to_takedown": buckets,
            "reports_by_country_mark": _stack(db.rows(m + """SELECT m.country, COALESCE(k.mark_name, m.mark_id) AS mark, COUNT(*) AS n
                                                            FROM m LEFT JOIN dim_mark k ON k.mark_id = m.mark_id GROUP BY 1, 2""",
                                                      mp),
                                              "country", "mark", "n", rank_rows=True),
        },
    }


# ---------- D4 Infringer and enforcement outcomes ----------
def _d4(db: _Db, f: Filters, today: date) -> dict[str, Any]:
    where, p = f.cases()
    c = f"WITH c AS (SELECT * FROM fact_case{where}) "
    aw, ap = f.reports("detected_date")
    k = db.one(c + """SELECT COUNT(*) AS cases, COUNT(DISTINCT infringer_id) AS infringers,
        COUNT(DISTINCT CASE WHEN status = 'Open' THEN infringer_id END) AS active,
        COALESCE(SUM(status = 'Closed'), 0) AS closed, COALESCE(SUM(recovered_amount_aed), 0) AS recovered,
        AVG(CASE WHEN status = 'Closed' AND closed_date IS NOT NULL
                 THEN julianday(closed_date) - julianday(opened_date) END) AS avg_days
        FROM c""", p)
    repeat = db.one(c + "SELECT COUNT(*) AS n FROM (SELECT infringer_id FROM c GROUP BY infringer_id HAVING COUNT(*) >= 2)",
                    p)["n"]
    apps = db.one(f"WITH a AS (SELECT * FROM fact_appstore{aw}) " + f"""SELECT COALESCE(SUM(status = 'Removed'), 0) AS removed,
        COALESCE(SUM(status IN {_in(TAKEDOWN_ATTEMPTED)}), 0) AS attempted FROM a""", ap)
    league = db.rows(c + f"""SELECT c.infringer_id, COALESCE(i.infringer_name_en, MAX(c.infringer_name)) AS name,
            i.infringer_name_ar AS name_ar, COALESCE(i.infringer_type, MAX(c.infringer_type)) AS type, i.country,
            COUNT(*) AS cases, SUM(c.status = 'Open') AS open, SUM(c.outcome IN ('Won', 'Partially won')) AS won,
            SUM(c.outcome = 'Settled') AS settled, SUM(c.outcome = 'Takedown achieved') AS takedowns,
            SUM(c.outcome = 'Lost') AS lost, COALESCE(SUM(c.recovered_amount_aed), 0) AS recovered
        FROM c LEFT JOIN dim_infringer i ON i.infringer_id = c.infringer_id
        GROUP BY c.infringer_id ORDER BY cases DESC, recovered DESC, name LIMIT 60""", p)
    by_country = db.rows(c + f"""SELECT country AS label, COUNT(*) AS value, SUM(outcome IN {_in(WINS)}) AS wins,
                                    SUM(outcome IN {_in(DECIDED)}) AS decided FROM c GROUP BY 1 ORDER BY value DESC, label""", p)
    for r in by_country:
        r["win_rate"] = _ratio(r["wins"], r["decided"])
    return {
        "kpis": [
            _kpi("active", "Active infringers", k["active"], note="with an open case"),
            _kpi("repeat", "Repeat offenders", repeat, note="two or more cases"),
            _kpi("per_infringer", "Cases per infringer", _ratio(k["cases"], k["infringers"]), "decimal"),
            _kpi("takedown_success", "Takedown success", _ratio(apps["removed"], apps["attempted"]), "pct",
                 f"{apps['removed']} of {apps['attempted']} app takedowns"),
            _kpi("avg_days", "Average days to resolution", k["avg_days"], "days", "closed cases"),
            _kpi("recovered_per_case", "Recovered per closed case", _ratio(k["recovered"], k["closed"]), "aed"),
        ],
        "charts": {
            "league": league,
            "type_vs_outcome": _stack(db.rows(c + """SELECT COALESCE(i.infringer_type, c.infringer_type) AS type,
                                                        COALESCE(c.outcome, 'Pending') AS outcome, COUNT(*) AS n
                                                     FROM c LEFT JOIN dim_infringer i ON i.infringer_id = c.infringer_id
                                                     GROUP BY 1, 2""", p),
                                      "type", "outcome", "n", None, ("Pending",) + OUTCOMES, rank_rows=True),
            "outcome_by_route": _stack(db.rows(c + """SELECT case_type, outcome, COUNT(*) AS n FROM c WHERE status = 'Closed'
                                                     GROUP BY 1, 2""", p),
                                       "case_type", "outcome", "n", None, OUTCOMES, rank_rows=True),
            "resolution_by_country": db.rows(c + """SELECT country AS label, AVG(julianday(closed_date) - julianday(opened_date)) AS value,
                                                       COUNT(*) AS closed FROM c WHERE status = 'Closed' AND closed_date IS NOT NULL
                                                    GROUP BY 1 ORDER BY value DESC, label""", p),
            "by_country": by_country,
            "marks": db.rows(c + """SELECT mark_name AS label, COUNT(*) AS value, COALESCE(SUM(claim_amount_aed), 0) AS claimed
                                    FROM c GROUP BY mark_name ORDER BY value DESC, claimed DESC, label""", p),
        },
    }


_BUILDERS = {"D1": _d1, "D2": _d2, "D3": _d3, "D4": _d4}


def _options(db: _Db, board: str) -> dict[str, Any]:
    """The slicer choices: what this user's own data holds."""
    if board == "D3":
        countries = db.values("""SELECT country FROM fact_mailbox UNION SELECT country FROM fact_intake_form
                                 UNION SELECT country FROM fact_appstore ORDER BY 1""")
        years = db.values("SELECT DISTINCT substr(received_at, 1, 4) FROM fact_mailbox WHERE received_at IS NOT NULL ORDER BY 1 DESC")
        case_types: list[str] = []
    else:
        countries = db.values("SELECT DISTINCT country FROM fact_case WHERE country IS NOT NULL ORDER BY 1")
        years = db.values("SELECT DISTINCT substr(opened_date, 1, 4) FROM fact_case WHERE opened_date IS NOT NULL ORDER BY 1 DESC")
        case_types = db.values("SELECT DISTINCT case_type FROM fact_case WHERE case_type IS NOT NULL ORDER BY 1")
    marks = db.rows("SELECT mark_id AS id, mark_name AS name FROM dim_mark ORDER BY mark_name")
    return {"country": [c for c in countries if c], "mark": marks, "case_type": case_types,
            "year": [int(y) for y in years if y and y.isdigit()]}


def _stamp(model: CaseModel) -> dict[str, str]:
    return {"as_of": model.today.isoformat(), "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def board(model: CaseModel, principal: Principal, name: str, filters: Filters) -> dict[str, Any]:
    """One dashboard (D1-D4) as the principal may see it, with the filters applied."""
    if name not in _BUILDERS:
        raise KeyError(name)
    today = model.today
    conn = model.connect(principal)
    try:
        db = _Db(conn)
        body = _BUILDERS[name](db, filters, today)
        options = _options(db, name)
    finally:
        conn.close()
    title, question = BOARDS[name]
    return {"board": name, "title": title, "question": question, **_stamp(model), "filters": filters.applied(),
            "options": options, **body}


def case_board(model: CaseModel, principal: Principal, case_id: str,
               statuses: Any = None) -> dict[str, Any] | None:
    """The case dashboard (DS-1): one case's money, spend, timeline, follow-ups and documents.

    ``statuses``: the document index's status lookup (``DocumentIndex.statuses``), for the documents' search status.
    """
    s = model.case_summary(principal, case_id)
    if s is None:
        return None
    conn = model.connect(principal)
    try:
        invoices = _Db(conn).rows("""SELECT invoice_id, invoice_date, firm, category, amount_aed, status FROM fact_invoice
                                     WHERE case_id = ? ORDER BY invoice_date, invoice_id""", (case_id,))
    finally:
        conn.close()
    spend = sum(i["amount_aed"] or 0 for i in invoices)
    running, totals = 0.0, {}
    for inv in invoices:
        running += inv["amount_aed"] or 0
        totals[inv["invoice_date"][:7]] = running
    by_month: dict[str, float] = {}  # every month from the first invoice to the last, so time runs evenly
    if totals:
        y, m, last, carried = int(min(totals)[:4]), int(min(totals)[5:7]), max(totals), 0.0
        while True:
            key = f"{y:04d}-{m:02d}"
            carried = by_month[key] = totals.get(key, carried)
            if key >= last:
                break
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    by_category: dict[str, float] = {}
    for inv in invoices:
        by_category[inv["category"]] = by_category.get(inv["category"], 0) + (inv["amount_aed"] or 0)
    documents: Any = None
    if principal.sees_documents and isinstance(s.get("documents_on_file"), list):
        ids = [d["doc_id"] for d in s["documents_on_file"]] + [e["evidence_id"] for e in s.get("evidence_on_file") or []]
        found = statuses(ids) if statuses else {}
        counts: dict[str, int] = {}
        for i in ids:
            st = (found.get(i) or {}).get("index_status") or "Not synced yet"
            counts[st] = counts.get(st, 0) + 1
        searchable = sum(n for st, n in counts.items() if st.startswith("Indexed"))
        documents = {"total": len(ids), "searchable": searchable,
                     "by_status": [{"label": k, "value": v} for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]}
    awarded_settled = (s.get("awarded_amount_aed") or 0) + (s.get("settlement_amount_aed") or 0)
    kpis = [
        _kpi("claimed", "Claimed", s.get("claim_amount_aed") or 0, "aed"),
        _kpi("awarded_settled", "Awarded and settled", awarded_settled, "aed"),
        _kpi("recovered", "Recovered", s.get("recovered_amount_aed") or 0, "aed"),
        _kpi("spend", "Legal spend", spend, "aed", f"{len(invoices)} invoices"),
        _kpi("days_open", "Days open" if s.get("status") == "Open" else "Days to close", s.get("days_open"), "days"),
    ]
    if documents is not None:
        kpis.append(_kpi("searchable", "Documents searchable", _ratio(documents["searchable"], documents["total"]), "pct",
                         f"{documents['searchable']} of {documents['total']} files"))
    return {
        "board": "case", "title": "Case dashboard", **_stamp(model), "case": {k: s.get(k) for k in (
            "case_id", "title", "mark_name", "infringer_name", "infringer_type", "court_name", "country", "case_type",
            "status", "stage", "outcome", "priority", "risk_rating", "lead_counsel", "external_firm", "opened_date",
            "closed_date", "next_hearing_date", "next_action", "next_action_due")},
        "kpis": kpis,
        "charts": {
            "money": [{"label": "Claimed", "value": s.get("claim_amount_aed") or 0},
                      {"label": "Awarded", "value": s.get("awarded_amount_aed") or 0},
                      {"label": "Settled", "value": s.get("settlement_amount_aed") or 0},
                      {"label": "Recovered", "value": s.get("recovered_amount_aed") or 0}],
            "spend_by_category": [{"label": k, "value": v} for k, v in sorted(by_category.items(), key=lambda kv: -kv[1])],
            "spend_over_time": [{"label": k, "value": v} for k, v in by_month.items()],
            "invoices": invoices,
            "timeline": s.get("timeline") or [],
            "follow_ups": s.get("follow_ups") or [],
            "documents": documents,
        },
    }
