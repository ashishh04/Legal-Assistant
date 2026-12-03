/* Charts drawn to the dataviz specs: thin marks (<= 24px), 4px rounded data-ends square at the baseline,
   solid hairline grid, 2px surface gaps between touching marks, selective direct labels, a legend for >= 2 series,
   per-mark hover/focus tooltips (values lead, labels follow), and a table view for every chart. */
import clsx from "clsx";
import { useRef, useState, type KeyboardEvent, type ReactNode, type SyntheticEvent } from "react";
import { ChartColumnBig, Table2 } from "lucide-react";
import { fmtInt } from "../lib/format";
import { useWidth } from "../lib/hooks";
import type { LabelValue, Stack } from "../types";
import { Pagination, usePagination } from "./Pagination";
import { Card } from "./ui";

// ---------- chart card with the table-view twin ----------
export interface Column<T> { key: string; label: string; render: (row: T) => ReactNode; align?: "left" | "right" }

export function ChartCard<T>({ title, subtitle, children, rows, columns, className, dim }:
  { title: string; subtitle?: string; children: ReactNode; rows: T[]; columns: Column<T>[]; className?: string; dim?: boolean }) {
  const [view, setView] = useState<"chart" | "table">("chart");
  return (
    <Card className={clsx("flex min-w-0 flex-col p-5", className)}>
      <div className="mb-4 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="font-display text-[20px] font-semibold leading-tight text-heading">{title}</h3>
          {subtitle && <p className="mt-0.5 text-[12.5px] text-muted">{subtitle}</p>}
        </div>
        <div className="flex shrink-0 rounded-lg border border-line bg-surface-2 p-0.5" role="group" aria-label={`${title}: view`}>
          {(["chart", "table"] as const).map((v) => {
            const IconCmp = v === "chart" ? ChartColumnBig : Table2;
            return (
              <button key={v} type="button" aria-pressed={view === v} aria-label={v === "chart" ? "Chart view" : "Table view"}
                onClick={() => setView(v)}
                className={clsx("grid size-7 place-items-center rounded-md transition",
                  view === v ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink")}>
                <IconCmp size={15} strokeWidth={1.8} />
              </button>
            );
          })}
        </div>
      </div>
      <div className={clsx("min-w-0 flex-1 transition-opacity", dim && "opacity-50")}>
        {view === "chart" ? children : <DataTable rows={rows} columns={columns} />}
      </div>
    </Card>
  );
}

export function DataTable<T>({ rows, columns }: { rows: T[]; columns: Column<T>[] }) {
  const pager = usePagination(rows, 8, rows.length);
  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line text-left text-muted">
              {columns.map((c) => <th key={c.key} className={clsx("py-2 pe-3 font-medium", c.align === "right" && "text-right")}>{c.label}</th>)}
            </tr>
          </thead>
          <tbody>
            {pager.slice.map((r, i) => (
              <tr key={i} className="border-b border-line last:border-0">
                {columns.map((c) => <td key={c.key} className={clsx("py-2 pe-3 text-ink", c.align === "right" && "tabular text-right")}>{c.render(r)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pagination state={pager} noun="rows" compact />
    </div>
  );
}

// ---------- tooltip ----------
interface TipRow { color?: string; label: string; value: string }
interface Tip { x: number; y: number; title?: string; rows: TipRow[] }

function Tooltip({ tip }: { tip: Tip | null }) {
  if (!tip) return null;
  return (
    <div role="tooltip" className="pointer-events-none absolute z-20 min-w-36 -translate-x-1/2 -translate-y-full rounded-lg border border-line bg-surface px-3 py-2 text-[12.5px] shadow-pop"
      style={{ left: tip.x, top: tip.y - 10 }}>
      {tip.title && <div className="mb-1 text-muted">{tip.title}</div>}
      {tip.rows.map((r) => (
        <div key={r.label} className="flex items-center gap-2 py-0.5">
          {r.color && <span className="h-0.5 w-3 rounded-full" style={{ background: r.color }} aria-hidden />}
          <span className="font-semibold text-ink">{r.value}</span>
          <span className="text-ink-2">{r.label}</span>
        </div>
      ))}
    </div>
  );
}

// ---------- legend (rect swatches mirror bar marks) ----------
export function Legend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1.5 text-[12.5px] text-ink-2">
      {items.map((it) => (
        <li key={it.label} className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-[3px]" style={{ background: it.color }} aria-hidden />
          {it.label}
        </li>
      ))}
    </ul>
  );
}

// ---------- ranked horizontal bars (one series, one hue, values at the tips) ----------
export function BarList({ data, format = (v) => String(v), color = "var(--bar)", max, total, onSelect, unit, stacked }:
  { data: { label: string; value: number; hint?: string }[]; format?: (v: number) => string; color?: string; max?: number;
    total?: number; onSelect?: (label: string) => void; unit?: string; stacked?: boolean }) {
  const top = max ?? Math.max(1, ...data.map((d) => d.value));
  if (stacked) {
    // Narrow cards: the name sits above its bar, so long names are never truncated to a stub.
    return (
      <ul className="flex flex-col gap-3.5">
        {data.map((d) => (
          <li key={d.label} tabIndex={0} aria-label={`${d.label}: ${format(d.value)}${d.hint ? `, ${d.hint}` : ""}`}
            className="group rounded-md outline-offset-4">
            <div className="flex items-baseline justify-between gap-3">
              <span className="min-w-0 truncate text-[13px] font-medium text-ink" title={d.label}>{d.label}</span>
              <span className="tabular shrink-0 text-[12.5px] font-medium text-ink">{format(d.value)}</span>
            </div>
            {d.hint && <div className="truncate text-[11.5px] text-muted" title={d.hint}>{d.hint}</div>}
            <div className="mt-1.5 border-s border-[var(--viz-axis)]">
              <div className="h-2 rounded-e-[4px] transition-[filter] group-hover:brightness-110"
                style={{ width: `${Math.max(d.value > 0 ? 1 : 0, (d.value / top) * 100)}%`, background: color }} />
            </div>
          </li>
        ))}
      </ul>
    );
  }
  return (
    <ul className="flex flex-col gap-2.5">
      {data.map((d) => {
        const share = total ? ` · ${Math.round((d.value / total) * 100)}% of ${unit ?? "total"}` : "";
        const Row = onSelect ? "button" : "div";
        return (
          <li key={d.label}>
            <Row
              {...(onSelect ? { type: "button" as const, onClick: () => onSelect(d.label) } : { tabIndex: 0 })}
              aria-label={`${d.label}: ${format(d.value)}${share}`}
              title={`${d.label}: ${format(d.value)}${share}${d.hint ? ` · ${d.hint}` : ""}`}
              className="group grid w-full grid-cols-[minmax(84px,34%)_1fr] items-center gap-3 rounded-md text-left outline-offset-4">
              <span className="truncate text-[13px] text-ink-2 group-hover:text-ink">{d.label}</span>
              <span className="flex min-w-0 items-center gap-2 border-s border-[var(--viz-axis)]">
                <span className="h-2 rounded-e-[3px] transition-[filter] group-hover:brightness-110"
                  style={{ width: `${Math.max(d.value > 0 ? 0.8 : 0, (d.value / top) * 82)}%`, background: color }} />
                <span className="tabular shrink-0 text-[12.5px] font-medium text-ink">{format(d.value)}</span>
              </span>
            </Row>
          </li>
        );
      })}
    </ul>
  );
}

// ---------- grouped columns (categorical series, one axis) ----------
function niceStep(max: number, ticks = 4) {
  const raw = max / ticks;
  const mag = 10 ** Math.floor(Math.log10(raw || 1));
  const norm = raw / mag;
  return (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10) * mag;
}

/** Category labels under columns: one line when they fit the column, else two (split at the last space); the label
 *  width (11.5px text) also sets how many columns may share one label. */
function axisLabels(labels: string[], band: number) {
  const width = (s: string) => s.length * 6.4 + 10;
  const longest = Math.max(0, ...labels.map(width));
  const wrap = longest > band && labels.every((l) => l.includes(" "));
  const lineW = wrap ? Math.max(0, ...labels.flatMap((l) => {
    const cut = l.lastIndexOf(" ");
    return [width(l.slice(0, cut)), width(l.slice(cut + 1))];
  })) : longest;
  return { wrap, every: Math.max(1, Math.ceil(lineW / Math.max(1, band))), bottom: wrap ? 40 : 26 };
}

function AxisLabel({ text, x, y, wrap }: { text: string; x: number; y: number; wrap: boolean }) {
  if (!wrap) return <text x={x} y={y} textAnchor="middle" fontSize={11.5} fill="var(--ink-2)">{text}</text>;
  const cut = text.lastIndexOf(" ");
  return (
    <text x={x} y={y - 13} textAnchor="middle" fontSize={11.5} fill="var(--ink-2)">
      <tspan x={x}>{text.slice(0, cut)}</tspan>
      <tspan x={x} dy="1.15em">{text.slice(cut + 1)}</tspan>
    </text>
  );
}

function roundedTop(x: number, y: number, w: number, h: number, r: number) {
  const rr = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`;
}

export function GroupedColumns<T extends object>({ data, xKey, series, format, height = 220, xFormat = String }:
  { data: T[]; xKey: keyof T & string; series: { key: keyof T & string; label: string; color: string }[];
    format: (v: number) => string; height?: number; xFormat?: (label: string) => string }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<Tip | null>(null);
  const [active, setActive] = useState<number | null>(null);
  const plotW = Math.max(0, width - 52 - 8);
  const axis = axisLabels(data.map((d) => xFormat(String(d[xKey]))), data.length ? plotW / data.length : plotW);
  const m = { top: 12, right: 8, bottom: axis.bottom, left: 52 };
  const plotH = height - m.top - m.bottom;
  const maxV = Math.max(1, ...data.flatMap((d) => series.map((s) => Number(d[s.key]) || 0)));
  const step = niceStep(maxV);
  const top = Math.ceil(maxV / step) * step;
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);
  const band = data.length ? plotW / data.length : 0;
  const gap = 2;
  const barW = Math.max(4, Math.min(24, (band * 0.62 - gap * (series.length - 1)) / series.length));
  const groupW = barW * series.length + gap * (series.length - 1);
  const y = (v: number) => m.top + plotH - (v / top) * plotH;

  const show = (i: number, cx: number) => {
    setActive(i);
    setTip({ x: cx, y: m.top + 4, title: xFormat(String(data[i][xKey])),
      rows: series.map((s) => ({ color: s.color, label: s.label, value: format(Number(data[i][s.key]) || 0) })) });
  };
  const hide = () => { setActive(null); setTip(null); };

  return (
    <div className="flex flex-col gap-3">
      {series.length > 1 && <Legend items={series.map((s) => ({ label: s.label, color: s.color }))} />}
      <div ref={ref} className="relative" style={{ height }}>
        {width > 0 && (
          <svg width={width} height={height} role="img" aria-label={`Grouped columns by ${xKey}`} className="block overflow-visible">
            {ticks.map((t) => (
              <g key={t}>
                <line x1={m.left} x2={width - m.right} y1={y(t)} y2={y(t)} stroke={t === 0 ? "var(--viz-axis)" : "var(--viz-grid)"} strokeWidth={1} shapeRendering="crispEdges" />
                <text x={m.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="tabular" fontSize={11} fill="var(--muted)">{format(t)}</text>
              </g>
            ))}
            {data.map((d, i) => {
              const gx = m.left + band * i + (band - groupW) / 2;
              const cx = m.left + band * i + band / 2;
              return (
                <g key={String(d[xKey])} opacity={active === null || active === i ? 1 : 0.55} style={{ transition: "opacity .15s" }}>
                  {series.map((s, j) => {
                    const v = Number(d[s.key]) || 0;
                    const h = Math.max(0, y(0) - y(v));
                    return <path key={s.key} d={roundedTop(gx + j * (barW + gap), y(v), barW, h, 4)} fill={s.color} />;
                  })}
                  {(i === data.length - 1 || (i % axis.every === 0 && data.length - 1 - i >= axis.every)) && (
                    <AxisLabel text={xFormat(String(d[xKey]))} x={cx} y={height - 8} wrap={axis.wrap} />
                  )}
                  <rect x={m.left + band * i} y={m.top} width={band} height={plotH} fill="transparent" tabIndex={0}
                    aria-label={`${d[xKey]}: ${series.map((s) => `${s.label} ${format(Number(d[s.key]) || 0)}`).join(", ")}`}
                    onPointerMove={() => show(i, cx)} onPointerLeave={hide} onFocus={() => show(i, cx)} onBlur={hide}
                    style={{ outline: "none", cursor: "default" }} />
                </g>
              );
            })}
          </svg>
        )}
        <Tooltip tip={tip} />
      </div>
    </div>
  );
}

// ---------- thin segmented bar + the figures beside it (one whole, read with its numbers) ----------
export function SplitList({ data, colors, unit = "cases" }:
  { data: { label: string; value: number }[]; colors: Record<string, string>; unit?: string }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<Tip | null>(null);
  const total = data.reduce((s, d) => s + d.value, 0);
  const parts = data.filter((d) => d.value > 0);
  const usable = Math.max(0, width - 2 * (parts.length - 1));
  const pct = (v: number) => (total ? `${Math.round((v / total) * 100)}%` : "–");
  let offset = 0;
  return (
    <div className="flex flex-col gap-3">
      <div ref={ref} className="relative">
        <div className="flex h-2 gap-[2px] overflow-hidden rounded-full" role="img"
          aria-label={`Split of ${total} ${unit}: ${parts.map((p) => `${p.label} ${p.value} (${pct(p.value)})`).join(", ")}`}>
          {parts.map((p) => {
            const w = total ? (usable * p.value) / total : 0;
            const center = offset + w / 2;
            offset += w + 2;
            const show = () => setTip({ x: center, y: -4, rows: [{ color: colors[p.label], label: `${p.label} · ${pct(p.value)}`, value: `${p.value} ${unit}` }] });
            return (
              <div key={p.label} tabIndex={0} aria-label={`${p.label}: ${p.value} ${unit}, ${pct(p.value)}`}
                onPointerMove={show} onPointerLeave={() => setTip(null)} onFocus={show} onBlur={() => setTip(null)}
                className="h-full outline-offset-2 transition-[filter] hover:brightness-110"
                style={{ flexGrow: p.value, flexBasis: 0, background: colors[p.label] }} />
            );
          })}
        </div>
        <Tooltip tip={tip} />
      </div>
      <ul className="divide-y divide-line">
        {data.map((d) => (
          <li key={d.label} className="flex items-center gap-2.5 py-2 text-[13px]">
            <span className="size-2.5 shrink-0 rounded-[3px]" style={{ background: colors[d.label] }} aria-hidden />
            <span className="min-w-0 flex-1 truncate text-ink-2">{d.label}</span>
            <span className="tabular font-medium text-ink">{d.value}</span>
            <span className="tabular w-10 text-right text-muted">{pct(d.value)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---------- sparkline (12 periods; de-emphasis grey, the current period in the accent) ----------
export function Sparkline({ data, label, formatPeriod }:
  { data: { period: string; value: number }[]; label: string; formatPeriod: (p: string) => string }) {
  const max = Math.max(1, ...data.map((d) => d.value));
  return (
    <div>
      <div className="flex h-12 items-end gap-[3px]" role="img"
        aria-label={`${label}: ${data.map((d) => `${formatPeriod(d.period)} ${d.value}`).join(", ")}`}>
        {data.map((d, i) => {
          const current = i === data.length - 1;
          return (
            <span key={d.period} title={`${formatPeriod(d.period)}: ${d.value}${current ? " (so far)" : ""}`}
              className="flex-1 rounded-t-[2px]"
              style={{
                height: d.value ? `${Math.max(10, (d.value / max) * 100)}%` : "2px",
                background: current ? "var(--series-1)" : d.value ? "var(--viz-axis)" : "var(--viz-grid)",
              }} />
          );
        })}
      </div>
      <div className="mt-1.5 flex justify-between text-[11px] text-muted">
        <span>{formatPeriod(data[0]?.period ?? "")}</span>
        <span>{formatPeriod(data[data.length - 1]?.period ?? "")}</span>
      </div>
    </div>
  );
}

// ---------- colour by identity, in the brand's theme ----------
/** The eight series colours (index.css: gold, teal, terracotta, slate, rose, violet, olive, plum). */
export const SERIES = Array.from({ length: 8 }, (_, i) => `var(--series-${i + 1})`);
const RAMP = ["var(--ord-1)", "var(--ord-2)", "var(--ord-3)", "var(--ord-4)"];

/** Series in their canonical order, so a stack's neighbours are neighbouring colours (the pairs the palette was checked
 *  for); names the list doesn't know come after, alphabetically. */
export function canonical(series: string[], order: readonly string[] = []): string[] {
  const known = order.filter((s) => series.includes(s));
  return [...known, ...series.filter((s) => !known.includes(s)).sort()];
}

/** Colours that follow the entity: a name's place in the canonical list is its colour, so a filter that removes one
 *  series never repaints the others. Names not in the list take the free colours, in name order. */
export function slotColors(series: string[], order: readonly string[] = []): Record<string, string> {
  const out: Record<string, string> = {};
  const used = new Set<number>();
  order.forEach((name, i) => {
    if (i >= SERIES.length) return;
    used.add(i);
    if (series.includes(name)) out[name] = SERIES[i];
  });
  let slot = 0;
  for (const name of series.filter((s) => !(s in out)).sort()) {
    while (used.has(slot)) slot++;
    out[name] = slot < SERIES.length ? SERIES[slot] : "var(--viz-axis)";
    used.add(slot);
  }
  return out;
}

/** Ordered values (priority, age bands): one gold hue, light to strong, so the order shows in the colour. */
export function rampColors(levels: readonly string[]): Record<string, string> {
  const steps = levels.length <= 2 ? [0, 3] : levels.length === 3 ? [0, 2, 3] : [0, 1, 2, 3];
  return Object.fromEntries(levels.map((s, i) => [s, RAMP[steps[Math.min(i, steps.length - 1)]]]));
}

const withUnit = (text: string, unit?: string) => (unit ? `${text} ${unit}` : text);

// ---------- stacked columns (a whole and its parts, per period or bucket; one axis) ----------
export function StackedColumns({ data, colors, format = fmtInt, height = 230, xFormat = String, unit, partialLast = false,
  label }: {
  data: Stack; colors: Record<string, string>; format?: (v: number) => string; height?: number;
  xFormat?: (label: string) => string; unit?: string; partialLast?: boolean; label: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<Tip | null>(null);
  const [active, setActive] = useState<number | null>(null);
  const plotW = Math.max(0, width - 40 - 8);
  const axis = axisLabels(data.rows.map((r) => xFormat(r.label)), data.rows.length ? plotW / data.rows.length : plotW);
  const m = { top: 12, right: 8, bottom: axis.bottom, left: 40 };
  const plotH = height - m.top - m.bottom;
  const totals = data.rows.map((r) => data.series.reduce((s, k) => s + (r.values[k] || 0), 0));
  const maxV = Math.max(1, ...totals);
  const step = Math.max(1, Math.ceil(niceStep(maxV)));
  const top = Math.ceil(maxV / step) * step;
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);
  const band = data.rows.length ? plotW / data.rows.length : 0;
  const barW = Math.max(4, Math.min(24, band * 0.56));
  const y = (v: number) => m.top + plotH - (v / top) * plotH;

  const show = (i: number, cx: number) => {
    const r = data.rows[i];
    const parts = data.series.filter((s) => (r.values[s] || 0) > 0).reverse();
    setActive(i);
    setTip({
      x: cx, y: m.top + 4,
      title: `${xFormat(r.label)}${partialLast && i === data.rows.length - 1 ? " (so far)" : ""} · ${withUnit(format(totals[i]), unit)}`,
      rows: parts.length ? parts.map((s) => ({ color: colors[s], label: s, value: format(r.values[s]) })) : [{ label: "none", value: "0" }],
    });
  };
  const hide = () => { setActive(null); setTip(null); };

  return (
    <div className="flex flex-col gap-3">
      {data.series.length > 1 && <Legend items={data.series.map((s) => ({ label: s, color: colors[s] }))} />}
      <div ref={ref} className="relative" style={{ height }}>
        {width > 0 && (
          <svg width={width} height={height} role="img" aria-label={label} className="block overflow-visible">
            {ticks.map((t) => (
              <g key={t}>
                <line x1={m.left} x2={width - m.right} y1={y(t)} y2={y(t)} stroke={t === 0 ? "var(--viz-axis)" : "var(--viz-grid)"}
                  strokeWidth={1} shapeRendering="crispEdges" />
                <text x={m.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="tabular" fontSize={11} fill="var(--muted)">{format(t)}</text>
              </g>
            ))}
            {data.rows.map((r, i) => {
              const x = m.left + band * i + (band - barW) / 2;
              const cx = m.left + band * i + band / 2;
              const parts = data.series.filter((s) => (r.values[s] || 0) > 0);
              let acc = 0;
              return (
                <g key={r.label} opacity={active === null || active === i ? 1 : 0.55} style={{ transition: "opacity .15s" }}>
                  {parts.map((s, j) => {
                    const v = r.values[s];
                    const top1 = y(acc + v);
                    const h = Math.max(0, y(acc) - top1 - (j > 0 ? 2 : 0));  // a 2px gap of card between segments
                    acc += v;
                    return j === parts.length - 1
                      ? <path key={s} d={roundedTop(x, top1, barW, h, 4)} fill={colors[s]} />
                      : <rect key={s} x={x} y={top1} width={barW} height={h} fill={colors[s]} />;
                  })}
                  {(i === data.rows.length - 1 || (i % axis.every === 0 && data.rows.length - 1 - i >= axis.every)) && (
                    <AxisLabel text={xFormat(r.label)} x={cx} y={height - 8} wrap={axis.wrap} />
                  )}
                  <rect x={m.left + band * i} y={m.top} width={band} height={plotH} fill="transparent" tabIndex={0}
                    aria-label={`${xFormat(r.label)}: ${withUnit(format(totals[i]), unit)}${data.series.filter((s) => r.values[s] > 0)
                      .map((s) => `, ${s} ${format(r.values[s])}`).join("")}`}
                    onPointerMove={() => show(i, cx)} onPointerLeave={hide} onFocus={() => show(i, cx)} onBlur={hide}
                    style={{ outline: "none", cursor: "default" }} />
                </g>
              );
            })}
          </svg>
        )}
        <Tooltip tip={tip} />
      </div>
    </div>
  );
}

// ---------- stacked bars (one bar per row: its parts in counts, or as shares of 100%) ----------
export function StackedBars({ data, colors, percent = false, format = fmtInt, unit }: {
  data: Stack; colors: Record<string, string>; percent?: boolean; format?: (v: number) => string; unit?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [tip, setTip] = useState<Tip | null>(null);
  const totals = data.rows.map((r) => data.series.reduce((s, k) => s + (r.values[k] || 0), 0));
  const max = Math.max(1, ...totals);
  const share = (v: number, t: number) => (t ? `${Math.round((v / t) * 100)}%` : "–");
  const show = (e: SyntheticEvent<HTMLElement>, title: string, row: TipRow) => {
    const b = box.current?.getBoundingClientRect();
    const r = e.currentTarget.getBoundingClientRect();
    if (b) setTip({ x: r.left - b.left + r.width / 2, y: r.top - b.top, title, rows: [row] });
  };
  return (
    <div className="flex flex-col gap-3">
      {data.series.length > 1 && <Legend items={data.series.map((s) => ({ label: s, color: colors[s] }))} />}
      <div ref={box} className="relative">
        <ul className="flex flex-col gap-3">
          {data.rows.map((r, i) => {
            const t = totals[i];
            const parts = data.series.filter((s) => (r.values[s] || 0) > 0);
            return (
              <li key={r.label} className="grid grid-cols-[minmax(84px,34%)_1fr] items-center gap-3">
                <span className="truncate text-[13px] text-ink-2" title={r.label}>{r.label}</span>
                <span className="flex min-w-0 items-center gap-2 border-s border-[var(--viz-axis)]">
                  <span className="flex h-2.5 min-w-0 gap-[2px]"
                    style={{ width: percent ? "80%" : `${Math.max(t > 0 ? 1 : 0, (t / max) * 80)}%` }}>
                    {parts.map((s, j) => {
                      const v = r.values[s];
                      const row = { color: colors[s], label: `${s} · ${share(v, t)}`, value: withUnit(format(v), unit) };
                      return (
                        <span key={s} tabIndex={0} aria-label={`${r.label}, ${s}: ${withUnit(format(v), unit)}, ${share(v, t)}`}
                          onPointerEnter={(e) => show(e, r.label, row)} onPointerLeave={() => setTip(null)}
                          onFocus={(e) => show(e, r.label, row)} onBlur={() => setTip(null)}
                          className={clsx("h-full outline-offset-2 transition-[filter] hover:brightness-110", j === parts.length - 1 && "rounded-e-[3px]")}
                          style={{ flexGrow: v, flexBasis: 0, background: colors[s] }} />
                      );
                    })}
                  </span>
                  <span className="tabular shrink-0 text-[12.5px] font-medium text-ink" title={withUnit(format(t), unit)}>{format(t)}</span>
                </span>
              </li>
            );
          })}
        </ul>
        <Tooltip tip={tip} />
      </div>
    </div>
  );
}

// ---------- line (one measure over time; 2px line, the current period dashed "so far") ----------
export function LineChart({ data, format = fmtInt, height = 230, xFormat = String, color = "var(--bar)", label, seriesLabel }: {
  data: (LabelValue & { partial?: boolean })[]; format?: (v: number) => string; height?: number;
  xFormat?: (label: string) => string; color?: string; label: string; seriesLabel: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const m = { top: 14, right: 14, bottom: 26, left: 48 };
  const plotW = Math.max(0, width - m.left - m.right);
  const plotH = height - m.top - m.bottom;
  const maxV = Math.max(1, ...data.map((d) => d.value));
  const step = niceStep(maxV);
  const top = Math.ceil(maxV / step) * step;
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);
  const x = (i: number) => m.left + (data.length <= 1 ? plotW / 2 : (i / (data.length - 1)) * plotW);
  const y = (v: number) => m.top + plotH - (v / top) * plotH;
  const firstPartial = data.findIndex((d) => d.partial);
  const solidEnd = firstPartial === -1 ? data.length - 1 : Math.max(0, firstPartial - 1);
  const path = (from: number, to: number) => data.slice(from, to + 1).map((d, k) => `${k ? "L" : "M"}${x(from + k)},${y(d.value)}`).join("");
  const every = Math.max(1, Math.ceil((data.length * 52) / Math.max(1, plotW)));
  const pick = (clientX: number, el: Element) => {
    const left = el.getBoundingClientRect().left;
    const i = Math.round(((clientX - left - m.left) / Math.max(1, plotW)) * (data.length - 1));
    setHover(Math.max(0, Math.min(data.length - 1, i)));
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    setHover((h) => Math.max(0, Math.min(data.length - 1, (h ?? data.length - 1) + (e.key === "ArrowRight" ? 1 : -1))));
  };
  const h = hover === null ? null : data[hover];
  return (
    <div ref={ref} className="relative" style={{ height }}>
      {width > 0 && data.length > 0 && (
        <svg width={width} height={height} role="img" aria-label={label} className="block overflow-visible">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={m.left} x2={width - m.right} y1={y(t)} y2={y(t)} stroke={t === 0 ? "var(--viz-axis)" : "var(--viz-grid)"}
                strokeWidth={1} shapeRendering="crispEdges" />
              <text x={m.left - 8} y={y(t)} dy="0.32em" textAnchor="end" className="tabular" fontSize={11} fill="var(--muted)">{format(t)}</text>
            </g>
          ))}
          {data.map((d, i) => (i === data.length - 1 || (i % every === 0 && data.length - 1 - i >= every)) && (
            <text key={d.label} x={x(i)} y={height - 8} textAnchor="middle" fontSize={11.5} fill="var(--ink-2)">{xFormat(d.label)}</text>
          ))}
          <path d={path(0, solidEnd)} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          {firstPartial > 0 && (
            <path d={path(solidEnd, data.length - 1)} fill="none" stroke={color} strokeWidth={2} strokeDasharray="4 4" strokeLinecap="round" />
          )}
          {h && hover !== null && (
            <g>
              <line x1={x(hover)} x2={x(hover)} y1={m.top} y2={m.top + plotH} stroke="var(--viz-axis)" strokeWidth={1} shapeRendering="crispEdges" />
              <circle cx={x(hover)} cy={y(h.value)} r={4.5} fill={color} stroke="var(--viz-surface)" strokeWidth={2} />
            </g>
          )}
          <rect x={m.left} y={m.top} width={plotW} height={plotH} fill="transparent" tabIndex={0}
            aria-label={`${label}. Use the arrow keys to read each point.`}
            onPointerMove={(e) => pick(e.clientX, e.currentTarget.ownerSVGElement ?? e.currentTarget)} onPointerLeave={() => setHover(null)}
            onFocus={() => setHover(data.length - 1)} onBlur={() => setHover(null)} onKeyDown={onKey}
            style={{ outline: "none", cursor: "crosshair" }} />
        </svg>
      )}
      <Tooltip tip={h && hover !== null ? {
        x: x(hover), y: y(h.value) - 6, title: `${xFormat(h.label)}${h.partial ? " (so far)" : ""}`,
        rows: [{ color, label: seriesLabel, value: format(h.value) }],
      } : null} />
    </div>
  );
}

// ---------- matrix (two categories; how many in each cell, in one gold hue) ----------
export function Heatmap({ data, corner, format = fmtInt, unit }: {
  data: Stack; corner: string; format?: (v: number) => string; unit?: string;
}) {
  const max = Math.max(1, ...data.rows.flatMap((r) => data.series.map((s) => r.values[s] || 0)));
  const level = (v: number) => (v <= 0 ? 0 : Math.min(6, 1 + Math.floor((v / max) * 6 - 1e-9)));
  return (
    <div className="flex flex-col gap-3">
      <div className="overflow-x-auto">
        <table className="w-full border-separate border-spacing-[3px] text-[12.5px]">
          <thead>
            <tr>
              <th scope="col" className="pb-1 pe-2 text-left align-bottom text-[11px] font-semibold uppercase tracking-[0.1em] text-muted">{corner}</th>
              {data.series.map((s) => (
                <th key={s} scope="col" className="min-w-[52px] max-w-[96px] px-1 pb-1 align-bottom text-[11.5px] font-medium leading-tight text-ink-2">{s}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.rows.map((r) => (
              <tr key={r.label}>
                <th scope="row" className="whitespace-nowrap pe-3 text-left text-[13px] font-normal text-ink-2">{r.label}</th>
                {data.series.map((s) => {
                  const v = r.values[s] || 0;
                  const n = level(v);
                  return (
                    <td key={s} title={`${r.label} · ${s}: ${withUnit(format(v), unit)}`}
                      className="tabular h-9 rounded-[4px] text-center font-semibold"
                      style={n ? { background: `var(--heat-${n})`, color: n >= 5 ? "var(--heat-ink-strong)" : "var(--heat-ink)" }
                        : { color: "var(--muted)", boxShadow: "inset 0 0 0 1px var(--viz-grid)" }}>
                      {v ? format(v) : "–"}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex items-center gap-1.5 text-[11.5px] text-muted" aria-hidden>
        <span className="me-1">Fewer</span>
        {[1, 2, 3, 4, 5, 6].map((n) => <span key={n} className="h-2.5 w-5 rounded-[3px]" style={{ background: `var(--heat-${n})` }} />)}
        <span className="ms-1">More</span>
      </div>
    </div>
  );
}
