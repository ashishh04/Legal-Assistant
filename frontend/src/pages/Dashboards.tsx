/* The dashboards, drawn here from the live case data: D1-D4 of the data pack's Dashboard_Specs and the case dashboard
   (DS-1). The server computes every figure from the signed-in user's own rows (their role's cases, with every change
   made in Ferrero, counted to today); this page asks again every 30 seconds, when the window comes back and after any
   change made here, so the numbers stay current. No dashboard server is involved. */
import clsx from "clsx";
import type { ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowUpRight, CalendarClock, CircleAlert, FileText, LoaderCircle, RefreshCw, Sparkles, X } from "lucide-react";
import { api } from "../api";
import {
  BarList, ChartCard, DataTable, GroupedColumns, Heatmap, LineChart, SERIES, SplitList, StackedBars, StackedColumns,
  canonical, rampColors, slotColors, type Column,
} from "../components/charts";
import { Button, Callout, Card, Chip, Outcome, PageHeader, Select, StatStrip, StatTile, Tabs, buttonCls } from "../components/ui";
import { fmtAED, fmtCompact, fmtDate, fmtInt, fmtPct } from "../lib/format";
import { useLive } from "../lib/hooks";
import { useSession } from "../session";
import type {
  BoardFilters, BoardId, BoardOptions, CaseBoard, D1Board, D2Board, D3Board, D4Board, ExceptionRow, Kpi, LabelValue,
  DueRow, LeagueRow, Stack,
} from "../types";

const BOARDS: { id: BoardId; tab: string }[] = [
  { id: "D1", tab: "Case overview" },
  { id: "D2", tab: "Leadership" },
  { id: "D3", tab: "Intake and triage" },
  { id: "D4", tab: "Infringers and outcomes" },
];

// A category's place in its list is its colour everywhere (charts, legends, the outcome dots in tables).
const SOURCES = ["Infringement mailbox", "Brand protection vendor", "App store monitoring", "Intake form", "Distributor report",
  "Customs notification"];
const CHANNELS = ["Online marketplace", "Physical store", "Social media", "Website / domain", "Wholesale market", "Mobile app",
  "Customs"];
const OUTCOMES = ["Won", "Partially won", "Settled", "Takedown achieved", "Lost", "Withdrawn"];
const SPEND = ["Counsel fees", "Court fees", "Investigation", "Translation", "Expert fees", "Customs handling"];
const APP_STATUS = ["Detected", "Reported to store", "Takedown requested", "Removed", "Re-listed", "Rejected by store"];
const MARKS = ["VELORA", "CRISPINO", "DOLCETTA", "MINTIQ", "PICCOLINI", "AURELIA"];
const PRIORITY = ["Low", "Medium", "High"];
const DOC_STATUS = ["Indexed", "Indexed (flagged)", "Pending", "Skipped", "Not synced yet"];

const monthShort = (m: string) => new Date(`${m}-01T00:00:00`).toLocaleDateString("en-GB", { month: "short" });
const monthYear = (m: string) => new Date(`${m}-01T00:00:00`).toLocaleDateString("en-GB", { month: "short", year: "2-digit" });
const sum = (xs: { value: number }[]) => xs.reduce((s, x) => s + x.value, 0);
const days = (n: number | null | undefined) => (n == null ? "–" : `${fmtInt(n)} days`);

function kpiValue(k: Kpi): ReactNode {
  if (k.value == null) return "–";
  const unit = (u: string) => <span className="ms-1 font-sans text-[15px] font-medium text-muted">{u}</span>;
  switch (k.kind) {
    case "aed": return fmtAED(k.value);
    case "pct": return fmtPct(k.value);
    case "days": return <>{fmtInt(k.value)}{unit("days")}</>;
    case "hours": return <>{fmtInt(k.value)}{unit("hours")}</>;
    case "ratio": return k.value.toFixed(2);
    case "decimal": return k.value.toFixed(1);
    default: return fmtInt(k.value);
  }
}

const KPI_COLS: Record<number, string> = { 5: "xl:grid-cols-5", 6: "xl:grid-cols-6", 7: "lg:grid-cols-4 xl:grid-cols-7", 8: "lg:grid-cols-4" };

function KpiStrip({ kpis, dim }: { kpis: Kpi[]; dim?: boolean }) {
  return (
    <StatStrip className={clsx("mb-6 grid-cols-2 sm:grid-cols-3 transition-opacity", KPI_COLS[kpis.length] ?? "xl:grid-cols-6", dim && "opacity-50")}>
      {kpis.map((k) => <StatTile key={k.key} label={k.label} value={kpiValue(k)} sub={k.note ?? undefined} />)}
    </StatStrip>
  );
}

