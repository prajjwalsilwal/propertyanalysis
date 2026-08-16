import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, type AnalysisEvent, type AnalysisResult, type MemoView } from "../api";

const SNAPSHOT_GEOS = ["1mi", "3mi", "5mi", "tract", "county"] as const;

const GEO_LABELS: Record<(typeof SNAPSHOT_GEOS)[number], string> = {
  "1mi": "1 mile",
  "3mi": "3 miles",
  "5mi": "5 miles",
  tract: "this tract",
  county: "parish",
};

const MONEY = new Set([
  "acs_median_hh_income_renter",
  "acs_median_gross_rent",
  "rent_to_income_gap",
  "hud_fmr_2br",
  "lihtc_max_rent_2br_60",
]);

const PERCENT = new Set(["rent_burden_gt30", "emp_construction_share"]);

const SEVERITY_ORDER = ["CRITICAL", "HIGH", "MEDIUM", "INFO"] as const;

const SEVERITY_CARD: Record<string, string> = {
  CRITICAL: "border-l-4 border-red-600 bg-red-50",
  HIGH: "border-l-4 border-amber-500 bg-amber-50",
  MEDIUM: "border-l-4 border-zinc-400 bg-zinc-50",
  INFO: "border-l-4 border-zinc-200 bg-zinc-50 text-zinc-500",
};

const SEVERITY_BADGE: Record<string, string> = {
  CRITICAL: "bg-red-600 text-white",
  HIGH: "bg-amber-500 text-white",
  MEDIUM: "bg-zinc-500 text-white",
  INFO: "bg-zinc-200 text-zinc-600",
};

function findingClass(severity: string): string {
  return SEVERITY_CARD[severity] ?? SEVERITY_CARD.MEDIUM;
}

function badgeClass(severity: string): string {
  return SEVERITY_BADGE[severity] ?? SEVERITY_BADGE.MEDIUM;
}

function FindingCard({
  severity,
  sentence,
  ruleCode,
}: {
  severity: string;
  sentence: string;
  ruleCode: string;
}) {
  return (
    <li
      className={`rounded-md px-3 py-2 ${findingClass(severity)}`}
      data-testid={`finding-${severity}`}
      data-rule={ruleCode}
    >
      <span className={`mr-2 inline-block rounded px-1.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${badgeClass(severity)}`}>
        {severity}
      </span>
      <span className="text-sm leading-relaxed">{sentence}</span>
    </li>
  );
}

function ParcelPanel({
  analysisId,
  onSaved,
}: {
  analysisId: string;
  onSaved: () => void;
}) {
  const [assessed, setAssessed] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [sourceName, setSourceName] = useState("");
  const [retrievedDate, setRetrievedDate] = useState("2026-08-15");
  const [enteredBy, setEnteredBy] = useState("");
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () =>
      api.putParcelFacts(analysisId, [
        {
          field_code: "assessed_value_total",
          value: assessed,
          source_url: sourceUrl,
          source_name: sourceName,
          retrieved_date: retrievedDate,
          entered_by: enteredBy,
        },
      ]),
    onSuccess: () => {
      setError(null);
      onSaved();
    },
    onError: (err: Error) => setError(err.message),
  });
  return (
    <section className="rounded-xl border border-zinc-200 bg-white p-5" data-testid="parcel-panel">
      <h2 className="text-lg font-semibold tracking-tight">Verified from public record</h2>
      <p className="mt-1 text-sm text-zinc-600">
        An asking price is not a verified purchase price. Assessed value and comps save only with a URL, source name,
        date, and who entered them.
      </p>
      <form
        className="mt-4 grid gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <label className="text-sm font-medium">
          Assessed value (total)
          <input
            data-testid="parcel-assessed"
            className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
            value={assessed}
            onChange={(e) => setAssessed(e.target.value)}
          />
        </label>
        <label className="text-sm font-medium">
          Source URL
          <input
            data-testid="parcel-source-url"
            className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
            value={sourceUrl}
            onChange={(e) => setSourceUrl(e.target.value)}
          />
        </label>
        <label className="text-sm font-medium">
          Source name
          <input
            data-testid="parcel-source-name"
            className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
            value={sourceName}
            onChange={(e) => setSourceName(e.target.value)}
          />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-sm font-medium">
            Retrieved date
            <input
              data-testid="parcel-retrieved-date"
              type="date"
              className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
              value={retrievedDate}
              onChange={(e) => setRetrievedDate(e.target.value)}
            />
          </label>
          <label className="text-sm font-medium">
            Entered by
            <input
              data-testid="parcel-entered-by"
              className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
              value={enteredBy}
              onChange={(e) => setEnteredBy(e.target.value)}
            />
          </label>
        </div>
        {error ? <p className="text-sm text-red-700">{error}</p> : null}
        <button
          data-testid="parcel-save"
          type="submit"
          className="w-fit rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white"
          disabled={!sourceUrl || !sourceName || !retrievedDate || !enteredBy || !assessed}
        >
          {save.isPending ? "Saving…" : "Save parcel fact"}
        </button>
      </form>
    </section>
  );
}

