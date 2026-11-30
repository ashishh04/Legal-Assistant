"""The case model: the pack's tables (the data behind the Power BI dashboards), filtered per user.

Each principal gets an in-memory SQLite database that contains only the rows their role may
see, so any SQL the assistant writes is row-level secure by construction. The database is
built once per access scope and day, cached as a serialised snapshot, and opened read-only per query
(an authorizer allows SELECT and reads only; one statement per call; time and row limits).

The model works to one date, "today" (``CaseModel.today``, ``reporting_date()`` in queries): the real date as the
app runs, or a fixed one. Open cases' ``days_open`` is counted up to it.

The pack's CSVs are the baseline and are never written. What users change or add (case fields, cases
registered in the app, follow-ups, evidence, trademark comparisons, the audit trail; see ``ferrero.records``) is
layered on top with ``apply_overlay``, so pages, KPIs and the assistant all read the same, current case data.
"""
from __future__ import annotations

import csv
import re
import sqlite3
import threading
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable

from .security import Principal, role_for_group

TABLES = (
    "dim_mark", "dim_court", "dim_infringer", "dim_user",
    "fact_case", "fact_case_event", "fact_document", "fact_mailbox", "fact_intake_form", "fact_appstore", "fact_invoice",
)
HIDDEN_COLUMNS = {"dim_user": {"email"}}  # not needed to answer questions; keep personal data out of the prompt
CASE_CHILD_TABLES = {"fact_case_event", "fact_invoice", "fact_document"}
COUNTRY_TABLES = {"fact_mailbox", "fact_intake_form", "fact_appstore"}
# Commercial-sensitivity fields: not in the pack, set by users (ferrero.records); empty until assessed.
EXTRA_CASE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("business_priority", "TEXT"), ("consultation_required", "INTEGER"), ("commercial_relationship", "TEXT"),
    ("consultation_status", "TEXT"), ("consultation_contact", "TEXT"), ("consultation_notes", "TEXT"),
)
# Tables the case records add (per case, like the child tables); evidence is a document, so hidden like fact_document.
RECORD_TABLES = ("case_follow_up", "case_evidence", "case_audit", "case_mark_comparison")
DOCUMENT_TABLES = {"fact_document", "case_evidence"}

_INT = re.compile(r"-?\d+\Z")
_REAL = re.compile(r"-?\d+(\.\d+)?([eE][-+]?\d+)?\Z")
_ALLOWED_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    getattr(sqlite3, "SQLITE_RECURSIVE", 33),
}


class QueryError(ValueError):
    """A query the case model refused or could not run; the message is safe to show the model."""


@dataclass
class Table:
    name: str
    columns: list[str]
    types: list[str]
    rows: list[tuple]

    def dicts(self) -> list[dict[str, Any]]:
        return [dict(zip(self.columns, row)) for row in self.rows]


def _converter(values: list[str]) -> tuple[str, Callable[[str], Any]]:
    if values and all(v in ("True", "False") for v in values):
        return "INTEGER", lambda v: None if v == "" else int(v == "True")
    if values and all(_INT.match(v) for v in values):
        return "INTEGER", lambda v: None if v == "" else int(v)
    if values and all(_REAL.match(v) for v in values):
        return "REAL", lambda v: None if v == "" else float(v)
    return "TEXT", lambda v: None if v == "" else v


def load_table(path: Path, hidden: set[str] | frozenset[str] = frozenset()) -> Table:
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        raw = [row for row in reader if row]
    keep = [i for i, c in enumerate(header) if c not in hidden]
    types, convs = [], []
    for i in keep:
        t, conv = _converter([r[i] for r in raw if i < len(r) and r[i] != ""])
        types.append(t)
        convs.append(conv)
    rows = [tuple(conv(r[i] if i < len(r) else "") for i, conv in zip(keep, convs)) for r in raw]
    return Table(path.stem, [header[i] for i in keep], types, rows)


def _read_only_authorizer(action: int, *_: Any) -> int:
    return sqlite3.SQLITE_OK if action in _ALLOWED_ACTIONS else sqlite3.SQLITE_DENY