// ---------- table views for the charts ----------
function listColumns(first: string, valueLabel: string, format: (v: number) => string = fmtInt): Column<LabelValue>[] {
  return [
    { key: "label", label: first, render: (r) => r.label },
    { key: "value", label: valueLabel, align: "right", render: (r) => format(r.value) },
  ];
}

type StackRow = Stack["rows"][number];
function stackColumns(s: Stack, first: string, format: (v: number) => string = fmtInt, labelFormat = (l: string) => l): Column<StackRow>[] {
  return [
    { key: "label", label: first, render: (r) => labelFormat(r.label) },
    ...s.series.map((k) => ({ key: k, label: k, align: "right" as const, render: (r: StackRow) => format(r.values[k] || 0) })),
    { key: "total", label: "Total", align: "right", render: (r) => format(s.series.reduce((t, k) => t + (r.values[k] || 0), 0)) },
  ];
}

const ordered = (s: Stack, order: string[]): Stack => ({ ...s, series: canonical(s.series, order) });

function NoData({ children = "Nothing to show for these filters." }: { children?: ReactNode }) {
  return <div className="grid h-40 place-items-center text-[13px] text-muted">{children}</div>;
}

function TableCard({ title, subtitle, children, className }: { title: string; subtitle?: string; children: ReactNode; className?: string }) {
  return (
    <Card className={clsx("min-w-0 p-5", className)}>
      <h3 className="font-display text-[20px] font-semibold leading-tight text-heading">{title}</h3>
      {subtitle && <p className="mb-4 mt-0.5 text-[12.5px] text-muted">{subtitle}</p>}
      {children}
    </Card>
  );
}

function CaseLink({ id, title }: { id: string; title?: string }) {
  return (
    <div className="min-w-0">
      <Link to={`/cases/${encodeURIComponent(id)}`} className="font-semibold text-accent-ink hover:underline">{id}</Link>
      {title && <div className="max-w-[26rem] truncate text-[12.5px] text-ink-2" title={title}>{title}</div>}
    </div>
  );
}

// ---------- the live line in the header ----------
function LiveStatus({ updatedAt, refreshing, failed, onRefresh }:
  { updatedAt: Date | null; refreshing: boolean; failed: boolean; onRefresh: () => void }) {
  const time = updatedAt?.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  return (
    <div className="flex flex-wrap items-center gap-3">
      <span className="inline-flex items-center gap-2 text-[12.5px] text-ink-2" role="status" aria-live="polite">
        <span className="relative flex size-2.5" aria-hidden>
          {!failed && <span className="absolute inline-flex size-full rounded-full bg-good opacity-60 motion-safe:animate-ping" />}
          <span className={clsx("relative inline-flex size-2.5 rounded-full", failed ? "bg-critical" : "bg-good")} />
        </span>
        {failed ? <>Couldn't refresh{time ? `, showing the figures of ${time}` : ""}</>
          : time ? <>Live · updated {time} · every 30 seconds</> : <>Connecting…</>}
      </span>
      <Button size="sm" icon={refreshing ? LoaderCircle : RefreshCw} onClick={onRefresh} disabled={refreshing}
        className={refreshing ? "[&_svg]:animate-spin" : undefined}>
        {refreshing ? "Refreshing" : "Refresh"}
      </Button>
    </div>
  );
}

// ---------- the page ----------
type Tab = BoardId | "case";

export default function Dashboards() {
  const { user } = useSession();
  const [params, setParams] = useSearchParams();
  const caseId = params.get("case")?.toUpperCase() ?? null;
  const d = params.get("d");
  const tab: Tab = (d === "case" || d === "DS-1") && caseId ? "case" : (BOARDS.find((b) => b.id === d?.toUpperCase())?.id ?? "D1");
  const filters = {
    country: params.get("country") ?? "", mark: params.get("mark") ?? "", case_type: params.get("type") ?? "",
    year: params.get("year") ?? "",
  };
  const setTab = (t: Tab) => {
    const next = new URLSearchParams(params);
    next.set("d", t);
    setParams(next, { replace: true });
  };
  if (!user) return null;
  const tabs = [
    ...BOARDS.map((b) => ({ value: b.id as Tab, label: <span><span className="text-muted">{b.id}</span> {b.tab}</span> })),
    ...(caseId ? [{ value: "case" as Tab, label: <span>Case {caseId}</span> }] : []),
  ];
  return (
    <>
      {tab === "case" && caseId
        ? <CaseView caseId={caseId} tabs={<Tabs value={tab} onChange={setTab} tabs={tabs} label="Dashboards" className="mb-6" />} />
        : <BoardView id={tab as BoardId} filters={filters} params={params} setParams={setParams}
            tabs={<Tabs value={tab} onChange={setTab} tabs={tabs} label="Dashboards" className="mb-6" />} />}
    </>
  );
}

