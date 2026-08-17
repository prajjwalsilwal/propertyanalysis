import {
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  ErrorBar,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatMoney, formatPercent } from "../lib/format";
import { GEO_LABELS, pickObs, ringLadder, SNAPSHOT_GEOS, type IndexedObservations } from "../lib/observations";
import { ChartFrame, EmptyState, Section } from "../ui";

export function RentsSection({
  index,
  inPlaceRent,
}: {
  index: IndexedObservations;
  inPlaceRent?: string | null;
}) {
  const ladder = SNAPSHOT_GEOS.map((geo) => {
    const rent = pickObs(index, "acs_median_gross_rent", geo);
    const afford = pickObs(index, "affordable_rent_30pct_renter_median", geo);
    const fmr = pickObs(index, "fmr_2br", geo) ?? pickObs(index, "hud_fmr_2br", geo);
    const safmr = pickObs(index, "hud_safmr_2br", geo);
    const lihtc50 = pickObs(index, "lihtc_max_rent_2br_50", geo);
    const lihtc60 = pickObs(index, "lihtc_max_rent_2br_60", geo);
    const lihtc80 = pickObs(index, "lihtc_max_rent_2br_80", geo);
    return {
      name: GEO_LABELS[geo],
      typical: rent?.value != null ? Number(rent.value) : null,
      afford: afford?.value != null ? Number(afford.value) : null,
      fmr: fmr?.value != null ? Number(fmr.value) : null,
      safmr: safmr?.value != null ? Number(safmr.value) : null,
      lihtc50: lihtc50?.value != null ? Number(lihtc50.value) : null,
      lihtc60: lihtc60?.value != null ? Number(lihtc60.value) : null,
      lihtc80: lihtc80?.value != null ? Number(lihtc80.value) : null,
    };
  }).filter((row) =>
    [row.typical, row.afford, row.fmr, row.safmr, row.lihtc50, row.lihtc60, row.lihtc80].some(
      (v) => v != null && !Number.isNaN(v),
    ),
  );

  const burden = SNAPSHOT_GEOS.map((geo) => {
    const b30 = pickObs(index, "acs_rent_burden_30_34", geo);
    const b35 = pickObs(index, "acs_rent_burden_35_39", geo);
    const b40 = pickObs(index, "acs_rent_burden_40_49", geo);
    const b50 = pickObs(index, "acs_rent_burden_50_plus", geo);
    return {
      name: GEO_LABELS[geo],
      "30-34%": b30?.value != null ? Number(b30.value) : 0,
      "35-39%": b35?.value != null ? Number(b35.value) : 0,
      "40-49%": b40?.value != null ? Number(b40.value) : 0,
      "50%+": b50?.value != null ? Number(b50.value) : 0,
    };
  }).filter((row) => row["30-34%"] + row["35-39%"] + row["40-49%"] + row["50%+"] > 0);

  const ringMetrics = [
    { code: "renter_share", label: "Renter share", kind: "percent" as const },
    { code: "rent_burden_gt30", label: "Burden >30%", kind: "percent" as const },
    { code: "acs_vacancy_rate", label: "Vacancy", kind: "percent" as const },
    { code: "acs_median_gross_rent", label: "Median rent", kind: "money" as const },
    { code: "acs_median_hh_income_renter", label: "Renter income", kind: "money" as const },
  ];

  const subject = inPlaceRent ? Number(inPlaceRent) : null;

  return (
    <Section id="section-rents" title="Rents & affordability" testId="section-rents">
      <div className="grid gap-4 lg:grid-cols-2">
        <ChartFrame title="Rent ladder" testId="chart-rent-ladder" height={280}>
          {ladder.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={ladder}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} interval={0} />
                <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => formatMoney(v)} />
                <Tooltip formatter={(v: number) => formatMoney(v)} />
                <Legend />
                <Line type="monotone" dataKey="typical" name="Typical rent" stroke="#18181b" connectNulls />
                <Line type="monotone" dataKey="afford" name="30% of income" stroke="#71717a" connectNulls />
                <Line type="monotone" dataKey="fmr" name="FMR 2BR" stroke="#3f3f46" connectNulls />
                <Line type="monotone" dataKey="safmr" name="SAFMR 2BR" stroke="#a1a1aa" strokeDasharray="4 2" connectNulls />
                <Line type="monotone" dataKey="lihtc50" name="LIHTC 50%" stroke="#b45309" connectNulls />
                <Line type="monotone" dataKey="lihtc60" name="LIHTC 60%" stroke="#92400e" connectNulls />
                <Line type="monotone" dataKey="lihtc80" name="LIHTC 80%" stroke="#78350f" connectNulls />
                {subject != null && Number.isFinite(subject) ? (
                  <ReferenceLine y={subject} stroke="#dc2626" label="In-place" />
                ) : null}
              </ComposedChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>No rent ladder observations yet.</EmptyState>
          )}
        </ChartFrame>
        <ChartFrame title="Rent burden bins" testId="chart-rent-burden" height={280}>
          {burden.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={burden}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend />
                <Bar dataKey="30-34%" stackId="a" fill="#d4d4d8" />
                <Bar dataKey="35-39%" stackId="a" fill="#a1a1aa" />
                <Bar dataKey="40-49%" stackId="a" fill="#71717a" />
                <Bar dataKey="50%+" stackId="a" fill="#3f3f46" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>No ACS rent-burden bins.</EmptyState>
          )}
        </ChartFrame>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {ringMetrics.map((metric) => {
          const data = ringLadder(index, metric.code)
            .filter((r) => r.value != null)
            .map((r) => ({
              name: r.label,
              value: r.value as number,
              err: r.moe ?? 0,
              title: r.title,
            }));
          return (
            <ChartFrame key={metric.code} title={metric.label} testId={`chart-ring-${metric.code}`} height={180}>
              {data.length ? (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data}>
                    <XAxis dataKey="name" tick={{ fontSize: 10 }} />
                    <YAxis
                      tick={{ fontSize: 10 }}
                      tickFormatter={(v) => (metric.kind === "money" ? formatMoney(v) : formatPercent(v))}
                    />
                    <Tooltip
                      formatter={(v: number) => (metric.kind === "money" ? formatMoney(v) : formatPercent(v))}
                    />
                    <Bar dataKey="value" fill="#52525b">
                      <ErrorBar dataKey="err" width={4} strokeWidth={1} stroke="#18181b" />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <EmptyState>No ring values.</EmptyState>
              )}
            </ChartFrame>
          );
        })}
      </div>
    </Section>
  );
}
