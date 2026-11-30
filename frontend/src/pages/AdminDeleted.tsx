import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArchiveRestore, BriefcaseBusiness, CalendarClock, FileImage, Lock, RotateCcw, Scale, Search, UserRound } from "lucide-react";
import { api, recordsChanged } from "../api";
import { Avatar, Button, Card, Chip, EmptyState, PageHeader, SearchField, Tabs, type Icon } from "../components/ui";
import { fmtDateTime } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useToast } from "../lib/toast";
import { useSession } from "../session";
import type { DeletedItems, DeletedKind } from "../types";

type Filter = "all" | DeletedKind | "user";

const KIND_ICON: Record<DeletedKind | "user", Icon> = {
  case: BriefcaseBusiness, evidence: FileImage, follow_up: CalendarClock, comparison: Scale, user: UserRound,
};

interface Row {
  key: string;
  kind: DeletedKind | "user";
  kindLabel: string;
  refId: string;
  title: string;
  context: string;
  caseId: string | null;
  caseDeleted: boolean;
  deletedBy: string;
  deletedAt: string;
  reason: string;
}

/** Everything users deleted, with who, when and why; the administrator brings any of it back. */
export default function AdminDeleted() {
  const { user, reloadUsers } = useSession();
  const toast = useToast();
  const { data, error, reload } = useApi<DeletedItems | null>(
    () => (user?.is_admin ? api.deletedItems() : Promise.resolve(null)), [user?.user_id]);
  const [filter, setFilter] = useState<Filter>("all");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  const rows: Row[] = useMemo(() => {
    if (!data) return [];
    const records: Row[] = data.records.map((r) => ({
      key: `${r.kind}:${r.ref_id}`, kind: r.kind, kindLabel: r.kind_label, refId: r.ref_id, title: r.title,
      context: r.kind === "case" ? r.case_id : `${r.ref_id} · ${r.case_id}`, caseId: r.case_id, caseDeleted: r.case_deleted,
      deletedBy: r.deleted_by, deletedAt: r.deleted_at, reason: r.reason,
    }));
    const users: Row[] = data.users.map((u) => ({
      key: `user:${u.user_id}`, kind: "user", kindLabel: "Account", refId: u.user_id, title: u.full_name,
      context: [u.email, u.entra_group].filter(Boolean).join(" · "), caseId: null, caseDeleted: false,
      deletedBy: u.deleted_by, deletedAt: u.deleted_at, reason: u.reason,
    }));
    return [...records, ...users].sort((a, b) => b.deletedAt.localeCompare(a.deletedAt));
  }, [data]);

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const r of rows) c[r.kind] = (c[r.kind] ?? 0) + 1;
    return c;
  }, [rows]);
  const needle = q.trim().toLowerCase();
  const shown = rows.filter((r) => (filter === "all" || r.kind === filter) &&
    (!needle || [r.title, r.context, r.reason, r.deletedBy].some((v) => v.toLowerCase().includes(needle))));

  if (!user?.is_admin) {
    return (
      <div className="mx-auto max-w-xl pt-6">
        <EmptyState icon={Lock} title="This page is for the platform administrator">
          {user?.acting_by ? "Return to the administrator's own view to review deleted items." : "Ask the administrator to restore something that was deleted."}
        </EmptyState>
      </div>
    );
  }

  const restore = async (r: Row) => {
    setBusy(r.key);
    try {
      await api.restore(r.kind, r.refId);
      if (r.kind === "user") await reloadUsers();
      recordsChanged();
      reload();
      toast("success", `${r.kindLabel} ${r.kind === "user" ? r.title : r.refId} restored.`);
    } catch (e) {
      toast("error", (e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const tabs: { value: Filter; label: string; count?: number | null }[] = [
    { value: "all", label: "All", count: rows.length },
    { value: "case", label: "Cases", count: counts.case ?? 0 },
    { value: "evidence", label: "Evidence", count: counts.evidence ?? 0 },
    { value: "follow_up", label: "Follow-ups", count: counts.follow_up ?? 0 },
    { value: "comparison", label: "Comparisons", count: counts.comparison ?? 0 },
    { value: "user", label: "Accounts", count: counts.user ?? 0 },
  ];

  return (
    <>
      <PageHeader eyebrow="Administration" title="Deleted items"
        subtitle="Nothing in Ferrero is erased. What users delete is hidden everywhere and listed here with who deleted it, when and why; restoring brings it back exactly as it was, and both steps stay in the audit trail." />

      <Tabs value={filter} onChange={setFilter} tabs={tabs} label="Kind of item" className="mb-4 animate-fade-up" />
      <div className="mb-4 flex flex-wrap items-center gap-3 animate-fade-up">
        <SearchField icon={Search} value={q} onChange={setQ} placeholder="Title, case, reason or person" label="Find a deleted item"
          className="flex-1 sm:max-w-[320px]" />
      </div>

      {error && <Card className="mb-4 p-6 text-[14px] text-critical-ink">The deleted items couldn't be loaded. Please try again.</Card>}
      {data && !rows.length ? (
        <EmptyState icon={ArchiveRestore} title="Nothing has been deleted">
          When someone deletes a case, evidence, a follow-up, a trademark comparison or an account, it appears here.
        </EmptyState>
      ) : (
        <Card className="overflow-hidden">
          {!data && !error && <p className="px-6 py-10 text-center text-[13.5px] text-muted">Loading…</p>}
          {data && !shown.length && <p className="px-6 py-10 text-center text-[13.5px] text-muted">No deleted items match.</p>}
          <ul className="divide-y divide-line">
            {shown.map((r) => {
              const KindIcon = KIND_ICON[r.kind];
              return (
                <li key={r.key} className="flex flex-wrap items-start gap-x-4 gap-y-3 px-6 py-4">
                  {r.kind === "user" ? <Avatar name={r.title} size={38} /> : (
                    <span className="grid size-[38px] shrink-0 place-items-center rounded-full border border-line bg-surface-2 text-ink-2">
                      <KindIcon size={17} strokeWidth={1.7} />
                    </span>
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-ink" dir="auto">{r.title}</span>
                      <Chip tone="outline" className="py-px text-[11px]">{r.kindLabel}</Chip>
                      {r.caseDeleted && <Chip tone="warning" className="py-px text-[11px]">Its case is deleted too</Chip>}
                    </div>
                    <div className="mt-0.5 text-[12.5px] text-muted">
                      {r.caseId && !r.caseDeleted && r.kind !== "case" ? <>{r.refId} · <Link to={`/cases/${r.caseId}`} className="underline-offset-2 hover:text-accent-ink hover:underline">{r.caseId}</Link></> : r.context}
                    </div>
                    <p className="mt-2 border-s-2 border-line-strong ps-3 text-[13px] leading-relaxed text-ink-2" dir="auto">“{r.reason}”</p>
                    <div className="mt-1.5 text-[12px] text-muted">Deleted by {r.deletedBy} · {fmtDateTime(r.deletedAt)}</div>
                  </div>
                  <Button icon={RotateCcw} onClick={() => restore(r)} disabled={busy != null} className="shrink-0">
                    {busy === r.key ? "Restoring…" : "Restore"}
                  </Button>
                </li>
              );
            })}
          </ul>
        </Card>
      )}
    </>
  );
}
