import { useMutation, useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type AnalysisEvent, type AnalysisResult, type MemoView } from "../api";
import { CompSurveyPanel, ParcelPanel } from "../components/IntakePanels";
import { formatMetric } from "../lib/format";
import { GEO_LABELS, indexObservations, SNAPSHOT_GEOS } from "../lib/observations";
import { Badge, Meter, Stat } from "../ui";

const MarketSection = lazy(() => import("../sections/MarketSection").then((m) => ({ default: m.MarketSection })));
const RentsSection = lazy(() => import("../sections/RentsSection").then((m) => ({ default: m.RentsSection })));
const SupplySection = lazy(() => import("../sections/SupplySection").then((m) => ({ default: m.SupplySection })));
const RiskSection = lazy(() => import("../sections/RiskSection").then((m) => ({ default: m.RiskSection })));
const CapitalSection = lazy(() => import("../sections/CapitalSection").then((m) => ({ default: m.CapitalSection })));

const SEVERITY_ORDER = ["CRITICAL", "HIGH", "MEDIUM", "INFO"] as const;

const SEVERITY_CARD: Record<string, string> = {
  CRITICAL: "border-l-4 border-red-600 bg-red-50 dark:bg-red-950/40",
  HIGH: "border-l-4 border-amber-500 bg-amber-50 dark:bg-amber-950/40",
  MEDIUM: "border-l-4 border-zinc-400 bg-zinc-50 dark:bg-zinc-800",
  INFO: "border-l-4 border-zinc-200 bg-zinc-50 text-zinc-500 dark:bg-zinc-900",
};

const SEVERITY_BADGE: Record<string, string> = {
  CRITICAL: "bg-red-600 text-white",
  HIGH: "bg-amber-500 text-white",
  MEDIUM: "bg-zinc-500 text-white",
  INFO: "bg-zinc-200 text-zinc-600",
};

const NAV = [
  { id: "section-overview", label: "Overview" },
  { id: "section-market", label: "Market" },
  { id: "section-rents", label: "Rents" },
  { id: "section-supply", label: "Supply" },
  { id: "section-risk", label: "Risk" },
  { id: "section-capital", label: "Capital" },
  { id: "section-data-room", label: "Data room" },
] as const;

function FindingCard({ severity, sentence, ruleCode }: { severity: string; sentence: string; ruleCode: string }) {
  return (
    <li className={`rounded-md px-3 py-2 ${SEVERITY_CARD[severity] ?? SEVERITY_CARD.MEDIUM}`} data-testid={`finding-${severity}`} data-rule={ruleCode}>
      <span className={`mr-2 inline-block rounded px-1.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${SEVERITY_BADGE[severity] ?? SEVERITY_BADGE.MEDIUM}`}>
        {severity}
      </span>
      <span className="text-sm leading-relaxed">{sentence}</span>
    </li>
  );
}

function stageLine(ev: AnalysisEvent): string {
  if (ev.status === "BLOCKED_EXTERNAL") return `${ev.label} — skipped`;
  if (ev.status === "RUNNING") return `${ev.label}…`;
  if (ev.status === "FAILED") return `${ev.label} — failed`;
  return ev.label;
}

function StageList({ events }: { events: AnalysisEvent[] }) {
  return (
    <ol className="space-y-1 text-sm text-zinc-600 dark:text-zinc-400" data-testid="stage-list">
      {events.map((ev, i) => (
        <li key={`${ev.stage}-${i}`}>{stageLine(ev)}</li>
      ))}
    </ol>
  );
}

function snapshotHasValue(row: MemoView["snapshot"][number]): boolean {
  return SNAPSHOT_GEOS.some((geo) => Boolean(row.cells[geo]?.value));
}