type FilterValues = { country: string; mark: string; case_type: string; year: string };

function BoardView({ id, filters, params, setParams, tabs }: {
  id: BoardId; filters: FilterValues; params: URLSearchParams;
  setParams: (p: URLSearchParams, o?: { replace?: boolean }) => void; tabs: ReactNode;
}) {
  const { user } = useSession();
  const wanted = { country: filters.country, mark: filters.mark, case_type: id === "D3" ? "" : filters.case_type, year: filters.year };
  const key = JSON.stringify(wanted);
  const live = useLive(() => api.dashboard(id, wanted), [id, key, user?.user_id]);
  const b = live.data;
  const current = b?.board === id && sameFilters(b.filters, wanted);
  const setFilter = (name: keyof FilterValues, value: string) => {
    const next = new URLSearchParams(params);
    const param = name === "case_type" ? "type" : name;
    if (value) next.set(param, value); else next.delete(param);
    setParams(next, { replace: true });
  };
  const clear = () => {
    const next = new URLSearchParams();
    next.set("d", id);
    setParams(next, { replace: true });
  };
  const header = (
    <PageHeader eyebrow="Live dashboards" title="Dashboards"
      subtitle={b && current ? `${b.title}: ${lower(b.question)}. Counted to ${fmtDate(b.as_of)}.` : "Computed by Ferrero from your case data."}
      actions={<LiveStatus updatedAt={live.updatedAt} refreshing={live.loading && !!b} failed={!!live.error && !!b} onRefresh={live.reload} />} />
  );
  if (!b) {
    return (
      <>
        {header}
        {tabs}
        {live.error ? (
          <Callout tone="critical" icon={CircleAlert} title="The dashboard couldn't be loaded"
            action={<Button size="sm" icon={RefreshCw} onClick={live.reload}>Try again</Button>}>{live.error.message}</Callout>
        ) : (
          <Card className="grid h-[420px] place-items-center">
            <div className="flex items-center gap-2.5 text-[13.5px] text-ink-2" role="status">
              <LoaderCircle size={16} className="animate-spin text-accent" /> Computing the dashboard from your case data…
            </div>
          </Card>
        )}
      </>
    );
  }
  return (
    <>
      {header}
      {tabs}
      <FilterBar board={id} options={b.options} values={wanted} onChange={setFilter} onClear={clear} />
      <div className={clsx("transition-opacity", !current && "opacity-60")} aria-busy={!current}>
        <KpiStrip kpis={b.kpis} />
        {b.board === "D1" && <D1View b={b} />}
        {b.board === "D2" && <D2View b={b} />}
        {b.board === "D3" && <D3View b={b} />}
        {b.board === "D4" && <D4View b={b} />}
      </div>
    </>
  );
}

const lower = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);

function sameFilters(a: BoardFilters, b: FilterValues) {
  return (a.country ?? "") === b.country && (a.mark ?? "") === b.mark && (a.case_type ?? "") === b.case_type
    && String(a.year ?? "") === b.year;
}

function FilterBar({ board, options, values, onChange, onClear }: {
  board: BoardId; options: BoardOptions; values: FilterValues; onChange: (n: keyof FilterValues, v: string) => void; onClear: () => void;
}) {
  const all = { value: "", label: "All" };
  const active = Object.values(values).some(Boolean);
  return (
    <div className="mb-6 flex flex-wrap items-center gap-2" role="group" aria-label="Filters">
      <Select label="Country" value={values.country} onChange={(v) => onChange("country", v)}
        options={[all, ...options.country.map((c) => ({ value: c, label: c }))]} />
      <Select label="Mark" value={values.mark} onChange={(v) => onChange("mark", v)}
        options={[all, ...options.mark.map((m) => ({ value: m.id, label: m.name }))]} />
      {board !== "D3" && (
        <Select label="Case type" value={values.case_type} onChange={(v) => onChange("case_type", v)} className="max-w-[22rem]"
          options={[all, ...options.case_type.map((c) => ({ value: c, label: c }))]} />
      )}
      <Select label={board === "D3" ? "Year received" : "Year opened"} value={values.year} onChange={(v) => onChange("year", v)}
        options={[all, ...options.year.map((y) => ({ value: String(y), label: String(y) }))]} />
      {active && <Button variant="ghost" size="sm" icon={X} onClick={onClear}>Clear filters</Button>}
    </div>
  );
}

