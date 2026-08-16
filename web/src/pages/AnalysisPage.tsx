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
import { api, type AnalysisEvent, type AnalysisResult } from "../api";

const SECTIONS: [string, string][] = [
  ["1", "WHAT THIS IS"],
  ["2", "WHERE IT IS"],
  ["3", "WHO LIVES AROUND IT"],
  ["4", "WHAT THEY CAN PAY"],
  ["5", "WHAT COMPETES"],
  ["6", "WHAT THE ECONOMY DOES"],
  ["7", "WHAT COULD GO WRONG"],
  ["8", "WHAT WE CAN ASSUME"],
  ["9", "WHAT'S BLOCKING"],
  ["10", "WHAT TO GET NEXT"],
];

function statusClass(status: string): string {
  if (status === "SUCCESS" || status === "COMPLETE") return "text-green-700";
  if (status === "FAILED") return "text-red-700";
  return "text-zinc-500";
}

function Metric({
  value,
  title,
  missing,
}: {
  value: string | number | null | undefined;
  title: string;
  missing?: string;
}) {
  if (value === null || value === undefined || value === "") {
    return <span title={title}>not available — {missing ?? "no observation"}</span>;
  }
  return (
    <span className="num" title={title}>
      {value}
    </span>
  );
}

export default function AnalysisPage() {
  const { id, a, b } = useParams();
  const [address, setAddress] = useState("2877 S Beglis Pkwy, Sulphur, LA 70665");
  const [units, setUnits] = useState("120");
  const [year, setYear] = useState("2006");
  const [price, setPrice] = useState("5000000");
  const [analysisId, setAnalysisId] = useState(id ?? "");
  const [events, setEvents] = useState<AnalysisEvent[]>([]);

  const create = useMutation({
    mutationFn: () =>
      api.createAnalysis({
        address,
        units: units ? Number(units) : undefined,
        year_built: year ? Number(year) : undefined,
        asking_price: price || undefined,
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
  const stageEvents = events.length ? events : analysis.data?.events ?? [];
  const observations = result?.observations ?? [];

  const series = useMemo(() => {
    const pop = observations
      .filter((o) => o.metric_code === "pep_population" && o.geo_type === "county")
      .map((o) => ({ year: o.vintage, pop: Number(o.value) }));
    const permits = observations
      .filter((o) => o.metric_code === "bps_mf_units" && o.geo_type === "county")
      .map((o) => ({ year: o.vintage, units: Number(o.value) }));
    const rent = observations.find((o) => o.metric_code === "acs_median_gross_rent" && o.geo_type === "ring");
    const afford = observations.find(
      (o) => o.metric_code === "affordable_rent_30pct_renter_median" && o.geo_type === "ring",
    );
    const fmr = observations.find((o) => o.metric_code === "fmr_2br");
    const lihtc = observations.find((o) => o.metric_code === "lihtc_max_rent_2br_60");
    return {
      pop,
      permits,
      affordability: [
        {
          name: "ring",
          rent: rent ? Number(rent.value) : null,
          afford: afford ? Number(afford.value) : null,
          fmr: fmr ? Number(fmr.value) : null,
          lihtc: lihtc ? Number(lihtc.value) : null,
        },
      ],
    };
  }, [observations]);

  return (
    <main className="mx-auto max-w-5xl p-4">
      <h1 className="mb-2 text-xl font-semibold">Deal analysis</h1>
      <form
        className="mb-4 grid gap-2 rounded border border-zinc-300 bg-white p-3 print:hidden"
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate();
        }}
      >
        <label className="text-sm">
          Address
          <input
            data-testid="address"
            className="mt-1 w-full border px-2 py-1"
            value={address}
            onChange={(e) => setAddress(e.target.value)}
          />
        </label>
        <div className="grid grid-cols-3 gap-2">
          <label className="text-sm">
            Units
            <input
              data-testid="units"
              className="mt-1 w-full border px-2 py-1"
              value={units}
              onChange={(e) => setUnits(e.target.value)}
            />
          </label>
          <label className="text-sm">
            Year built
            <input
              data-testid="year-built"
              className="mt-1 w-full border px-2 py-1"
              value={year}
              onChange={(e) => setYear(e.target.value)}
            />
          </label>
          <label className="text-sm">
            Asking price
            <input
              data-testid="asking-price"
              className="mt-1 w-full border px-2 py-1"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
            />
          </label>
        </div>
        <p className="text-sm text-zinc-600">
          Address alone produces the market half. Units unlock scale vs the tract. Year built unlocks age,
          code-cycle, and systems-life sentences. Asking price unlocks basis vs replacement and the financial
          half. All three together run underwriting — still INDICATIVE_ONLY until EGI, occupancy, and line-item
          OpEx are verified.
        </p>
        <button
          data-testid="run-analysis"
          type="submit"
          className="w-fit bg-zinc-900 px-3 py-2 text-sm text-white"
        >
          Run Analysis
        </button>
      </form>

      {analysisId ? (
        <ol className="mb-4 space-y-1 text-sm" data-testid="stage-list">
          {stageEvents.map((ev, i) => (
            <li key={`${ev.stage}-${i}`} className={statusClass(ev.status)}>
              {ev.status === "SUCCESS" || ev.status === "COMPLETE" ? "✓" : ev.status === "FAILED" ? "✕" : "○"}{" "}
              {ev.label} — {ev.status}
              {ev.detail ? ` (${ev.detail})` : ""} · {ev.elapsed_ms}ms
            </li>
          ))}
        </ol>
      ) : null}

      {result ? (
        <article>
          <section
            className="print-stamp mb-4 rounded border-2 border-zinc-900 bg-white p-3"
            data-testid="verdict"
          >
            <p className="font-semibold" data-testid="confidence">
              {result.verdict.recommendation}
            </p>
            <p data-testid="mode">
              {result.verdict.mode === "INDICATIVE_ONLY" ? (
                <>
                  INDICATIVE_ONLY — verify: {result.verdict.blocking_unverified.join(", ")}
                </>
              ) : (
                result.verdict.mode
              )}
            </p>
            <ul className="mt-2 list-disc pl-5 text-sm">
              {result.verdict.findings.map((f) => (
                <li key={f.rule_code}>{f.sentence}</li>
              ))}
            </ul>
          </section>

          {SECTIONS.map(([num, title]) => (
            <section key={num} className="mb-4">
              <h2 className="text-sm font-semibold">
                {num}. {title}
              </h2>
              <p className="whitespace-pre-wrap text-sm">{result.readout.sections[num]}</p>
            </section>
          ))}

          <section className="mb-4">
            <h2 className="text-sm font-semibold">Rent vs affordability</h2>
            {series.affordability[0].rent == null ? (
              <p>not available — ring rent not computed for this address</p>
            ) : (
              <div className="h-56">
                <ResponsiveContainer>
                  <LineChart data={series.affordability}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="name" />
                    <YAxis />
                    <Tooltip />
                    <Legend />
                    <Line dataKey="rent" name="Median gross rent" />
                    <Line dataKey="afford" name="30% of renter income" />
                    <Line dataKey="fmr" name="FMR 2BR" />
                    <Line dataKey="lihtc" name="LIHTC 60% 2BR" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </section>

          <section className="mb-4">
            <h2 className="text-sm font-semibold">Data appendix</h2>
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left">
                  <th>Metric</th>
                  <th>Geo</th>
                  <th className="text-right">Value</th>
                  <th>Source</th>
                </tr>
              </thead>
              <tbody>
                {observations.map((o, i) => {
                  const title = `${o.metric_code} ${o.geo_type}:${o.geo_code} ${o.source_code} ${o.retrieved_at} ${o.retrieval_url}`;
                  const wide = o.moe && o.value && Math.abs(Number(o.moe) / Number(o.value)) > 0.15;
                  return (
                    <tr key={`${o.metric_code}-${i}`} className="border-b border-zinc-200">
                      <td>{o.metric_code}</td>
                      <td>
                        {o.geo_type}:{o.geo_code}
                      </td>
                      <td>
                        <Metric value={o.value} title={title} missing="adapter did not emit this cell" />
                        {wide ? <span title="wide margin of error"> · wide MOE</span> : null}
                      </td>
                      <td title={title}>{o.source_code}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </section>
        </article>
      ) : null}

      <aside className="mt-6 text-sm print:hidden">
        <h2 className="font-semibold">Saved analyses</h2>
        <ul>
          {(saved.data?.analyses ?? []).map((row) => (
            <li key={row.analysis_id}>
              <Link className="underline" to={`/analyses/${row.analysis_id}`}>
                {row.address} · {row.status}
              </Link>
            </li>
          ))}
        </ul>
        {diff.data ? (
          <pre className="mt-2 whitespace-pre-wrap border p-2 text-xs">
            {diff.data.readout_changed ? `${diff.data.text_a}\n---\n${diff.data.text_b}` : "No readout change"}
          </pre>
        ) : null}
      </aside>
    </main>
  );
}