class CaseModel:
    def __init__(self, csv_dir: Path, today: date | Callable[[], date], catalogue: Path | None = None):
        """``today``: the date the model works to (what is overdue, how long a case has been open, ``reporting_date()``
        in queries). A function is asked each time, so a running app follows the calendar; a date stays fixed."""
        self._today: Callable[[], date] = today if callable(today) else (lambda: today)
        self.tables: dict[str, Table] = {
            name: load_table(csv_dir / f"{name}.csv", HIDDEN_COLUMNS.get(name, frozenset())) for name in TABLES
        }
        if catalogue is not None and catalogue.is_file():
            # The document corpus's own catalogue (<corpus>_meta/fact_document.csv): the same rows, with the real
            # file names and the dates the files carry, which follow the case timeline.
            self.tables["fact_document"] = load_table(catalogue, HIDDEN_COLUMNS.get("fact_document", frozenset()))
        pack = self.tables["fact_case"]
        self._base_cases = Table(pack.name, pack.columns + [c for c, _ in EXTRA_CASE_COLUMNS],
                                 pack.types + [t for _, t in EXTRA_CASE_COLUMNS],
                                 [row + (None,) * len(EXTRA_CASE_COLUMNS) for row in pack.rows])
        self.tables["fact_case"] = self._base_cases
        self._base_infringers = self.tables["dim_infringer"]
        self._cases = {r["case_id"]: r for r in self.tables["fact_case"].dicts()}
        self._all_cases = self._cases  # including deleted ones: the document sync keeps their files ready for a restore
        self._pack_ids = frozenset(self._cases)
        self._records_by_case: dict[str, dict[str, list[dict]]] = {}
        self._marks = {r["mark_id"]: r for r in self.tables["dim_mark"].dicts()}
        self._infringers = {r["infringer_id"]: r for r in self.tables["dim_infringer"].dicts()}
        self._base_user_table = self.tables["dim_user"]
        self._users = {r["user_id"]: r for r in self._base_user_table.dicts()}
        self._extra_emails: dict[str, str] = {}
        self._disabled: frozenset[str] = frozenset()
        self._hidden: frozenset[str] = frozenset()  # deleted cases: in no list, query, KPI or reminder
        self._docs_by_file = {r["title"]: r for r in self.tables["fact_document"].dicts()}
        self._docs_by_id = {r["doc_id"]: r for r in self.tables["fact_document"].dicts()}
        self._by_case: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
        for name in CASE_CHILD_TABLES:
            for r in self.tables[name].dicts():
                self._by_case[r["case_id"]][name].append(r)
        self._snapshots: dict[tuple, bytes] = {}
        self._lock = threading.Lock()

    @property
    def today(self) -> date:
        return self._today()

    # ---------- directory ----------
    def set_directory(self, extra_users: list[dict[str, Any]], disabled: set[str] | frozenset[str]) -> None:
        """People beyond the pack's dim_user (the administrator, users the administrator added) and disabled accounts.

        A disabled person keeps their name on the record (audit trail, owners) but is no principal: they can't sign in,
        own a case or receive reminders.
        """
        cols = self._base_user_table.columns
        table = Table("dim_user", cols, self._base_user_table.types,
                      self._base_user_table.rows + [tuple(u.get(c) for c in cols) for u in extra_users])
        users = {r["user_id"]: r for r in table.dicts()}
        with self._lock:
            self.tables = {**self.tables, "dim_user": table}
            self._users, self._disabled = users, frozenset(disabled)
            self._extra_emails = {u["user_id"]: u["email"] for u in extra_users if u.get("email")}
            self._snapshots.clear()

    def email(self, user_id: str) -> str | None:
        """The address of someone added beyond the pack (the pack's addresses stay out of the model)."""
        return self._extra_emails.get(user_id)

    def users(self) -> list[dict[str, Any]]:
        out = []
        for u in self._users.values():
            role = role_for_group(u["entra_group"])
            active = u["user_id"] not in self._disabled
            out.append({**u, "access": role.description, "documents": role.documents, "can_edit": role.can_edit,
                        "case_groups": sorted(role.case_groups), "active": active, "can_own": role.can_own and active,
                        "admin": role.admin})
        return out

    def user(self, user_id: str) -> dict[str, Any] | None:
        return self._users.get(user_id)

    # ---------- the case records layered over the pack ----------
    def apply_overlay(self, case_fields: dict[str, dict[str, Any]], record_tables: dict[str, Table],
                      new_cases: list[dict[str, Any]] | None = None,
                      new_infringers: list[dict[str, Any]] | None = None,
                      hidden_cases: frozenset[str] | set[str] = frozenset()) -> None:
        """Show users' changes over the pack: cases and infringers registered in the app, changed case fields (per
        case) and the record tables (RECORD_TABLES). ``hidden_cases``: deleted cases, left out of everything (their
        child rows go with them, as the snapshots keep only the rows of visible cases).

        Replaces any earlier overlay. Derived columns (lead counsel's name, days open) follow the changed fields.
        Cached snapshots are dropped, so the next query sees the change.
        """
        hidden = frozenset(hidden_cases)
        cols = self._base_cases.columns
        at = {c: i for i, c in enumerate(cols)}
        icols = self._base_infringers.columns
        infringers_table = Table("dim_infringer", icols, self._base_infringers.types,
                                 self._base_infringers.rows + [tuple(r.get(c) for c in icols) for r in new_infringers or []])
        rows, hidden_rows = [], []
        for row in self._base_cases.rows + [tuple(r.get(c) for c in cols) for r in new_cases or []]:
            changes = case_fields.get(row[at["case_id"]])
            if changes:
                r = list(row)
                for name, value in changes.items():
                    if name in at:
                        r[at[name]] = int(value) if isinstance(value, bool) else value
                owner = self._users.get(r[at["lead_counsel_id"]])
                if owner:
                    r[at["lead_counsel"]] = owner["full_name"]
                r[at["days_open"]] = self._days_open(r[at["opened_date"]], r[at["closed_date"]], r[at["status"]])
                row = tuple(r)
            (hidden_rows if row[at["case_id"]] in hidden else rows).append(row)
        cases_table = Table("fact_case", cols, self._base_cases.types, rows)
        tables = {**{k: v for k, v in self.tables.items() if k not in RECORD_TABLES}, "fact_case": cases_table,
                  "dim_infringer": infringers_table, **{k: v for k, v in record_tables.items() if k in RECORD_TABLES}}
        by_case: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
        for name in RECORD_TABLES:
            if name in tables:
                for r in tables[name].dicts():
                    by_case[r["case_id"]][name].append(r)
        cases = {r["case_id"]: r for r in cases_table.dicts()}
        all_cases = {**cases, **{row[at["case_id"]]: dict(zip(cols, row)) for row in hidden_rows}}
        with self._lock:
            tables["dim_user"] = self.tables["dim_user"]  # the directory may have changed meanwhile (set_directory)
            self.tables, self._cases, self._records_by_case = tables, cases, by_case
            self._all_cases = all_cases
            self._infringers = {r["infringer_id"]: r for r in infringers_table.dicts()}
            self._hidden = hidden
            self._snapshots.clear()

    def hidden_cases(self) -> frozenset[str]:
        """Deleted cases: the document search and the documents list leave their files out too."""
        return self._hidden

    def in_pack(self, case_id: str) -> bool:
        """Whether the case is in the tracker as delivered (the dashboards' data), not registered in the app."""
        return case_id in self._pack_ids

    def marks(self) -> list[dict[str, Any]]:
        return list(self._marks.values())

    def mark(self, mark_id: str) -> dict[str, Any] | None:
        return self._marks.get(mark_id)

    def infringers(self) -> list[dict[str, Any]]:
        """Every infringer on record (the pack's and those registered with a case), unfiltered."""
        return list(self._infringers.values())

    def base_cases(self) -> list[dict[str, Any]]:
        """The pack's cases as delivered, before any overlay (the source of the form choices)."""
        return self._base_cases.dicts()

    def _days_open(self, opened: str | None, closed: str | None, status: str | None, today: date | None = None) -> int | None:
        if not opened:
            return None
        end = date.fromisoformat(closed) if status == "Closed" and closed else today or self.today
        return (end - date.fromisoformat(opened)).days

    def principal(self, user_id: str) -> Principal | None:
        u = self._users.get(user_id)
        if u is None or user_id in self._disabled:
            return None
        return Principal(u["user_id"], u["full_name"], u["job_title"], u["entra_group"], role_for_group(u["entra_group"]))

    # ---------- unfiltered lookups (for the sync, which assigns access metadata) ----------
    def case(self, case_id: str) -> dict[str, Any] | None:
        """Any case, deleted ones included: the sync indexes their files too (searches leave them out), so a restored
        case has its documents back at once."""
        return self._all_cases.get(case_id)

    def catalogue_entry(self, file_name: str) -> dict[str, Any] | None:
        return self._docs_by_file.get(file_name)

    def catalogue_by_id(self, doc_id: str) -> dict[str, Any] | None:
        return self._docs_by_id.get(doc_id)

    def case_names(self, case_id: str) -> list[str]:
        """Names a genuine document of this case would mention: its mark and the infringer, in English and Arabic."""
        c = self._all_cases.get(case_id)
        if c is None:
            return []
        mark = self._marks.get(c["mark_id"], {})
        infringer = self._infringers.get(c["infringer_id"], {})
        names = [mark.get("mark_name"), mark.get("mark_name_ar"), infringer.get("infringer_name_en"),
                 infringer.get("infringer_name_ar")]
        return [n for n in names if n]

    def cases(self) -> list[dict[str, Any]]:
        """Every case as it currently stands (pack plus users' changes), unfiltered: for reminders, not for display."""
        return list(self._cases.values())

    # ---------- filtered access ----------
    def visible_cases(self, principal: Principal) -> list[dict[str, Any]]:
        return [r for r in self._cases.values() if principal.sees_group(r["access_group"])]

    def visible_case(self, principal: Principal, case_id: str) -> dict[str, Any] | None:
        r = self._cases.get(case_id)
        return r if r is not None and principal.sees_group(r["access_group"]) else None

    def case_summary(self, principal: Principal, case_id: str) -> dict[str, Any] | None:
        r = self.visible_case(principal, case_id)
        if r is None:
            return None
        children = self._by_case.get(case_id, {})
        invoices = children.get("fact_invoice", [])
        by_cat = Counter()
        for inv in invoices:
            by_cat[inv["category"]] += inv["amount_aed"] or 0
        keep = ("case_id", "title", "mark_id", "infringer_id", "case_type", "country", "court_name", "court_id", "status",
                "stage", "outcome",
                "opened_date", "closed_date", "priority", "risk_rating", "mark_name", "infringer_name", "infringer_type",
                "lead_counsel_id", "lead_counsel", "external_firm", "source_channel", "currency", "claim_amount_local",
                "claim_amount_aed", "awarded_amount_local", "awarded_amount_aed", "settlement_amount_local",
                "settlement_amount_aed", "recovered_amount_local", "recovered_amount_aed", "next_hearing_date", "next_action",
                "next_action_due", "last_action_date", "days_open", "language", "sensitivity", "access_group",
                *(c for c, _ in EXTRA_CASE_COLUMNS))
        summary: dict[str, Any] = {k: r.get(k) for k in keep}
        if r.get("status") == "Open":  # an open case's stored figure is as of the day its row was written
            summary["days_open"] = self._days_open(r.get("opened_date"), None, "Open")
        if summary["consultation_required"] is not None:
            summary["consultation_required"] = bool(summary["consultation_required"])
        summary["timeline"] = [
            {k: e[k] for k in ("event_date", "event_type", "external_fees_aed")}
            for e in sorted(children.get("fact_case_event", []), key=lambda e: (e["event_date"], e["event_id"]))
        ]
        summary["invoices"] = {"count": len(invoices), "total_aed": sum(by_cat.values()), "by_category_aed": dict(by_cat)}
        records = self._records_by_case.get(case_id, {})
        summary["follow_ups"] = [
            {k: f[k] for k in ("follow_up_id", "kind", "title", "owner_name", "due_date", "status", "decision")}
            for f in sorted(records.get("case_follow_up", []), key=lambda f: (f["status"] != "Open", f["due_date"]))
        ]
        current = [m for m in records.get("case_mark_comparison", []) if m["status"] == "Current"]
        summary["mark_comparison"] = (
            {k: current[-1][k] for k in ("comparison_id", "infringing_sign", "visual", "phonetic", "conceptual", "goods",
                                         "overall", "notes", "word_similarity", "assessed_by", "assessed_at")}
            if current else None)
        if principal.sees_documents:
            summary["documents_on_file"] = [
                {k: d[k] for k in ("doc_id", "doc_type", "language", "doc_date", "title")}
                for d in sorted(children.get("fact_document", []), key=lambda d: (d["doc_date"] or "", d["doc_id"]))
            ]
            summary["evidence_on_file"] = [
                {k: e[k] for k in ("evidence_id", "category", "title", "captured_on", "location", "file_name",
                                   "uploaded_by", "uploaded_at")}
                for e in records.get("case_evidence", []) if e["status"] == "Active"
            ]
        else:
            summary["documents_on_file"] = "not available for this user's role"
            summary["evidence_on_file"] = "not available for this user's role"
        return summary

    def connect(self, principal: Principal) -> sqlite3.Connection:
        day = self.today  # read once: the data and reporting_date() must agree, also across midnight
        data = self._snapshot(principal, day)
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        conn.deserialize(data)
        today = day.isoformat()
        for name in ("reporting_date", "demo_today"):  # demo_today kept as an alias for older queries
            conn.create_function(name, 0, lambda: today, deterministic=True)
        conn.set_authorizer(_read_only_authorizer)
        return conn

    def query(self, principal: Principal, sql: str, max_rows: int = 200, time_limit: float = 3.0) -> dict[str, Any]:
        sql = sql.strip().rstrip(";").strip()
        if not sql:
            raise QueryError("Empty query.")
        conn = self.connect(principal)
        deadline = time.monotonic() + time_limit
        conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
        try:
            cur = conn.execute(sql)
            if cur.description is None:
                raise QueryError("Only SELECT queries are allowed.")
            columns = [d[0] for d in cur.description]
            rows = cur.fetchmany(max_rows + 1)
        except (sqlite3.Error, sqlite3.Warning) as e:
            msg = str(e)
            if "interrupted" in msg:
                msg = "The query took too long. Aggregate in SQL or add filters."
            elif "not authorized" in msg:
                msg = "Only read-only SELECT queries are allowed."
            raise QueryError(msg) from None
        finally:
            conn.close()
        return {
            "columns": columns,
            "rows": [list(r) for r in rows[:max_rows]],
            "row_count": min(len(rows), max_rows),
            "truncated": len(rows) > max_rows,
        }

    # ---------- snapshots ----------
    def _snapshot(self, principal: Principal, today: date) -> bytes:
        """The principal's database as of ``today``: kept per access scope and day, rebuilt when the day changes."""
        key = (principal.scope_key, today)
        with self._lock:
            data = self._snapshots.get(key)
            if data is None:
                for other_day in [k for k in self._snapshots if k[1] != today]:
                    del self._snapshots[other_day]
                data = self._snapshots[key] = self._build_snapshot(principal, today)
            return data

    def _build_snapshot(self, principal: Principal, today: date) -> bytes:
        visible = {cid for cid, r in self._cases.items() if principal.sees_group(r["access_group"])}
        conn = sqlite3.connect(":memory:")
        try:
            for name, table in self.tables.items():
                if name in DOCUMENT_TABLES and not principal.sees_documents:
                    continue  # object-level security: the table does not exist for this role
                rows = self._visible_rows(name, table, principal, visible)
                if name == "fact_case":
                    rows = self._aged(table.columns, rows, today)
                cols = ", ".join(f'"{c}" {t}' for c, t in zip(table.columns, table.types))
                conn.execute(f'CREATE TABLE "{name}" ({cols})')
                conn.executemany(f'INSERT INTO "{name}" VALUES ({", ".join("?" * len(table.columns))})', rows)
            conn.commit()
            return conn.serialize()
        finally:
            conn.close()

    def _aged(self, cols: list[str], rows: list[tuple], today: date) -> list[tuple]:
        """Open cases with days_open counted up to ``today`` (the stored figure is as of the day the row was written)."""
        at, opened, status = cols.index("days_open"), cols.index("opened_date"), cols.index("status")
        return [r[:at] + (self._days_open(r[opened], None, "Open", today),) + r[at + 1:] if r[status] == "Open" else r
                for r in rows]

    def _visible_rows(self, name: str, table: Table, principal: Principal, visible: set[str]) -> list[tuple]:
        cols = table.columns
        if name == "fact_case":
            i = cols.index("access_group")
            return [r for r in table.rows if principal.sees_group(r[i])]
        if name in CASE_CHILD_TABLES or name in RECORD_TABLES:
            i = cols.index("case_id")
            rows = [r for r in table.rows if r[i] in visible]
            if name == "case_audit" and not principal.sees_documents:  # entries about evidence are about documents
                ref = cols.index("ref_type")
                rows = [r for r in rows if r[ref] != "evidence"]
            return rows
        if name in COUNTRY_TABLES:
            i = cols.index("country")
            return [r for r in table.rows if principal.sees_country(r[i])]
        if name == "dim_infringer":
            return self._infringer_rows(table, visible)
        return list(table.rows)

    def _infringer_rows(self, table: Table, visible: set[str]) -> list[tuple]:
        """Infringers with at least one visible case; counts recomputed over the visible cases only."""
        counts: Counter[str] = Counter()
        first: dict[str, str] = {}
        for cid in visible:
            c = self._cases[cid]
            counts[c["infringer_id"]] += 1
            first[c["infringer_id"]] = min(first.get(c["infringer_id"], c["opened_date"]), c["opened_date"])
        idx = {c: table.columns.index(c) for c in ("infringer_id", "case_count", "repeat_offender", "first_seen")}
        out = []
        for row in table.rows:
            inf = row[idx["infringer_id"]]
            if inf not in counts:
                continue
            row = list(row)
            row[idx["case_count"]] = counts[inf]
            row[idx["repeat_offender"]] = int(counts[inf] >= 2)
            row[idx["first_seen"]] = first[inf]
            out.append(tuple(row))
        return out