// ---------- D1 Legal case overview ----------
function D1View({ b }: { b: D1Board }) {
  const { openAssistant } = useSession();
  const c = b.charts;
  const ageing = ordered(c.ageing, PRIORITY);
  const sources = ordered(c.new_by_month, SOURCES);
  const marks = c.by_mark.map((m) => m.label);
  const upcoming: Column<DueRow>[] = [
    { key: "case", label: "Case", render: (r) => <CaseLink id={r.case_id} title={r.title} /> },
    { key: "court", label: "Court", render: (r) => <span className="text-ink-2">{r.court_name ?? "–"}<span className="block text-[12px] text-muted">{r.country}</span></span> },
    { key: "hearing", label: "Hearing", render: (r) => r.next_hearing_date ? fmtDate(r.next_hearing_date) : <span className="text-muted">–</span> },
    { key: "action", label: "Next action", render: (r) => (
      <div className="min-w-0">
        <div className="max-w-[18rem] truncate" title={r.next_action ?? ""}>{r.next_action ?? "–"}</div>
        {r.next_action_due && (
          <div className="mt-0.5 flex items-center gap-1.5 text-[12px] text-muted">
            due {fmtDate(r.next_action_due)} {r.overdue && <Chip tone="critical" className="px-1.5 py-0 text-[10.5px]">Overdue</Chip>}
          </div>
        )}
      </div>) },
    { key: "counsel", label: "Lead counsel", render: (r) => r.lead_counsel ?? "–" },
    { key: "ask", label: "", render: (r) => (
      <button type="button" onClick={() => openAssistant(r.case_id)} aria-label={`Ask Ferrero about ${r.case_id}`}
        className="inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-[12.5px] font-medium text-accent-ink hover:bg-accent-soft">
        <Sparkles size={14} /> Ask
      </button>) },
  ];
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <ChartCard title="Open cases by stage" subtitle="In the order cases move" rows={c.by_stage} columns={listColumns("Stage", "Open cases")}>
        {c.by_stage.length ? <BarList data={c.by_stage} format={fmtInt} total={sum(c.by_stage)} unit="open cases" /> : <NoData />}
      </ChartCard>
      <ChartCard title="Open cases by country" rows={c.by_country} columns={listColumns("Country", "Open cases")}>
        {c.by_country.length ? <BarList data={c.by_country} format={fmtInt} total={sum(c.by_country)} unit="open cases" /> : <NoData />}
      </ChartCard>
      <ChartCard title="Case ageing" subtitle="Open cases by days open, coloured by priority" rows={ageing.rows} columns={stackColumns(ageing, "Days open")}>
        {ageing.rows.some((r) => Object.values(r.values).some(Boolean))
          ? <StackedColumns data={ageing} colors={rampColors(PRIORITY)} unit="open cases" label="Open cases by days open and priority" />
          : <NoData />}
      </ChartCard>
      <ChartCard title="New cases by month and source" subtitle="The last 12 months" rows={sources.rows}
        columns={stackColumns(sources, "Month", fmtInt, monthYear)}>
        <StackedColumns data={sources} colors={slotColors(sources.series, SOURCES)} xFormat={monthShort} unit="new cases" partialLast
          label="New cases per month by source, last 12 months" />
      </ChartCard>
      <TableCard className="lg:col-span-2" title="Upcoming hearings and due actions"
        subtitle="Open cases with a hearing in the next 30 days, or an action due within 30 days or already overdue, soonest first">
        {c.upcoming.length ? <DataTable rows={c.upcoming} columns={upcoming} /> : <NoData>Nothing due in the next 30 days.</NoData>}
      </TableCard>
      <ChartCard title="Caseload by lead counsel" rows={c.by_counsel} columns={listColumns("Lead counsel", "Open cases")}>
        {c.by_counsel.length ? <BarList data={c.by_counsel} format={fmtInt} stacked /> : <NoData />}
      </ChartCard>
      <ChartCard title="Open cases by mark" rows={c.by_mark} columns={listColumns("Mark", "Open cases")}>
        {c.by_mark.length ? <SplitList data={c.by_mark} colors={slotColors(marks, MARKS)} unit="open cases" /> : <NoData />}
      </ChartCard>
    </div>
  );
}