function CompSurveyPanel({
  analysisId,
  onSaved,
}: {
  analysisId: string;
  onSaved: () => void;
}) {
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [rent2br, setRent2br] = useState("");
  const [occupancy, setOccupancy] = useState("");
  const [concessions, setConcessions] = useState("");
  const [surveyDate, setSurveyDate] = useState("2026-08-16");
  const [sourceUrl, setSourceUrl] = useState("");
  const [sourceName, setSourceName] = useState("");
  const [retrievedDate, setRetrievedDate] = useState("2026-08-16");
  const [enteredBy, setEnteredBy] = useState("");
  const [error, setError] = useState<string | null>(null);
  const ready = Boolean(name && address && rent2br && sourceUrl && sourceName && retrievedDate && enteredBy);
  const save = useMutation({
    mutationFn: () =>
      api.postCompSurvey(analysisId, {
        name,
        address,
        rent_2br: rent2br,
        occupancy: occupancy || undefined,
        concessions: concessions || undefined,
        survey_date: surveyDate,
        source_url: sourceUrl,
        source_name: sourceName,
        retrieved_date: retrievedDate,
        entered_by: enteredBy,
      }),
    onSuccess: () => {
      setError(null);
      onSaved();
    },
    onError: (err: Error) => setError(err.message),
  });
  return (
    <section className="rounded-xl border border-zinc-200 bg-white p-5" data-testid="comp-survey-panel">
      <h2 className="text-lg font-semibold tracking-tight">Rent comps (called, not scraped.)</h2>
      <p className="mt-1 text-sm text-zinc-600">
        Enter properties you called. Save stays off until name, address, a rent, URL, source name, date, and who
        entered them are filled.
      </p>
      <form
        className="mt-4 grid gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <label className="text-sm font-medium">
          Property name
          <input
            data-testid="survey-name"
            className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label className="text-sm font-medium">
          Address
          <input
            data-testid="survey-address"
            className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
            value={address}
            onChange={(e) => setAddress(e.target.value)}
          />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-sm font-medium">
            2BR rent
            <input
              data-testid="survey-rent-2br"
              className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
              value={rent2br}
              onChange={(e) => setRent2br(e.target.value)}
            />
          </label>
          <label className="text-sm font-medium">
            Occupancy (0–1 or %)
            <input
              data-testid="survey-occupancy"
              className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
              value={occupancy}
              onChange={(e) => setOccupancy(e.target.value)}
            />
          </label>
        </div>
        <label className="text-sm font-medium">
          Concessions
          <input
            data-testid="survey-concessions"
            className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
            value={concessions}
            onChange={(e) => setConcessions(e.target.value)}
          />
        </label>
        <label className="text-sm font-medium">
          Survey date
          <input
            data-testid="survey-date"
            type="date"
            className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
            value={surveyDate}
            onChange={(e) => setSurveyDate(e.target.value)}
          />
        </label>
        <label className="text-sm font-medium">
          Source URL
          <input
            data-testid="survey-source-url"
            className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
            value={sourceUrl}
            onChange={(e) => setSourceUrl(e.target.value)}
          />
        </label>
        <label className="text-sm font-medium">
          Source name
          <input
            data-testid="survey-source-name"
            className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
            value={sourceName}
            onChange={(e) => setSourceName(e.target.value)}
          />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-sm font-medium">
            Retrieved date
            <input
              data-testid="survey-retrieved-date"
              type="date"
              className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
              value={retrievedDate}
              onChange={(e) => setRetrievedDate(e.target.value)}
            />
          </label>
          <label className="text-sm font-medium">
            Entered by
            <input
              data-testid="survey-entered-by"
              className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
              value={enteredBy}
              onChange={(e) => setEnteredBy(e.target.value)}
            />
          </label>
        </div>
        {error ? <p className="text-sm text-red-700">{error}</p> : null}
        <button
          data-testid="survey-save"
          type="submit"
          disabled={!ready}
          className="w-fit rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-40"
        >
          {save.isPending ? "Saving…" : "Save rent comp"}
        </button>
      </form>
    </section>
  );
}

