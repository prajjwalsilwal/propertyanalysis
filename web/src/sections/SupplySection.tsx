import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatCount, formatPercent } from "../lib/format";
import { pickObs, ringLadder, seriesFor, type IndexedObservations } from "../lib/observations";
import { ChartFrame, EmptyState, Section, Stat } from "../ui";

export function SupplySection({ index }: { index: IndexedObservations }) {
  const bps = seriesFor(index, "bps_mf_units", "county").map((r) => ({
    year: r.period.slice(0, 4),
    permits: r.value,
  }));
  const supplyPct = index.all.find((o) => o.metric_code === "supply_pct_renter_stock_t36m");
  const structure = [
    { name: "5-9", value: Number(pickObs(index, "acs_units_5_9", "county")?.value ?? NaN) },
    { name: "10-19", value: Number(pickObs(index, "acs_units_10_19", "county")?.value ?? NaN) },
    { name: "20-49", value: Number(pickObs(index, "acs_units_20_49", "county")?.value ?? NaN) },
    { name: "50+", value: Number(pickObs(index, "acs_units_50_plus", "county")?.value ?? NaN) },
  ].filter((r) => Number.isFinite(r.value));
  const built = [
    { name: "2020+", value: Number(pickObs(index, "acs_built_2020_later", "county")?.value ?? NaN) },
    { name: "2010-19", value: Number(pickObs(index, "acs_built_2010_2019", "county")?.value ?? NaN) },
    { name: "2000-09", value: Number(pickObs(index, "acs_built_2000_2009", "county")?.value ?? NaN) },
  ].filter((r) => Number.isFinite(r.value));

  const lihtcRing = ringLadder(index, "lihtc_units_per_100_renter_units")
    .filter((r) => r.value != null)
    .map((r) => ({ name: r.label, value: r.value as number }));
  const subsidized = index.all.find((o) => o.metric_code === "subsidized_units");
  const expiring = index.all.find((o) => o.metric_code === "units_expiring_within_5yr");
  const usda = index.all.find((o) => o.metric_code === "usda_515_units");
  const pipeline = index.all.find((o) => o.metric_code === "lihtc_pipeline_units_3mi");

  return (
    <Section id="section-supply" title="Supply & subsidy" testId="section-supply">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat
          label="Supply % of renter stock (T36m)"
          value={formatPercent(supplyPct?.value ?? null, 1)}
          title={supplyPct?.retrieval_url ?? ""}
        />
        <Stat label="Subsidized units" value={formatCount(subsidized?.value ?? null)} title={subsidized?.retrieval_url ?? ""} />
        <Stat label="Expiring ≤5yr" value={formatCount(expiring?.value ?? null)} title={expiring?.retrieval_url ?? ""} />
        <Stat label="USDA 515 units" value={formatCount(usda?.value ?? null)} title={usda?.retrieval_url ?? ""} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <ChartFrame title="Multifamily permits (BPS)" testId="chart-bps">
          {bps.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={bps}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="year" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip formatter={(v: number) => formatCount(v)} />
                <Bar dataKey="permits" fill="#3f3f46" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>No BPS permit series.</EmptyState>
          )}
        </ChartFrame>
        <ChartFrame title="Units in structure" testId="chart-structure">
          {structure.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={structure}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip formatter={(v: number) => formatCount(v)} />
                <Bar dataKey="value" fill="#52525b" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>No ACS structure bins.</EmptyState>
          )}
        </ChartFrame>
        <ChartFrame title="Year built (recent)" testId="chart-year-built">
          {built.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={built}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip formatter={(v: number) => formatCount(v)} />
                <Legend />
                <Bar dataKey="value" fill="#71717a" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>No ACS year-built bins.</EmptyState>
          )}
        </ChartFrame>
        <ChartFrame title="LIHTC units / 100 renter units" testId="chart-lihtc-ring">
          {lihtcRing.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={lihtcRing}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip formatter={(v: number) => formatCount(v, 1)} />
                <Bar dataKey="value" fill="#a16207" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>No LIHTC ring concentration.</EmptyState>
          )}
        </ChartFrame>
      </div>
      {pipeline?.value != null ? (
        <p className="text-sm text-zinc-600">
          LIHTC pipeline within 3mi:{" "}
          <span className="num font-medium" title={pipeline.retrieval_url ?? ""}>
            {formatCount(pipeline.value)}
          </span>
        </p>
      ) : null}
    </Section>
  );
}