// ---------- D2 Leadership command view ----------
function D2View({ b }: { b: D2Board }) {
  const c = b.charts;
  const outcomes = ordered(c.outcome_by_country, OUTCOMES);
  const spend = ordered(c.spend_by_firm, SPEND);
  const exceptions: Column<ExceptionRow>[] = [
    { key: "case", label: "Case", render: (r) => <CaseLink id={r.case_id} title={r.title} /> },
    { key: "country", label: "Country", render: (r) => r.country },
    { key: "why", label: "Why it is here", render: (r) => (
      <div className="flex flex-wrap gap-1">
        {r.reasons.map((x) => (
          <Chip key={x} tone={x === "Action overdue" ? "critical" : x === "High risk" ? "warning" : "neutral"} className="px-1.5 py-0 text-[11px]">{x}</Chip>
        ))}
      </div>) },
    { key: "claim", label: "Claim", align: "right", render: (r) => fmtAED(r.claim_amount_aed) },
    { key: "days", label: "Open for", align: "right", render: (r) => days(r.days_open) },
    { key: "counsel", label: "Lead counsel", render: (r) => r.lead_counsel ?? "–" },
  ];
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <ChartCard title="Claimed, awarded and recovered" subtitle="AED, by the year the case was opened" rows={c.money_by_year}
        columns={[{ key: "y", label: "Year", render: (r) => r.label },
          { key: "c", label: "Claimed", align: "right", render: (r) => fmtAED(r.claimed, false) },
          { key: "a", label: "Awarded and settled", align: "right", render: (r) => fmtAED(r.awarded_settled, false) },
          { key: "r", label: "Recovered", align: "right", render: (r) => fmtAED(r.recovered, false) }]}>
        {c.money_by_year.length ? (
          <GroupedColumns data={c.money_by_year} xKey="label" format={fmtCompact}
            series={[{ key: "claimed", label: "Claimed", color: SERIES[0] }, { key: "awarded_settled", label: "Awarded and settled", color: SERIES[1] },
              { key: "recovered", label: "Recovered", color: SERIES[2] }]} />
        ) : <NoData />}
      </ChartCard>
      <ChartCard title="Open cases over time" subtitle="At the end of each month, the last 24 months" rows={c.open_over_time}
        columns={listColumns("Month", "Open cases").map((col) => col.key === "label" ? { ...col, render: (r: LabelValue) => monthYear(r.label) } : col)}>
        <LineChart data={c.open_over_time} xFormat={monthYear} seriesLabel="open cases" label="Open cases at the end of each month" />
      </ChartCard>
      <ChartCard title="How closed cases ended, by country" subtitle="Share of closed cases" rows={outcomes.rows} columns={stackColumns(outcomes, "Country")}>
        {outcomes.rows.length ? <StackedBars data={outcomes} colors={slotColors(outcomes.series, OUTCOMES)} percent unit="cases" /> : <NoData />}
      </ChartCard>
      <ChartCard title="Legal spend by firm and category" subtitle="AED, from the invoices" rows={spend.rows}
        columns={stackColumns(spend, "Firm", (v) => fmtAED(v, false))}>
        {spend.rows.length ? <StackedBars data={spend} colors={slotColors(spend.series, SPEND)} format={fmtCompact} unit="AED" /> : <NoData />}
      </ChartCard>
      <ChartCard title="Win rate by jurisdiction and court" subtitle="Won, partly won, settled or taken down, of the decided cases"
        rows={c.win_rate} columns={[...listColumns("Jurisdiction", "Win rate", (v) => fmtPct(v, 0)),
          { key: "n", label: "Decided", align: "right", render: (r: LabelValue) => fmtInt((r as D2Board["charts"]["win_rate"][number]).decided) }]}>
        {c.win_rate.length
          ? <BarList data={c.win_rate.map((r) => ({ label: r.label, value: r.value, hint: `${r.wins} of ${r.decided} decided` }))}
              format={(v) => fmtPct(v, 0)} max={1} stacked />
          : <NoData />}
      </ChartCard>
      <ChartCard title="Repeat infringers" subtitle="Two or more cases, most first" rows={c.top_infringers}
        columns={[...listColumns("Infringer", "Cases"), { key: "rec", label: "Recovered", align: "right",
          render: (r: LabelValue) => fmtAED((r as D2Board["charts"]["top_infringers"][number]).recovered, false) }]}>
        {c.top_infringers.length
          ? <BarList data={c.top_infringers.map((r) => ({ label: r.label, value: r.value, hint: `${fmtAED(r.recovered)} recovered` }))}
              format={(v) => `${v} cases`} stacked />
          : <NoData>No infringer has more than one case here.</NoData>}
      </ChartCard>
      <TableCard className="lg:col-span-2" title="Exceptions"
        subtitle="Open cases that need a decision: open over a year, an overdue action, high risk, or a claim over AED 1M without a hearing">
        {c.exceptions.length ? <DataTable rows={c.exceptions} columns={exceptions} /> : <NoData>No exceptions.</NoData>}
      </TableCard>
    </div>
  );
}

