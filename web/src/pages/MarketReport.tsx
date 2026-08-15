import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { useParams } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, type Observation } from "../api";

const RINGS = ["1mi", "3mi", "5mi", "tract", "county"];

function hoverTitle(obs: Observation | undefined): string {
  if (!obs) return "missing";
  return `${obs.source_code} ${obs.retrieved_at} ${obs.retrieval_url}`;
}

function latest(obs: Observation[], metric: string, geo: string): Observation | undefined {
  return obs.filter((row) => row.metric_code === metric && (row.geo_type === geo || row.geo_code === geo)).at(-1);
}

export default function MarketReport() {
  const { id = "" } = useParams();
  const q = useQuery({ queryKey: ["market", id], queryFn: () => api.market(id) });
  const report = q.data;
  const metrics = useMemo(() => {
    const set = new Set((report?.observations ?? []).map((o) => o.metric_code));
    return [...set].sort();
  }, [report]);
  if (q.isLoading) return <p className="p-3 text-sm">Loading market…</p>;
  if (!report) return <p className="p-3 text-sm">No market report.</p>;
  const obs = report.observations;
  const pop = obs.filter((o) => o.metric_code.includes("pep_population") || o.metric_code === "pep_population");
  const bps = obs.filter((o) => o.metric_code.includes("bps"));
  const rent = [
    { name: "median", v: Number(latest(obs, "acs_median_gross_rent", "ring")?.value ?? latest(obs, "acs_median_gross_rent", "3mi")?.value ?? 0) },
    { name: "30% income", v: Number(latest(obs, "affordable_rent_30pct_renter_median", "tract")?.value ?? 0) },
    { name: "FMR", v: Number(latest(obs, "hud_fmr_2br", "county")?.value ?? 0) },
    { name: "LIHTC 60%", v: Number(latest(obs, "lihtc_max_rent_2br_60", "county")?.value ?? 0) },
  ];

  return (
    <main className="p-3 text-sm">
      <h1 className="text-xl font-bold" data-testid="subject-address">
        {report.subject_address}
      </h1>
      <p>
        {report.market_id} · completeness {(report.completeness.overall_fraction * 100).toFixed(1)}%
      </p>
      {report.run_status === "DEGRADED" || report.missing_credentials.length ? (
        <div className="my-2 border-2 border-amber-800 p-2">DEGRADED — credentials absent: {report.missing_credentials.join(", ") || report.run_status}</div>
      ) : null}
      <h2 className="mt-3 font-semibold">Ring comparison</h2>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-xs">
          <thead>
            <tr>
              <th>Metric</th>
              {RINGS.map((r) => (
                <th key={r} className="num">
                  {r}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {metrics.map((metric) => (
              <tr key={metric} className="border-b">
                <td>{metric}</td>
                {RINGS.map((ring) => {
                  const row = latest(obs, metric, ring) ?? latest(obs, metric, ring === "tract" ? "tract" : ring);
                  return (
                    <td key={ring} className="num" title={hoverTitle(row)}>
                      {row?.value ?? "—"}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-4 grid grid-cols-2 gap-3">
        <figure>
          <figcaption className="font-semibold">Population</figcaption>
          <ResponsiveContainer width="100%" height={180}>
            <LineChart data={pop.map((o) => ({ y: String(o.geo_code), v: Number(o.value) }))}>
              <XAxis dataKey="y" />
              <YAxis />
              <Tooltip />
              <Line type="monotone" dataKey="v" stroke="#18181b" dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </figure>
        <figure>
          <figcaption className="font-semibold">BPS permits</figcaption>
          <ResponsiveContainer width="100%" height={180}>
            <BarChart data={bps.map((o) => ({ y: o.geo_code, v: Number(o.value) }))}>
              <XAxis dataKey="y" />
              <YAxis />
              <Tooltip />
              <Bar dataKey="v" fill="#18181b" />
            </BarChart>
          </ResponsiveContainer>
        </figure>
        <figure className="col-span-2">
          <figcaption className="font-semibold">Rent vs affordability</figcaption>
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={rent}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" />
              <YAxis />
              <Legend />
              <Tooltip />
              <Line type="monotone" dataKey="v" stroke="#18181b" />
            </LineChart>
          </ResponsiveContainer>
        </figure>
      </div>
    </main>
  );
}
