import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, type Provenance } from "../api";

function Chip({ field }: { field: Provenance }) {
  const title = `status=${field.status} source=${field.source ?? "none"} as_of=${field.as_of ?? "none"}`;
  return (
    <span className="ml-1 border border-zinc-700 px-1 text-[10px] uppercase" title={title}>
      {field.status}
    </span>
  );
}

function Num({ label, value, title }: { label: string; value: string; title: string }) {
  return (
    <p className="num text-sm" title={title}>
      {label} {value}
    </p>
  );
}

export default function DealUnderwrite() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const deal = useQuery({ queryKey: ["deal", id], queryFn: () => api.deal(id) });
  const sim = useQuery({
    queryKey: ["sim", id],
    queryFn: () => api.simulation(id),
    enabled: Boolean(id),
  });
  const [price, setPrice] = useState("");
  const patch = useMutation({
    mutationFn: (next: string) => api.patchPrice(id, next),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["deal", id] }),
  });
  useEffect(() => {
    if (deal.data?.purchase_price) setPrice(deal.data.purchase_price);
  }, [deal.data?.purchase_price]);
  if (deal.isLoading || !deal.data) return <p className="p-3 text-sm">Loading underwrite…</p>;
  const d = deal.data;
  const derived = `derived; ${d.recommendation}`;
  const tornado = Array.isArray(sim.data?.tornado)
    ? (sim.data.tornado as { factor: string; swing: string }[]).map((row) => ({
        factor: row.factor,
        swing: Number(row.swing),
      }))
    : [];
  const irr = sim.data?.irr as { p10?: string; p50?: string; p90?: string } | undefined;

  return (
    <main className="grid grid-cols-3 gap-3 p-3 text-sm">
      <section>
        <h1 className="text-lg font-semibold">{d.name}</h1>
        <p className="text-base font-semibold" data-testid="subject-address">
          {d.subject_address}
        </p>
        <div className="print-stamp my-2 border-2 border-zinc-900 p-2 font-semibold" data-testid="confidence">
          {d.recommendation}
        </div>
        <p>
          {d.verified_count} of {d.verified_denominator} verified
        </p>
        <meter max={1} value={Number(d.confidence_weight)} />
        <h2 className="mt-3 font-semibold">Inputs</h2>
        {Object.entries(d.inputs).map(([key, field]) => (
          <p key={key} title={`${field.status} ${field.source ?? ""}`}>
            {key} {String(field.value)}
            <Chip field={field} />
          </p>
        ))}
        <label className="mt-2 block">
          Purchase price
          <input
            className="ml-2 border px-1"
            data-testid="purchase-price"
            value={price || d.purchase_price}
            onChange={(e) => setPrice(e.target.value)}
          />
        </label>
        <button
          className="mt-1 border px-2"
          data-testid="apply-price"
          onClick={() => patch.mutate(price || d.purchase_price)}
        >
          Apply
        </button>
      </section>
      <section>
        <h2 className="font-semibold">Outputs</h2>
        {d.mode === "INDICATIVE_ONLY" ? (
          <p className="text-xl font-bold" title={derived}>
            INDICATIVE_ONLY — verify: {d.blocking_unverified.join(", ")}
          </p>
        ) : (
          <p className="text-3xl font-bold" title={derived}>
            {d.max_supportable_price}
          </p>
        )}
        <Num label="Ask $/unit" value={d.price_per_unit} title={d.inputs.purchase_price.status} />
        <Num label="Stabilized NOI" value={d.noi_stabilized} title={derived} />
        <Num label="LTP" value={d.ltv_on_price} title={derived} />
        <Num label="LTC" value={d.ltc_on_total_cost} title={derived} />
        <Num label="LTV stab" value={d.ltv_on_stabilized_value} title={derived} />
        <Num label="DSCR min" value={d.dscr_min} title={derived} />
        <Num label="IRR" value={d.levered_irr} title={derived} />
        <Num label="EM" value={d.equity_multiple} title={derived} />
        <h3 className="mt-3 font-semibold">Scenario grid</h3>
        <table className="w-full text-xs">
          <thead>
            <tr>
              <th>Scenario</th>
              <th className="num">Max price</th>
              <th>Binding</th>
            </tr>
          </thead>
          <tbody>
            {d.scenarios.map((row) => (
              <tr key={row.name}>
                <td>{row.name}</td>
                <td className="num" title={row.mode}>
                  {row.max_price ?? row.mode}
                </td>
                <td>{row.binding_constraint}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <h3 className="mt-3 font-semibold">Monte Carlo IRR</h3>
        <ResponsiveContainer width="100%" height={160}>
          <BarChart
            data={[
              { name: "P10", v: Number(irr?.p10 ?? 0) },
              { name: "P50", v: Number(irr?.p50 ?? 0) },
              { name: "P90", v: Number(irr?.p90 ?? 0) },
            ]}
          >
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="name" />
            <YAxis />
            <Tooltip />
            <ReferenceLine y={0.15} stroke="#9b1c1c" />
            <Bar dataKey="v">
              <Cell fill="#3f3f46" />
              <Cell fill="#3f3f46" />
              <Cell fill="#3f3f46" />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
        <h3 className="mt-2 font-semibold">Tornado</h3>
        <ResponsiveContainer width="100%" height={140}>
          <BarChart data={tornado} layout="vertical">
            <XAxis type="number" />
            <YAxis type="category" dataKey="factor" width={80} />
            <Tooltip />
            <Bar dataKey="swing" fill="#3f3f46" />
          </BarChart>
        </ResponsiveContainer>
      </section>
      <section>
        <h2 className="font-semibold">Gates / conflicts</h2>
        <ul>
          {d.gates.map((g) => (
            <li key={g.gate} className={g.blocked ? "text-red-800" : "text-green-800"}>
              {g.gate}: {g.answer}
            </li>
          ))}
          {d.failures.map((item) => (
            <li key={item} className="text-red-800">
              {item}
            </li>
          ))}
          {d.conflicts.map((item) => (
            <li key={item} className="text-red-800">
              {item}
            </li>
          ))}
          {d.warnings.map((item) => (
            <li key={item} className="text-amber-800">
              {item}
            </li>
          ))}
        </ul>
        <p className="mt-2">{d.scorecard.display ?? "Scorecard hidden until evidenced factors exist"}</p>
      </section>
    </main>
  );
}