// ---------- D3 Infringement intake and triage ----------
function D3View({ b }: { b: D3Board }) {
  const c = b.charts;
  const reports = ordered(c.reports_by_month, CHANNELS);
  const apps = ordered(c.apps_by_store, APP_STATUS);
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <ChartCard title="Reports by month and channel" subtitle="Infringement mailbox, the last 12 months" rows={reports.rows}
        columns={stackColumns(reports, "Month", fmtInt, monthYear)}>
        <StackedColumns data={reports} colors={slotColors(reports.series, CHANNELS)} xFormat={monthShort} unit="reports" partialLast
          label="Reports per month by channel, last 12 months" />
      </ChartCard>
      <ChartCard title="Triage outcome" subtitle="Every report, by where triage left it" rows={c.triage_funnel} columns={listColumns("Triage status", "Reports")}>
        {c.triage_funnel.length ? <BarList data={c.triage_funnel} format={fmtInt} total={sum(c.triage_funnel)} unit="reports" /> : <NoData />}
      </ChartCard>
      <ChartCard title="Reports by reporter" rows={c.by_reporter} columns={listColumns("Reporter", "Reports")}>
        {c.by_reporter.length ? <BarList data={c.by_reporter} format={fmtInt} total={sum(c.by_reporter)} unit="reports" /> : <NoData />}
      </ChartCard>
      <ChartCard title="Days to takedown" subtitle="App-store listings removed, by days from the takedown request" rows={c.days_to_takedown}
        columns={listColumns("Days", "Apps removed")}>
        {sum(c.days_to_takedown) ? (
          <GroupedColumns data={c.days_to_takedown} xKey="label" format={fmtInt}
            series={[{ key: "value", label: "Apps removed", color: SERIES[0] }]} />
        ) : <NoData />}
      </ChartCard>
      <ChartCard title="App-store detections by store and status" rows={apps.rows} columns={stackColumns(apps, "Store")}>
        {apps.rows.length ? <StackedBars data={apps} colors={slotColors(apps.series, APP_STATUS)} unit="apps" /> : <NoData />}
      </ChartCard>
      <ChartCard title="Intake forms by team and status" rows={c.forms.rows} columns={stackColumns(c.forms, "Submitting team")}>
        {c.forms.rows.length ? <Heatmap data={c.forms} corner="Team" unit="forms" /> : <NoData />}
      </ChartCard>
      <ChartCard className="lg:col-span-2" title="Reports by country and mark" rows={c.reports_by_country_mark.rows}
        columns={stackColumns(c.reports_by_country_mark, "Country")}>
        {c.reports_by_country_mark.rows.length ? <Heatmap data={c.reports_by_country_mark} corner="Country" unit="reports" /> : <NoData />}
      </ChartCard>
    </div>
  );
}

// ---------- D4 Infringer and enforcement outcomes ----------
function D4View({ b }: { b: D4Board }) {
  const c = b.charts;
  const routes = ordered(c.outcome_by_route, OUTCOMES);
  const league: Column<LeagueRow>[] = [
    { key: "name", label: "Infringer", render: (r) => (
      <div className="min-w-0">
        <div className="max-w-[18rem] truncate font-medium" title={r.name}>{r.name}</div>
        {r.name_ar && <div dir="rtl" lang="ar" className="max-w-[18rem] truncate text-left text-[12.5px] text-muted">{r.name_ar}</div>}
      </div>) },
    { key: "type", label: "Type", render: (r) => r.type ?? "–" },
    { key: "country", label: "Country", render: (r) => r.country ?? "–" },
    { key: "cases", label: "Cases", align: "right", render: (r) => fmtInt(r.cases) },
    { key: "open", label: "Open", align: "right", render: (r) => fmtInt(r.open) },
    { key: "won", label: "Won", align: "right", render: (r) => fmtInt(r.won) },
    { key: "settled", label: "Settled", align: "right", render: (r) => fmtInt(r.settled) },
    { key: "takedowns", label: "Taken down", align: "right", render: (r) => fmtInt(r.takedowns) },
    { key: "lost", label: "Lost", align: "right", render: (r) => fmtInt(r.lost) },
    { key: "recovered", label: "Recovered", align: "right", render: (r) => fmtAED(r.recovered) },
  ];
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <TableCard className="lg:col-span-2" title="Infringer league table" subtitle="Most cases first">
        {c.league.length ? <DataTable rows={c.league} columns={league} /> : <NoData />}
      </TableCard>
      <ChartCard title="Outcome by enforcement route" subtitle="Share of closed cases" rows={routes.rows} columns={stackColumns(routes, "Case type")}>
        {routes.rows.length ? <StackedBars data={routes} colors={slotColors(routes.series, OUTCOMES)} percent unit="cases" /> : <NoData />}
      </ChartCard>
      <ChartCard title="Infringer type and outcome" subtitle="Every case, open ones as Pending" rows={c.type_vs_outcome.rows}
        columns={stackColumns(c.type_vs_outcome, "Infringer type")}>
        {c.type_vs_outcome.rows.length ? <Heatmap data={c.type_vs_outcome} corner="Type" unit="cases" /> : <NoData />}
      </ChartCard>
      <ChartCard title="Time to resolution by country" subtitle="Average days from opening to closing" rows={c.resolution_by_country}
        columns={[...listColumns("Country", "Average days", (v) => fmtInt(v)),
          { key: "n", label: "Closed cases", align: "right", render: (r: LabelValue) => fmtInt((r as D4Board["charts"]["resolution_by_country"][number]).closed) }]}>
        {c.resolution_by_country.length
          ? <BarList data={c.resolution_by_country.map((r) => ({ label: r.label, value: r.value, hint: `${r.closed} closed` }))} format={days} />
          : <NoData />}
      </ChartCard>
      <ChartCard title="Cases by country" subtitle="With the win rate of decided cases" rows={c.by_country}
        columns={[...listColumns("Country", "Cases"), { key: "w", label: "Win rate", align: "right",
          render: (r: LabelValue) => fmtPct((r as D4Board["charts"]["by_country"][number]).win_rate, 0) }]}>
        {c.by_country.length
          ? <BarList data={c.by_country.map((r) => ({ label: r.label, value: r.value, hint: r.win_rate == null ? "none decided" : `${fmtPct(r.win_rate, 0)} won` }))}
              format={fmtInt} stacked />
          : <NoData />}
      </ChartCard>
      <ChartCard className="lg:col-span-2" title="Marks under the most pressure" subtitle="Cases per mark, with the amount claimed"
        rows={c.marks} columns={[...listColumns("Mark", "Cases"), { key: "cl", label: "Claimed", align: "right",
          render: (r: LabelValue) => fmtAED((r as D4Board["charts"]["marks"][number]).claimed, false) }]}>
        {c.marks.length
          ? <BarList data={c.marks.map((r) => ({ label: r.label, value: r.value, hint: `${fmtAED(r.claimed)} claimed` }))}
              format={(v) => `${v} cases`} />
          : <NoData />}
      </ChartCard>
    </div>
  );
}

