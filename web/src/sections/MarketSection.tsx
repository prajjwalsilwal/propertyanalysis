import {
  Area,
  AreaChart,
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
import { formatCount, formatMoney, formatPercent } from "../lib/format";
import { groupByValueText, seriesFor, type IndexedObservations } from "../lib/observations";
import { ChartFrame, EmptyState, Section, Stat } from "../ui";

export function MarketSection({ index }: { index: IndexedObservations }) {
  const pep = seriesFor(index, "pep_population", "county").map((r) => ({
    year: r.period.slice(0, 4),
    population: r.value,
  }));
  const zori = seriesFor(index, "zori_index", "zcta").map((r) => ({
    period: r.period.slice(0, 7),
    zori: r.value,
  }));
  const zhvi = seriesFor(index, "zhvi_index", "zcta");
  const zillow = zori.map((row, i) => ({
    period: row.period,
    zori: row.zori,
    zhvi: zhvi[i]?.value ?? null,
  }));
  const jobs = groupByValueText(index, "lodes_jobs_by_naics").slice(0, 10);
  const inflow = seriesFor(index, "irs_inflow_agi", "county");
  const outflow = seriesFor(index, "irs_outflow_agi", "county");
  const migration = [
    {
      name: "Inflow AGI",
      value: inflow[inflow.length - 1]?.value ?? null,
    },
    {
      name: "Outflow AGI",
      value: outflow[outflow.length - 1]?.value ?? null,
    },
  ].filter((r) => r.value != null);

  const cagr5 = index.all.find((o) => o.metric_code === "pop_cagr_5y");
  const cagr10 = index.all.find((o) => o.metric_code === "pop_cagr_10y");
  const empHhi = index.all.find((o) => o.metric_code === "emp_hhi");
  const empLq = index.all.find((o) => o.metric_code === "emp_lq_23");
  const jobRatio = index.all.find((o) => o.metric_code === "inflow_outflow_job_ratio");

  return (
    <Section id="section-market" title="Market" testId="section-market">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="5y pop CAGR" value={formatPercent(cagr5?.value ?? null, 1)} title={cagr5?.retrieval_url ?? ""} />
        <Stat label="10y pop CAGR" value={formatPercent(cagr10?.value ?? null, 1)} title={cagr10?.retrieval_url ?? ""} />
        <Stat label="Employment HHI" value={formatCount(empHhi?.value ?? null, 2)} title={empHhi?.retrieval_url ?? ""} />
        <Stat label="Construction LQ" value={formatCount(empLq?.value ?? null, 2)} title={empLq?.retrieval_url ?? ""} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <ChartFrame title="Parish population" testId="chart-population">
          {pep.length > 1 ? (
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={pep}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="year" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => formatCount(v)} />
                <Tooltip formatter={(v: number) => formatCount(v)} />
                <Area type="monotone" dataKey="population" stroke="#18181b" fill="#d4d4d8" />
              </AreaChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>No PEP population series yet.</EmptyState>
          )}
        </ChartFrame>
        <ChartFrame title="Zillow rent & home value (ZIP)" testId="chart-zillow">
          {zillow.length > 1 ? (
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={zillow}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="period" tick={{ fontSize: 10 }} minTickGap={24} />
                <YAxis yAxisId="left" tick={{ fontSize: 11 }} />
                <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend />
                <Line yAxisId="left" type="monotone" dataKey="zori" name="ZORI" stroke="#18181b" dot={false} connectNulls />
                <Line yAxisId="right" type="monotone" dataKey="zhvi" name="ZHVI" stroke="#71717a" dot={false} connectNulls />
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>No Zillow ZORI/ZHVI series for this ZIP.</EmptyState>
          )}
        </ChartFrame>
        <ChartFrame title="Jobs by NAICS (LODES)" testId="chart-jobs">
          {jobs.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={jobs} layout="vertical" margin={{ left: 40 }}>
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="name" width={70} tick={{ fontSize: 10 }} />
                <Tooltip formatter={(v: number) => formatCount(v)} />
                <Bar dataKey="value" fill="#3f3f46" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>No LODES NAICS breakdown.</EmptyState>
          )}
        </ChartFrame>
        <ChartFrame title="IRS migration AGI" testId="chart-migration">
          {migration.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={migration}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => formatMoney(v)} />
                <Tooltip formatter={(v: number) => formatMoney(v)} />
                <Bar dataKey="value" fill="#52525b" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>No IRS migration AGI yet.</EmptyState>
          )}
        </ChartFrame>
      </div>
      {jobRatio?.value != null ? (
        <p className="text-sm text-zinc-600">
          Inflow/outflow job ratio:{" "}
          <span className="num font-medium" title={jobRatio.retrieval_url ?? ""}>
            {formatCount(jobRatio.value, 2)}
          </span>
        </p>
      ) : null}
      {(pep.length > 1 || zillow.length > 1) && (
        <div className="flex flex-wrap gap-4" aria-hidden="true">
          {pep.length > 1 ? <Sparkline values={pep.map((r) => r.population)} label="Parish population" /> : null}
          {zillow.length > 1 ? <Sparkline values={zillow.map((r) => r.zori)} label="Zillow rent index, not a rent roll" /> : null}
        </div>
      )}
    </Section>
  );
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
      <svg width={width} height={height} data-testid="sparkline" className="text-zinc-800 dark:text-zinc-200">
        <polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.5" />
      </svg>
    </div>
  );
}