function IntakeForm(props: {
  address: string;
  setAddress: (v: string) => void;
  units: string;
  setUnits: (v: string) => void;
  year: string;
  setYear: (v: string) => void;
  price: string;
  setPrice: (v: string) => void;
  occupancy: string;
  setOccupancy: (v: string) => void;
  inPlaceRent: string;
  setInPlaceRent: (v: string) => void;
  onSubmit: () => void;
  busy: boolean;
  compact?: boolean;
}) {
  return (
    <form
      className={`grid gap-3 rounded-xl border border-surface-border bg-surface-card p-5 print:hidden dark:border-zinc-700 dark:bg-zinc-900 ${props.compact ? "lg:grid-cols-6" : ""}`}
      onSubmit={(e) => {
        e.preventDefault();
        props.onSubmit();
      }}
    >
      <label className={`text-sm font-medium ${props.compact ? "lg:col-span-2" : ""}`}>
        Address
        <input data-testid="address" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={props.address} onChange={(e) => props.setAddress(e.target.value)} />
      </label>
      <label className="text-sm font-medium">
        Units
        <input data-testid="units" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={props.units} onChange={(e) => props.setUnits(e.target.value)} />
      </label>
      <label className="text-sm font-medium">
        Year built
        <input data-testid="year-built" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={props.year} onChange={(e) => props.setYear(e.target.value)} />
      </label>
      <label className="text-sm font-medium">
        Asking price
        <input data-testid="asking-price" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={props.price} onChange={(e) => props.setPrice(e.target.value)} />
        <span className="mt-1 block text-xs text-amber-700 dark:text-amber-400" data-testid="asserted-ask-note">
          You told us this, we did not check it.
        </span>
      </label>
      <label className="text-sm font-medium">
        Subject occupancy
        <input data-testid="subject-occupancy" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={props.occupancy} onChange={(e) => props.setOccupancy(e.target.value)} />
        <span className="mt-1 block text-xs text-amber-700 dark:text-amber-400" data-testid="asserted-occupancy-note">
          You told us this, we did not check it.
        </span>
      </label>
      <label className="text-sm font-medium">
        In-place 2BR rent (optional)
        <input data-testid="in-place-rent-2br" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={props.inPlaceRent} onChange={(e) => props.setInPlaceRent(e.target.value)} />
        <span className="mt-1 block text-xs text-amber-700 dark:text-amber-400" data-testid="asserted-rent-note">
          You told us this, we did not check it.
        </span>
      </label>
      <button data-testid="run-analysis" type="submit" className="w-fit self-end rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white dark:bg-zinc-100 dark:text-zinc-900">
        {props.busy ? "Working…" : "Run analysis"}
      </button>
    </form>
  );
}