function formatCell(metric: string, raw: string): string {
  const n = Number(raw);
  if (Number.isNaN(n)) return raw;
  if (MONEY.has(metric)) {
    return n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
  }
  if (PERCENT.has(metric)) {
    const pct = n > 0 && n <= 1 ? n * 100 : n;
    return `${pct.toFixed(0)}%`;
  }
  return n.toLocaleString("en-US", { maximumFractionDigits: 0 });
}

function Sparkline({ values, label }: { values: number[]; label: string }) {
  if (values.length < 2) return null;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const width = 80;
  const height = 24;
  const points = values
    .map((value, index) => {
      const x = (index / (values.length - 1)) * width;
      const y = height - ((value - min) / (max - min || 1)) * height;
      return `${x},${y}`;
    })
    .join(" ");
  return (
    <div className="flex items-center gap-2 text-sm">
      <span>{label}</span>
      <svg width={width} height={height} data-testid="sparkline" className="text-zinc-800">
        <polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.5" />
      </svg>
    </div>
  );
}

function pickObs(
  observations: AnalysisResult["observations"],
  metric: string,
  geo: (typeof SNAPSHOT_GEOS)[number],
) {
  if (geo === "1mi" || geo === "3mi" || geo === "5mi") {
    return observations.find((o) => o.metric_code === metric && o.geo_type === "ring" && o.geo_code === geo);
  }
  if (geo === "tract") {
    return observations.find((o) => o.metric_code === metric && o.geo_type === "tract");
  }
  return observations.find((o) => o.metric_code === metric && o.geo_type === "county");
}

function snapshotHasValue(row: MemoView["snapshot"][number]): boolean {
  return SNAPSHOT_GEOS.some((geo) => Boolean(row.cells[geo]?.value));
}

function stageLine(ev: AnalysisEvent): string {
  if (ev.status === "BLOCKED_EXTERNAL") return `${ev.label} — skipped`;
  if (ev.status === "RUNNING") return `${ev.label}…`;
  if (ev.status === "FAILED") return `${ev.label} — failed`;
  return ev.label;
}

