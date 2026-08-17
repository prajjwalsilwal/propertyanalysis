import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import { api, type DealView, type SimulationPayload } from "../api";
import { formatMoney, formatPercent, formatRatio } from "../lib/format";
import type { IndexedObservations } from "../lib/observations";
import { ChartFrame, EmptyState, Section, Stat } from "../ui";

export function CapitalSection({
  analysisId,
  underwrite,
  observations,
  comps,
  surveys,
  askPpu,
}: {
  analysisId: string;
  underwrite: DealView | null;
  observations: IndexedObservations;
  comps: { address?: string; sale_price?: string; units?: number; year_built?: number; price_per_unit?: string }[];
  surveys: { name?: string; rent_2br?: string; occupancy?: string }[];
  askPpu?: string | null;
}) {
  const sim = useQuery({
    queryKey: ["analysis-sim", analysisId],
    queryFn: () => api.analysisSimulation(analysisId),
    enabled: Boolean(analysisId && underwrite),
    retry: false,
  });

  if (!underwrite) {
    return (
      <Section id="section-capital" title="Capital" testId="section-capital">
        <EmptyState>Enter units, year built, and asking price to unlock underwriting charts.</EmptyState>
      </Section>
    );
  }

  const ask = Number(underwrite.purchase_price);
  const max = underwrite.max_supportable_price != null ? Number(underwrite.max_supportable_price) : null;
  const low = underwrite.conditional_price_low != null ? Number(underwrite.conditional_price_low) : null;
  const high = underwrite.conditional_price_high != null ? Number(underwrite.conditional_price_high) : null;
  const priceRows = [
    { name: "Ask", value: ask },
    { name: "Max", value: max },
    { name: "Cond. low", value: low },
    { name: "Cond. high", value: high },
  ].filter((r) => r.value != null && Number.isFinite(r.value)) as { name: string; value: number }[];

  const scenarios = (underwrite.scenarios ?? []).map((s) => ({
    name: s.name,
    max_price: s.max_price != null ? Number(s.max_price) : null,
    mode: s.mode,
  }));

  const monthly = (underwrite.monthly ?? []).map((r) => ({
    month: Number(r.month),
    occupancy: Number(r.occupancy),
    noi: Number(r.noi),
    debt_service: Number(r.debt_service),
    cash_flow: Number(r.cash_flow),
  }));
  const annual = (underwrite.annual ?? []).map((r) => ({
    year: Number(r.year),
    noi: Number(r.noi),
    debt_service: Number(r.debt_service),
    cash_flow: Number(r.cash_flow),
  }));

  const gates = underwrite.gates ?? [];
  const scorecardHidden = Boolean(underwrite.scorecard?.hidden) || !underwrite.scorecard?.rows?.length;
  const scoreRows = Array.isArray(underwrite.scorecard?.rows)
    ? (underwrite.scorecard.rows as { factor: string; rating?: string; weighted?: string }[]).map((r) => ({
        factor: r.factor,
        weighted: r.weighted != null ? Number(r.weighted) : 0,
      }))
    : [];

  const compScatter = comps
    .map((c) => {
      const ppu = c.price_per_unit != null ? Number(c.price_per_unit) : c.sale_price && c.units ? Number(c.sale_price) / c.units : NaN;
      return {
        name: c.address ?? "comp",
        year: c.year_built ?? null,
        ppu: Number.isFinite(ppu) ? ppu : null,
      };
    })
    .filter((c) => c.ppu != null && c.year != null) as { name: string; year: number; ppu: number }[];

  const askPpuN = askPpu != null ? Number(askPpu) : Number(underwrite.price_per_unit);
  const p75 = observations.all.find((o) => o.metric_code === "comp_ppu_p75");
  const surveyScatter = surveys
    .map((s) => ({
      name: s.name ?? "survey",
      rent: s.rent_2br != null ? Number(s.rent_2br) : null,
      occ: s.occupancy != null ? Number(s.occupancy) : null,
    }))
    .filter((s) => s.rent != null && s.occ != null) as { name: string; rent: number; occ: number }[];

  return (
    <Section id="section-capital" title="Capital" testId="section-capital">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Ask" value={formatMoney(underwrite.purchase_price)} title="asking price" />
        <Stat label="$/unit" value={formatMoney(underwrite.price_per_unit)} title="price per unit" />
        <Stat label="Max supportable" value={formatMoney(underwrite.max_supportable_price)} title={underwrite.binding_constraint ?? ""} />
        <Stat label="Entry cap" value={formatPercent(underwrite.entry_cap, 2)} title="entry cap" />
        <Stat label="Stabilized NOI" value={formatMoney(underwrite.noi_stabilized)} title="noi stabilized" />
        <Stat label="DSCR min" value={formatRatio(underwrite.dscr_min)} title="dscr" />
        <Stat label="Breakeven occ" value={formatPercent(underwrite.breakeven_occupancy, 1)} title="breakeven" />
        <Stat label="Levered IRR" value={formatPercent(underwrite.levered_irr, 1)} title="irr" />
      </div>
      {underwrite.call_sentence ? <p className="text-sm text-zinc-700 dark:text-zinc-300">{underwrite.call_sentence}</p> : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <ChartFrame title="Ask vs max vs conditional band" testId="chart-price-band">
          {priceRows.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={priceRows}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => formatMoney(v)} />
                <Tooltip formatter={(v: number) => formatMoney(v)} />
                <Bar dataKey="value" fill="#3f3f46" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>No price band yet.</EmptyState>
          )}
        </ChartFrame>
        <ChartFrame title="Scenario max prices" testId="chart-scenarios">
          {scenarios.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={scenarios}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => formatMoney(v)} />
                <Tooltip formatter={(v: number) => formatMoney(v)} />
                <Bar dataKey="max_price" fill="#52525b" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>No scenarios.</EmptyState>
          )}
        </ChartFrame>
        <ChartFrame title="Lease-up cash flow" testId="chart-lease-up" height={260}>
          {monthly.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={monthly}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="month" tick={{ fontSize: 10 }} />
                <YAxis yAxisId="left" tick={{ fontSize: 10 }} tickFormatter={(v) => formatMoney(v)} />
                <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 10 }} tickFormatter={(v) => formatPercent(v)} />
                <Tooltip />
                <Legend />
                <Bar yAxisId="left" dataKey="noi" fill="#a1a1aa" name="NOI" />
                <Line yAxisId="left" type="monotone" dataKey="debt_service" stroke="#18181b" name="Debt service" dot={false} />
                <Line yAxisId="left" type="monotone" dataKey="cash_flow" stroke="#166534" name="Cash flow" dot={false} />
                <Line yAxisId="right" type="monotone" dataKey="occupancy" stroke="#b45309" name="Occupancy" dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>Monthly cash flows not available.</EmptyState>
          )}
        </ChartFrame>
        <ChartFrame title="Annual cash flow" testId="chart-annual">
          {annual.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={annual}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="year" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => formatMoney(v)} />
                <Tooltip formatter={(v: number) => formatMoney(v)} />
                <Legend />
                <Bar dataKey="noi" fill="#71717a" />
                <Bar dataKey="debt_service" fill="#3f3f46" />
                <Bar dataKey="cash_flow" fill="#166534" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>Annual cash flows not available.</EmptyState>
          )}
        </ChartFrame>
      </div>

      <MonteCarloCharts sim={sim.data} error={sim.isError} />

      <div className="grid gap-4 lg:grid-cols-2">
        <ChartFrame title="Gates" testId="chart-gates" height={200}>
          {gates.length ? (
            <ul className="space-y-1 text-sm">
              {gates.map((g) => (
                <li key={g.gate} className={g.blocked ? "text-red-800 dark:text-red-300" : "text-emerald-800 dark:text-emerald-300"}>
                  {g.gate}: {g.answer}
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState>No gates.</EmptyState>
          )}
        </ChartFrame>
        <ChartFrame title="Scorecard" testId="chart-scorecard" height={200}>
          {scorecardHidden ? (
            <EmptyState>Scorecard hidden until evidenced factors exist</EmptyState>
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={scoreRows} layout="vertical" margin={{ left: 80 }}>
                <XAxis type="number" tick={{ fontSize: 10 }} />
                <YAxis type="category" dataKey="factor" width={90} tick={{ fontSize: 10 }} />
                <Tooltip />
                <Bar dataKey="weighted" fill="#52525b" />
              </BarChart>
            </ResponsiveContainer>
          )}
        </ChartFrame>
        <ChartFrame title="Sale comps $/unit vs year built" testId="chart-comps">
          {compScatter.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <ScatterChart>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis type="number" dataKey="year" name="Year" tick={{ fontSize: 11 }} domain={["dataMin-2", "dataMax+2"]} />
                <YAxis type="number" dataKey="ppu" name="$/unit" tick={{ fontSize: 11 }} tickFormatter={(v) => formatMoney(v)} />
                <ZAxis range={[60, 60]} />
                <Tooltip cursor={{ strokeDasharray: "3 3" }} />
                <Scatter data={compScatter} fill="#3f3f46" />
                {Number.isFinite(askPpuN) ? <ReferenceLine y={askPpuN} stroke="#dc2626" label="Ask $/unit" /> : null}
                {p75?.value != null ? <ReferenceLine y={Number(p75.value)} stroke="#b45309" label="Comp P75" /> : null}
              </ScatterChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>Add sale comps to plot $/unit.</EmptyState>
          )}
        </ChartFrame>
        <ChartFrame title="Rent survey vs occupancy" testId="chart-surveys">
          {surveyScatter.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <ScatterChart>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis type="number" dataKey="occ" name="Occupancy" tick={{ fontSize: 11 }} domain={[0, 1]} />
                <YAxis type="number" dataKey="rent" name="2BR rent" tick={{ fontSize: 11 }} tickFormatter={(v) => formatMoney(v)} />
                <Tooltip />
                <Scatter data={surveyScatter} fill="#52525b" />
              </ScatterChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>Add rent surveys to plot.</EmptyState>
          )}
        </ChartFrame>
      </div>
    </Section>
  );
}