// ---------- DS-1 the case dashboard ----------
function CaseView({ caseId, tabs }: { caseId: string; tabs: ReactNode }) {
  const { user, openAssistant } = useSession();
  const live = useLive(() => api.caseDashboard(caseId), [caseId, user?.user_id]);
  const b = live.data;
  const header = (
    <PageHeader eyebrow="Live dashboards" title="Dashboards" subtitle={b ? `Case dashboard, counted to ${fmtDate(b.as_of)}.` : "Case dashboard"}
      actions={<LiveStatus updatedAt={live.updatedAt} refreshing={live.loading && !!b} failed={!!live.error && !!b} onRefresh={live.reload} />} />
  );
  if (!b) {
    return (
      <>
        {header}
        {tabs}
        {live.error ? (
          <Callout tone="critical" icon={CircleAlert} title={`Case ${caseId} can't be shown`}>{live.error.message}</Callout>
        ) : (
          <Card className="grid h-[420px] place-items-center">
            <div className="flex items-center gap-2.5 text-[13.5px] text-ink-2" role="status">
              <LoaderCircle size={16} className="animate-spin text-accent" /> Computing the case dashboard…
            </div>
          </Card>
        )}
      </>
    );
  }
  return <CaseBoardView b={b} header={header} tabs={tabs} ask={() => openAssistant(b.case.case_id)} />;
}