function StageList({ events }: { events: AnalysisEvent[] }) {
  return (
    <ol className="space-y-1 text-sm text-zinc-600" data-testid="stage-list">
      {events.map((ev, i) => (
        <li key={`${ev.stage}-${i}`}>{stageLine(ev)}</li>
      ))}
    </ol>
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

  const result: AnalysisResult | null = analysis.data?.result ?? null;
  const status = analysis.data?.status;
  const done = status === "COMPLETE" || status === "FAILED";
  const stageEvents = events.length ? events : analysis.data?.events ?? [];
  const observations = result?.observations ?? [];
  const memo = result?.memo;
  const visibleRows = memo?.snapshot.filter(snapshotHasValue) ?? [];

  const series = useMemo(() => {
    return SNAPSHOT_GEOS.map((geo) => {
      const rent = pickObs(observations, "acs_median_gross_rent", geo);
      const income = pickObs(observations, "acs_median_hh_income_renter", geo);
      const affordObs = pickObs(observations, "affordable_rent_30pct_renter_median", geo);
      const fmr = pickObs(observations, "hud_fmr_2br", geo) ?? pickObs(observations, "fmr_2br", geo);
      const lihtc = pickObs(observations, "lihtc_max_rent_2br_60", geo);
      const incomeN = income?.value != null ? Number(income.value) : null;
      const afford =
        affordObs?.value != null
          ? Number(affordObs.value)
          : incomeN != null && !Number.isNaN(incomeN)
            ? (incomeN / 12) * 0.3
            : null;
      return {
        name: GEO_LABELS[geo],
        typical: rent?.value != null ? Number(rent.value) : null,
        afford,
        fmr: fmr?.value != null ? Number(fmr.value) : null,
        lihtc: lihtc?.value != null ? Number(lihtc.value) : null,
      };
    }).filter((row) => [row.typical, row.afford, row.fmr, row.lihtc].some((v) => v != null && !Number.isNaN(v)));
  }, [observations]);

  const pepSpark = observations
    .filter((o) => o.metric_code === "pep_population" && o.geo_type === "county")
    .map((o) => Number(o.value))
    .filter((n) => !Number.isNaN(n));
  const bpsSpark = observations
    .filter((o) => o.metric_code === "bps_mf_units" && o.geo_type === "county")
    .map((o) => Number(o.value))
    .filter((n) => !Number.isNaN(n));
  const zoriSpark = observations
    .filter((o) => o.metric_code === "zori_index" && o.geo_type === "zcta")
    .map((o) => Number(o.value))
    .filter((n) => !Number.isNaN(n));
  const zhviSpark = observations
    .filter((o) => o.metric_code === "zhvi_index" && o.geo_type === "zcta")
    .map((o) => Number(o.value))
    .filter((n) => !Number.isNaN(n));

  return (
    <main className="mx-auto max-w-4xl px-4 py-8">
      <header className="mb-6">
        <h1 className="text-2xl font-semibold tracking-tight">Should you buy this?</h1>
        <p className="mt-1 text-sm text-zinc-600">
          Enter the address and the ask. We pull the neighborhood. A buy still needs three documents from the
          seller.
        </p>
      </header>

      <form
        className="mb-8 grid gap-3 rounded-xl border border-zinc-200 bg-white p-5 print:hidden"
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate();
        }}
      >
        <label className="text-sm font-medium">
          Address
          <input
            data-testid="address"
            className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
            value={address}
            onChange={(e) => setAddress(e.target.value)}
          />
        </label>
        <div className="grid grid-cols-3 gap-3">
          <label className="text-sm font-medium">
            Units
            <input
              data-testid="units"
              className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
              value={units}
              onChange={(e) => setUnits(e.target.value)}
            />
          </label>
          <label className="text-sm font-medium">
            Year built
            <input
              data-testid="year-built"
              className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
              value={year}
              onChange={(e) => setYear(e.target.value)}
            />
          </label>
          <label className="text-sm font-medium">
            Asking price
            <input
              data-testid="asking-price"
              className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
            />
            <span className="mt-1 block text-xs text-amber-700" data-testid="asserted-ask-note">
              You told us this, we did not check it.
            </span>
          </label>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-sm font-medium">
            Subject occupancy
            <input
              data-testid="subject-occupancy"
              className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
              value={occupancy}
              onChange={(e) => setOccupancy(e.target.value)}
            />
            <span className="mt-1 block text-xs text-amber-700" data-testid="asserted-occupancy-note">
              You told us this, we did not check it.
            </span>
          </label>
          <label className="text-sm font-medium">
            In-place 2BR rent (optional)
            <input
              data-testid="in-place-rent-2br"
              className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal"
              value={inPlaceRent}
              onChange={(e) => setInPlaceRent(e.target.value)}
            />
            <span className="mt-1 block text-xs text-amber-700" data-testid="asserted-rent-note">
              You told us this, we did not check it.
            </span>
          </label>
        </div>
        <button
          data-testid="run-analysis"
          type="submit"
          className="w-fit rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white"
        >
          {create.isPending || (analysisId && !done && !result) ? "Working…" : "Run analysis"}
        </button>
      </form>

      {analysisId && !done ? (
        <div className="mb-8 rounded-xl border border-zinc-200 bg-white p-5">
          <p className="mb-2 text-sm font-medium">Pulling neighborhood data</p>
          <StageList events={stageEvents} />
        </div>
      ) : null}

      {result && memo ? (
        <article className="space-y-8">
          <section className="print-stamp print-verdict rounded-xl bg-zinc-900 p-6 text-white" data-testid="verdict">
            <p className="text-xs font-medium uppercase tracking-wide text-zinc-400">Decision</p>
            <p className="mt-2 text-2xl font-semibold tracking-tight" data-testid="confidence">
              {memo.headline}
            </p>
            <p className="mt-3 max-w-2xl text-sm leading-relaxed text-zinc-200">{memo.why}</p>
            {memo.findings.length ? (
              <ul className="mt-4 space-y-2">
                {memo.findings.map((item) => (
                  <FindingCard
                    key={item.rule_code}
                    severity={item.severity}
                    sentence={item.sentence}
                    ruleCode={item.rule_code}
                  />
                ))}
              </ul>
            ) : null}
            <p className="sr-only" data-testid="mode">
              {result.verdict.mode === "INDICATIVE_ONLY"
                ? `INDICATIVE_ONLY — verify: ${result.verdict.blocking_unverified.join(", ")}`
                : result.verdict.mode}
            </p>
          </section>

          <section className="print-checklist" data-testid="checklist">
            <h2 className="text-lg font-semibold tracking-tight">Ask the seller for these three</h2>
            <p className="mt-1 text-sm text-zinc-600">Until you have them, we cannot say yes or no on the price.</p>
            <ol className="mt-4 grid gap-3 md:grid-cols-3">
              {(memo.checklist ?? []).map((item, index) => (
                <li key={item.id || item.title} className="rounded-xl border border-zinc-200 bg-white p-4">
                  <p className="text-xs font-medium uppercase tracking-wide text-zinc-500">{index + 1}</p>
                  <p className="mt-1 font-semibold">{item.title}</p>
                  <p className="mt-2 text-sm text-zinc-700">{item.ask_who}</p>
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
              <h2 className="text-lg font-semibold tracking-tight">Worth checking — not a no</h2>
              <div className="mt-3 space-y-4">
                {SEVERITY_ORDER.map((severity) => {
                  const items = memo.worth_checking.filter((row) => row.severity === severity);
                  if (!items.length) return null;
                  return (
                    <div key={severity}>
                      <p className="text-xs font-semibold uppercase tracking-wide text-zinc-500">{severity}</p>
                      <ul className="mt-2 space-y-2">
                        {items.map((row) => (
                          <FindingCard
                            key={row.rule_code}
                            severity={row.severity}
                            sentence={row.sentence}
                            ruleCode={row.rule_code}
                          />
                        ))}
                      </ul>
                    </div>
                  );
                })}
              </div>
            </section>
          ) : null}

          {series.length ? (
            <section>
              <h2 className="text-lg font-semibold tracking-tight">Rent nearby</h2>
              <div className="mt-3 h-56 rounded-xl border border-zinc-200 bg-white p-3">
                <ResponsiveContainer>
                  <LineChart data={series}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="name" tick={{ fontSize: 11 }} interval={0} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend />
                    <Line type="monotone" dataKey="typical" name="Typical rent" stroke="#18181b" dot connectNulls />
                    <Line type="monotone" dataKey="afford" name="30% of income" stroke="#71717a" dot connectNulls />
                    <Line type="monotone" dataKey="fmr" name="HUD fair-market rent" stroke="#3f3f46" dot connectNulls />
                    <Line type="monotone" dataKey="lihtc" name="Tax-credit cap" stroke="#a1a1aa" dot connectNulls />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </section>
          ) : null}
          {pepSpark.length > 1 || bpsSpark.length > 1 || zoriSpark.length > 1 || zhviSpark.length > 1 ? (
            <div className="flex flex-wrap gap-4">
              <Sparkline values={pepSpark} label="Parish population" />
              <Sparkline values={bpsSpark} label="Multifamily permits" />
              <Sparkline values={zoriSpark} label="Zillow rent index, not a rent roll" />
              <Sparkline values={zhviSpark} label="Zillow home-value index, not a sale" />
            </div>
          ) : null}

          <details className="rounded-xl border border-zinc-200 bg-white p-4 print:hidden" data-testid="appendix">
            <summary className="cursor-pointer text-lg font-semibold tracking-tight">Appendix</summary>
            <div className="mt-4 space-y-6 text-xs text-zinc-600">
              {visibleRows.length ? (
                <div>
                  <h3 className="text-sm font-medium text-zinc-800">Neighborhood numbers</h3>
                  <p className="mt-1 text-xs text-zinc-500">
                    Empty cells mean we do not have that geography. We do not copy the parish into the 1-mile ring.
                  </p>
                  <div className="mt-3 overflow-x-auto rounded-xl border border-zinc-200 bg-white">
                    <table className="w-full border-collapse text-sm tabular-nums" data-testid="snapshot">
                      <thead>
                        <tr className="border-b border-zinc-200 text-left text-zinc-500">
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
                          <tr key={row.metric} className="border-b border-zinc-100 last:border-0">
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
                                <td key={geo} className="num px-3 py-3 text-sm tabular-nums text-right" title={cell.title ?? ""}>
                                  {formatCell(row.metric, cell.value)}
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
                  <p className="font-medium text-zinc-800">Other notes</p>
                  <ul className="mt-1 list-disc pl-5">
                    {memo.engine_notes.map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {memo.gaps.length ? (
                <div>
                  <p className="font-medium text-zinc-800">Missing feeds</p>
                  <ul className="mt-1 list-disc pl-5">
                    {memo.gaps.map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {done ? (
                <div>
                  <p className="font-medium text-zinc-800">Pull log</p>
                  <div className="mt-1">
                    <StageList events={stageEvents} />
                  </div>
                </div>
              ) : null}
              <div>
                <p className="font-medium text-zinc-800">Raw cells</p>
                <table className="mt-1 w-full text-xs">
                  <thead>
                    <tr className="border-b text-left">
                      <th className="py-1">Cell</th>
                      <th>Where</th>
                      <th className="text-right">Value</th>
                    </tr>
                  </thead>
                  <tbody>
                    {observations.map((o, i) => {
                      const title = `${o.metric_code} ${o.geo_type}:${o.geo_code} ${o.source_code} ${o.retrieved_at} ${o.retrieval_url}`;
                      return (
                        <tr key={`${o.metric_code}-${i}`} className="border-b border-zinc-100">
                          <td className="py-1">{o.metric_code}</td>
                          <td>
                            {o.geo_type}:{o.geo_code}
                          </td>
                          <td className="text-right" title={title}>
                            {o.value ?? "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          </details>
        </article>
      ) : result ? (
        <p className="text-sm text-zinc-600">The run finished. Refresh and run it again to see the memo.</p>
      ) : null}

      <aside className="mt-10 text-sm print:hidden">
        <details>
          <summary className="cursor-pointer text-zinc-500">Previous runs</summary>
          <ul className="mt-2 space-y-1">
            {(saved.data?.analyses ?? []).map((row) => (
              <li key={row.analysis_id}>
                <Link className="underline" to={`/analyses/${row.analysis_id}`}>
                  {row.address}
                </Link>
              </li>
            ))}
          </ul>
          {diff.data ? (
            <pre className="mt-2 whitespace-pre-wrap border p-2 text-xs">
              {diff.data.readout_changed ? `${diff.data.text_a}\n---\n${diff.data.text_b}` : "No readout change"}
            </pre>
          ) : null}
        </details>
      </aside>
    </main>
  );
}