export default function AnalysisPage() {
  const { id, a, b } = useParams();
  const [address, setAddress] = useState("2877 S Beglis Pkwy, Sulphur, LA 70665");
  const [units, setUnits] = useState("120");
  const [year, setYear] = useState("2006");
  const [price, setPrice] = useState("5000000");
  const [occupancy, setOccupancy] = useState("0.78");
  const [inPlaceRent, setInPlaceRent] = useState("");
  const [analysisId, setAnalysisId] = useState(id ?? "");
  const [events, setEvents] = useState<AnalysisEvent[]>([]);
  const [activeNav, setActiveNav] = useState("section-overview");

  const create = useMutation({
    mutationFn: () =>
      api.createAnalysis({
        address,
        units: units ? Number(units) : undefined,
        year_built: year ? Number(year) : undefined,
        asking_price: price || undefined,
        current_occupancy: occupancy || undefined,
        in_place_rent_2br: inPlaceRent || undefined,
      }),
    onSuccess: (row) => {
      setAnalysisId(row.analysis_id);
      setEvents([]);
    },
  });

  const analysis = useQuery({
    queryKey: ["analysis", analysisId],
    queryFn: () => api.analysis(analysisId),
    enabled: Boolean(analysisId),
    refetchInterval: (q) => {
      const status = q.state.data?.status;
      if (status === "COMPLETE" || status === "FAILED") return false;
      return 400;
    },
  });

  const saved = useQuery({ queryKey: ["analyses"], queryFn: api.analyses });
  const diff = useQuery({
    queryKey: ["diff", a, b],
    queryFn: () => api.analysisDiff(a!, b!),
    enabled: Boolean(a && b),
  });

  useEffect(() => {
    if (!analysisId) return;
    const src = new EventSource(`/v1/analyses/${analysisId}/events`);
    src.onmessage = (ev) => {
      try {
        const row = JSON.parse(ev.data) as AnalysisEvent;
        setEvents((prev) => [...prev, row]);
      } catch {
        /* ignore keepalives */
      }
    };
    src.addEventListener("COMPLETE", () => src.close());
    src.addEventListener("FAILED", () => src.close());
    return () => src.close();
  }, [analysisId]);

  useEffect(() => {
    const nodes = NAV.map((n) => document.getElementById(n.id)).filter(Boolean) as HTMLElement[];
    if (!nodes.length) return;
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => b.intersectionRatio - a.intersectionRatio);
        if (visible[0]?.target?.id) setActiveNav(visible[0].target.id);
      },
      { rootMargin: "-20% 0px -60% 0px", threshold: [0.1, 0.4, 0.7] },
    );
    nodes.forEach((n) => observer.observe(n));
    return () => observer.disconnect();
  }, [analysis.data?.result]);

  const result: AnalysisResult | null = analysis.data?.result ?? null;
  const status = analysis.data?.status;
  const done = status === "COMPLETE" || status === "FAILED";
  const stageEvents = events.length ? events : analysis.data?.events ?? [];
  const observations = result?.observations ?? [];
  const memo = result?.memo;
  const visibleRows = memo?.snapshot.filter(snapshotHasValue) ?? [];
  const obsIndex = useMemo(() => indexObservations(observations), [observations]);
  const underwrite = result?.underwrite ?? null;

  const adapterHealth = useMemo(() => {
    const runs = result?.adapter_runs ?? [];
    const counts = { SUCCESS: 0, PARTIAL: 0, BLOCKED: 0, FAILED: 0, OTHER: 0 };
    for (const run of runs) {
      if (run.status === "SUCCESS") counts.SUCCESS += 1;
      else if (run.status === "PARTIAL") counts.PARTIAL += 1;
      else if (String(run.status).startsWith("BLOCKED")) counts.BLOCKED += 1;
      else if (run.status === "FAILED") counts.FAILED += 1;
      else counts.OTHER += 1;
    }
    return Object.entries(counts)
      .filter(([, n]) => n > 0)
      .map(([name, value]) => ({ name, value }));
  }, [result?.adapter_runs]);

  const busy = create.isPending || Boolean(analysisId && !done && !result);
  const comps = analysis.data?.comps ?? [];
  const surveys = analysis.data?.comp_surveys ?? [];

  return (
    <main className="mx-auto max-w-7xl px-4 py-6">
      <header className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Should you buy this?</h1>
          <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
            Enter the address and the ask. We pull the neighborhood. A buy still needs three documents from the seller.
          </p>
        </div>
      </header>

      <IntakeForm
        address={address}
        setAddress={setAddress}
        units={units}
        setUnits={setUnits}
        year={year}
        setYear={setYear}
        price={price}
        setPrice={setPrice}
        occupancy={occupancy}
        setOccupancy={setOccupancy}
        inPlaceRent={inPlaceRent}
        setInPlaceRent={setInPlaceRent}
        onSubmit={() => create.mutate()}
        busy={busy}
        compact={Boolean(result)}
      />

      {analysisId && !done ? (
        <div className="mt-6 rounded-xl border border-surface-border bg-surface-card p-5 dark:border-zinc-700 dark:bg-zinc-900">
          <p className="mb-2 text-sm font-medium">Pulling neighborhood data</p>
          <StageList events={stageEvents} />
        </div>
      ) : null}

      {result && memo ? (
        <div className="mt-6 lg:grid lg:grid-cols-[240px_minmax(0,1fr)] lg:gap-6">
          <aside className="print-hidden mb-4 space-y-4 lg:sticky lg:top-4 lg:mb-0 lg:self-start" aria-label="Verdict rail">
            <div className="print-stamp print-verdict rounded-xl bg-zinc-900 p-4 text-white dark:bg-zinc-100 dark:text-zinc-900" data-testid="verdict">
              <p className="text-xs font-medium uppercase tracking-wide text-zinc-400 dark:text-zinc-500">Decision</p>
              <p className="mt-2 text-lg font-semibold tracking-tight" data-testid="confidence">
                {memo.headline}
              </p>
              <p className="mt-2 text-sm leading-relaxed text-zinc-200 dark:text-zinc-700">{memo.why}</p>
              <p className="sr-only" data-testid="mode">
                {result.verdict.mode === "INDICATIVE_ONLY"
                  ? `INDICATIVE_ONLY — verify: ${result.verdict.blocking_unverified.join(", ")}`
                  : result.verdict.mode}
              </p>
              <div className="mt-3">
                <Badge tone="verdict">{result.verdict.mode}</Badge>
              </div>
              {underwrite?.conditional_price_low && underwrite?.conditional_price_high ? (
                <p className="mt-3 text-xs text-zinc-300 dark:text-zinc-600" data-testid="conditional-price-rail">
                  Conditional ${Number(underwrite.conditional_price_low).toLocaleString()}–$
                  {Number(underwrite.conditional_price_high).toLocaleString()}
                </p>
              ) : null}
              {result.verdict.blocking_unverified?.length ? (
                <ul className="mt-3 list-disc space-y-1 pl-4 text-xs text-zinc-300 dark:text-zinc-600">
                  {result.verdict.blocking_unverified.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              ) : null}
              {underwrite ? (
                <div className="mt-3">
                  <Meter value={Number(underwrite.confidence_weight)} label={`${underwrite.verified_count}/${underwrite.verified_denominator} verified`} />
                </div>
              ) : null}
            </div>
            <nav className="rounded-xl border border-surface-border bg-surface-card p-3 text-sm dark:border-zinc-700 dark:bg-zinc-900" aria-label="Section navigation">
              <ul className="space-y-1">
                {NAV.map((item) => (
                  <li key={item.id}>
                    <a
                      href={`#${item.id}`}
                      className={`block rounded px-2 py-1 ${activeNav === item.id ? "bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900" : "text-zinc-700 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800"}`}
                    >
                      {item.label}
                    </a>
                  </li>
                ))}
              </ul>
            </nav>
          </aside>

          <div className="space-y-10">
            <section id="section-overview" data-testid="section-overview" className="scroll-mt-24 space-y-6" aria-labelledby="overview-heading">
              <h2 id="overview-heading" className="text-lg font-semibold tracking-tight">
                Overview
              </h2>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Stat label="Ask" value={price ? `$${Number(price).toLocaleString()}` : "—"} />
                <Stat label="$/unit" value={underwrite?.price_per_unit ? `$${Number(underwrite.price_per_unit).toLocaleString()}` : "—"} />
                <Stat label="Max supportable" value={underwrite?.max_supportable_price ? `$${Number(underwrite.max_supportable_price).toLocaleString()}` : "—"} title={underwrite?.binding_constraint ?? ""} />
                <Stat label="Entry cap" value={underwrite?.entry_cap ?? "—"} />
                <Stat label="Stabilized NOI" value={underwrite?.noi_stabilized ?? "—"} />
                <Stat label="DSCR min" value={underwrite?.dscr_min ?? "—"} />
                <Stat label="Breakeven occ" value={underwrite?.breakeven_occupancy ?? "—"} />
                <Stat label="Confidence" value={memo.headline.split("—")[0]?.trim() || memo.decision} />
              </div>

              {memo.findings.length ? (
                <ul className="space-y-2">
                  {memo.findings.map((item) => (
                    <FindingCard key={item.rule_code} severity={item.severity} sentence={item.sentence} ruleCode={item.rule_code} />
                  ))}
                </ul>
              ) : null}

              <section className="print-checklist" data-testid="checklist">
                <h3 className="text-base font-semibold tracking-tight">Ask the seller for these three</h3>
                <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">Until you have them, we cannot say yes or no on the price.</p>
                <ol className="mt-4 grid gap-3 md:grid-cols-3">
                  {(memo.checklist ?? []).map((item, index) => (
                    <li key={item.id || item.title} className="rounded-xl border border-surface-border bg-surface-card p-4 dark:border-zinc-700 dark:bg-zinc-900">
                      <p className="text-xs font-medium uppercase tracking-wide text-zinc-500">{index + 1}</p>
                      <p className="mt-1 font-semibold">{item.title}</p>
                      <p className="mt-2 text-sm text-zinc-700 dark:text-zinc-300">{item.ask_who}</p>
                      <p className="mt-2 text-sm text-zinc-500">{item.unlocks}</p>
                    </li>
                  ))}
                </ol>
              </section>

              {analysisId ? (
                <>
                  <ParcelPanel analysisId={analysisId} onSaved={() => void analysis.refetch()} />
                  <CompSurveyPanel analysisId={analysisId} onSaved={() => void analysis.refetch()} />
                </>
              ) : null}

              {(() => {
                const ratio = observations.find((o) => o.metric_code === "price_to_assessed_ratio");
                if (!ratio?.value) return null;
                const title = `${ratio.source_code} ${ratio.retrieved_at} ${ratio.retrieval_url}`;
                return (
                  <p className="text-sm" data-testid="price-to-assessed-ratio" title={title}>
                    Ask / assessed = {ratio.value}
                  </p>
                );
              })()}
              {(() => {
                const occ = observations.find((o) => o.metric_code === "comp_occupancy_median");
                if (!occ?.value) return null;
                const title = `${occ.source_code} ${occ.retrieved_at} ${occ.retrieval_url}`;
                return (
                  <p className="text-sm" data-testid="comp-occupancy-median" title={title}>
                    Called-comp occupancy median = {occ.value}
                  </p>
                );
              })()}

              {memo.worth_checking.length ? (
                <section className="print-findings">
                  <h3 className="text-base font-semibold tracking-tight">Worth checking — not a no</h3>
                  <div className="mt-3 space-y-4">
                    {SEVERITY_ORDER.map((severity) => {
                      const items = memo.worth_checking.filter((row) => row.severity === severity);
                      if (!items.length) return null;
                      return (
                        <div key={severity}>
                          <p className="text-xs font-semibold uppercase tracking-wide text-zinc-500">{severity}</p>
                          <ul className="mt-2 space-y-2">
                            {items.map((row) => (
                              <FindingCard key={row.rule_code} severity={row.severity} sentence={row.sentence} ruleCode={row.rule_code} />
                            ))}
                          </ul>
                        </div>
                      );
                    })}
                  </div>
                </section>
              ) : null}
            </section>

            <Suspense fallback={<p className="text-sm text-zinc-500">Loading charts…</p>}>
              <MarketSection index={obsIndex} />
              <RentsSection index={obsIndex} inPlaceRent={inPlaceRent || analysis.data?.in_place_rent_2br} />
              <SupplySection index={obsIndex} />
              <RiskSection index={obsIndex} />
              <CapitalSection
                analysisId={analysisId}
                underwrite={underwrite}
                observations={obsIndex}
                comps={comps}
                surveys={surveys}
                askPpu={underwrite?.price_per_unit}
              />
            </Suspense>

            <section id="section-data-room" data-testid="section-data-room" className="print-data-room scroll-mt-24 space-y-4" aria-labelledby="data-room-heading">
              <h2 id="data-room-heading" className="text-lg font-semibold tracking-tight">
                Data room
              </h2>
              {adapterHealth.length ? (
                <div className="grid gap-3 sm:grid-cols-4">
                  {adapterHealth.map((row) => (
                    <Stat key={row.name} label={row.name} value={String(row.value)} />
                  ))}
                </div>
              ) : null}
              <details className="rounded-xl border border-surface-border bg-surface-card p-4 print:hidden dark:border-zinc-700 dark:bg-zinc-900" data-testid="appendix">
                <summary className="cursor-pointer text-lg font-semibold tracking-tight">Appendix</summary>
                <div className="mt-4 space-y-6 text-xs text-zinc-600 dark:text-zinc-400">
                  {visibleRows.length ? (
                    <div>
                      <h3 className="text-sm font-medium text-zinc-800 dark:text-zinc-200">Neighborhood numbers</h3>
                      <p className="mt-1 text-xs text-zinc-500">
                        Empty cells mean we do not have that geography. We do not copy the parish into the 1-mile ring.
                      </p>
                      <div className="mt-3 overflow-x-auto rounded-xl border border-surface-border bg-surface-card dark:border-zinc-700">
                        <table className="w-full border-collapse text-sm tabular-nums" data-testid="snapshot">
                          <thead>
                            <tr className="border-b border-zinc-200 text-left text-zinc-500 dark:border-zinc-700">
                              <th className="px-4 py-3 font-medium"> </th>
                              {SNAPSHOT_GEOS.map((geo) => (
                                <th key={geo} className="px-3 py-3 text-right font-medium">
                                  {GEO_LABELS[geo]}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {visibleRows.map((row) => (
                              <tr key={row.metric} className="border-b border-zinc-100 last:border-0 dark:border-zinc-800">
                                <td className="px-4 py-3 text-sm">{row.label}</td>
                                {SNAPSHOT_GEOS.map((geo) => {
                                  const cell = row.cells[geo];
                                  if (!cell?.value) {
                                    return (
                                      <td key={geo} className="px-3 py-3 text-right text-zinc-300">
                                        —
                                      </td>
                                    );
                                  }
                                  return (
                                    <td key={geo} className="num px-3 py-3 text-right text-sm tabular-nums" title={cell.title ?? ""}>
                                      {formatMetric(row.metric, cell.value)}
                                    </td>
                                  );
                                })}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  ) : null}
                  {memo.engine_notes?.length ? (
                    <div>
                      <p className="font-medium text-zinc-800 dark:text-zinc-200">Other notes</p>
                      <ul className="mt-1 list-disc pl-5">
                        {memo.engine_notes.map((note) => (
                          <li key={note}>{note}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                  {memo.gaps?.length ? (
                    <div>
                      <p className="font-medium text-zinc-800 dark:text-zinc-200">Gaps</p>
                      <ul className="mt-1 list-disc pl-5">
                        {memo.gaps.map((gap) => (
                          <li key={gap}>{gap}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                  {result.adapter_runs?.length ? (
                    <div>
                      <p className="font-medium text-zinc-800 dark:text-zinc-200">Pull log</p>
                      <ul className="mt-1 space-y-1">
                        {result.adapter_runs.map((run) => (
                          <li key={run.adapter}>
                            {run.adapter}: {run.status}
                            {run.error ? ` — ${run.error}` : ""} ({run.rows_written} rows)
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </div>
              </details>
            </section>
          </div>
        </div>
      ) : null}

      <aside className="mt-10 print:hidden" aria-label="Previous runs">
        <h2 className="text-sm font-semibold text-zinc-700 dark:text-zinc-300">Previous runs</h2>
        <ul className="mt-2 space-y-1 text-sm">
          {(saved.data?.analyses ?? []).slice(0, 12).map((row) => (
            <li key={row.analysis_id}>
              <Link className="text-zinc-800 underline dark:text-zinc-200" to={`/analyses/${row.analysis_id}`}>
                {row.address} · {row.status}
              </Link>
            </li>
          ))}
        </ul>
        {diff.data ? (
          <pre className="mt-4 overflow-x-auto rounded border border-zinc-200 bg-white p-3 text-xs dark:border-zinc-700 dark:bg-zinc-900">
            {diff.data.readout_changed ? "Readout changed" : "Readout unchanged"}
            {"\n\n"}
            {diff.data.text_a}
            {"\n---\n"}
            {diff.data.text_b}
          </pre>
        ) : null}
      </aside>
    </main>
  );
}