function MonteCarloCharts({ sim, error }: { sim?: SimulationPayload; error: boolean }) {
  if (error) {
    return (
      <div className="grid gap-4 lg:grid-cols-2">
        <EmptyState>Monte Carlo unavailable until deal inputs are complete.</EmptyState>
      </div>
    );
  }
  if (!sim) return null;
  const irr = [
    { name: "P10", v: Number(sim.irr.p10) },
    { name: "P50", v: Number(sim.irr.p50) },
    { name: "P90", v: Number(sim.irr.p90) },
  ];
  const tornado = sim.tornado.map((row) => ({ factor: row.factor, swing: Number(row.swing) }));
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <ChartFrame title="Monte Carlo IRR" testId="chart-mc-irr">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={irr}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="name" />
            <YAxis tickFormatter={(v) => formatPercent(v, 0)} />
            <Tooltip formatter={(v: number) => formatPercent(v, 1)} />
            <ReferenceLine y={0.15} stroke="#9b1c1c" />
            <Bar dataKey="v">
              <Cell fill="#3f3f46" />
              <Cell fill="#3f3f46" />
              <Cell fill="#3f3f46" />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </ChartFrame>
      <ChartFrame title="Tornado (IRR swing)" testId="chart-tornado">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={tornado} layout="vertical" margin={{ left: 60 }}>
            <XAxis type="number" tickFormatter={(v) => formatPercent(v, 0)} />
            <YAxis type="category" dataKey="factor" width={70} tick={{ fontSize: 11 }} />
            <Tooltip formatter={(v: number) => formatPercent(v, 1)} />
            <Bar dataKey="swing" fill="#3f3f46" />
          </BarChart>
        </ResponsiveContainer>
      </ChartFrame>
      <p className="text-sm text-zinc-600 lg:col-span-2">
        P(clearing hurdle): {formatPercent(sim.probability_of_clearing_hurdle, 0)} · runs {sim.runs}
      </p>
    </div>
  );
}