function CaseBoardView({ b, header, tabs, ask }: { b: CaseBoard; header: ReactNode; tabs: ReactNode; ask: () => void }) {
  const cs = b.case;
  const c = b.charts;
  const docColors = c.documents ? slotColors(c.documents.by_status.map((s) => s.label), DOC_STATUS) : {};
  return (
    <>
      {header}
      {tabs}
      <Card className="foil-top mb-6 p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2 text-[13px]">
              <span className="font-semibold text-accent-ink">{cs.case_id}</span>
              <span className="text-muted" aria-hidden>·</span>
              <span className="text-ink-2">{cs.case_type}</span>
              <Chip tone={cs.status === "Open" ? "accent" : "neutral"}>{cs.status === "Open" ? cs.stage : "Closed"}</Chip>
              {cs.outcome && cs.outcome !== "Pending" && <Outcome outcome={cs.outcome} />}
            </div>
            <h2 className="font-display mt-2 text-balance text-[30px] font-semibold leading-tight text-heading">{cs.title}</h2>
            <p className="mt-1 text-[13.5px] text-ink-2">
              {[cs.court_name, cs.country, cs.lead_counsel && `lead counsel ${cs.lead_counsel}`, cs.external_firm].filter(Boolean).join(" · ")}
            </p>
            {cs.status === "Open" && cs.next_action && (
              <p className="mt-2 inline-flex items-center gap-1.5 text-[13px] text-ink">
                <CalendarClock size={15} className="text-accent-ink" /> Next: {cs.next_action}
                {cs.next_action_due && <span className="text-muted"> · due {fmtDate(cs.next_action_due)}</span>}
              </p>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            <Link to={`/cases/${encodeURIComponent(cs.case_id)}`} className={buttonCls("secondary")}>
              <ArrowUpRight size={16} /> Open the case
            </Link>
            <Button variant="primary" icon={Sparkles} onClick={ask}>Ask Ferrero about this case</Button>
          </div>
        </div>
      </Card>
      <KpiStrip kpis={b.kpis} />
      <div className="grid gap-5 lg:grid-cols-2">
        <ChartCard title="Money in this case" subtitle="AED" rows={c.money} columns={listColumns("Measure", "AED", (v) => fmtAED(v, false))}>
          <BarList data={c.money} format={(v) => fmtAED(v)} />
        </ChartCard>
        <ChartCard title="Legal spend by category" subtitle="AED, from the invoices" rows={c.spend_by_category}
          columns={listColumns("Category", "AED", (v) => fmtAED(v, false))}>
          {c.spend_by_category.length ? <BarList data={c.spend_by_category} format={(v) => fmtAED(v)} total={sum(c.spend_by_category)} unit="spend" />
            : <NoData>No invoices yet.</NoData>}
        </ChartCard>
        <ChartCard title="Legal spend to date" subtitle="AED, adding up the invoices month by month" rows={c.spend_over_time}
          columns={listColumns("Month", "Spent to date", (v) => fmtAED(v, false)).map((col) => col.key === "label" ? { ...col, render: (r: LabelValue) => monthYear(r.label) } : col)}>
          {c.spend_over_time.length > 1
            ? <LineChart data={c.spend_over_time} format={fmtCompact} xFormat={monthYear} seriesLabel="AED spent to date" label="Legal spend to date" />
            : c.spend_over_time.length === 1 ? <NoData>{fmtAED(c.spend_over_time[0].value)} invoiced in {monthYear(c.spend_over_time[0].label)}.</NoData>
              : <NoData>No invoices yet.</NoData>}
        </ChartCard>
        <ChartCard title="Documents" subtitle={c.documents ? `${c.documents.searchable} of ${c.documents.total} files searchable by Ferrero` : undefined}
          rows={c.documents?.by_status ?? []} columns={listColumns("Search status", "Files")}>
          {c.documents == null ? <NoData><span className="inline-flex items-center gap-1.5"><FileText size={15} /> Documents aren't available to your role.</span></NoData>
            : c.documents.total ? <SplitList data={c.documents.by_status} colors={docColors} unit="files" /> : <NoData>No documents on file.</NoData>}
        </ChartCard>
        <TableCard title="Timeline" subtitle="Every event on the case, newest first">
          {c.timeline.length ? (
            <ol className="flex flex-col gap-2.5">
              {[...c.timeline].reverse().map((e, i) => (
                <li key={`${e.event_date}-${i}`} className="flex items-baseline gap-3 text-[13px]">
                  <span className="tabular w-24 shrink-0 text-muted">{fmtDate(e.event_date)}</span>
                  <span className="min-w-0 flex-1 text-ink">{e.event_type}</span>
                  {!!e.external_fees_aed && <span className="tabular shrink-0 text-ink-2">{fmtAED(e.external_fees_aed)}</span>}
                </li>
              ))}
            </ol>
          ) : <NoData>No events yet.</NoData>}
        </TableCard>
        <TableCard title="Follow-ups" subtitle="Open first">
          {c.follow_ups.length ? (
            <ul className="divide-y divide-line">
              {c.follow_ups.map((f) => (
                <li key={f.follow_up_id} className="flex items-center gap-3 py-2.5 text-[13px]">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium text-ink">{f.title}</span>
                    <span className="text-[12px] text-muted">{f.kind} · {f.owner_name} · due {fmtDate(f.due_date)}</span>
                  </span>
                  <Chip tone={f.status === "Open" ? "accent" : "neutral"}>{f.status}</Chip>
                </li>
              ))}
            </ul>
          ) : <NoData>No follow-ups.</NoData>}
        </TableCard>
        {c.invoices.length > 0 && (
          <TableCard className="lg:col-span-2" title="Invoices">
            <DataTable rows={c.invoices} columns={[
              { key: "d", label: "Date", render: (r) => fmtDate(r.invoice_date) },
              { key: "f", label: "Firm", render: (r) => r.firm },
              { key: "c", label: "Category", render: (r) => r.category },
              { key: "s", label: "Status", render: (r) => r.status },
              { key: "a", label: "Amount", align: "right", render: (r) => fmtAED(r.amount_aed, false) },
            ]} />
          </TableCard>
        )}
      </div>
    </>
  );
}
