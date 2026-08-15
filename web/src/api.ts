export type Provenance = {
  value: string | number | null;
  status: "ASSUMED" | "ESTIMATED" | "VERIFIED";
  source: string | null;
  as_of: string | null;
};

export type DealListRow = {
  id: string;
  name: string;
  address: string;
  units: number;
  ask: string;
  price_per_unit: string;
  max_supportable_price: string | null;
  mode: string;
  recommendation: string;
  verified_count: number;
  verified_denominator: number;
  confidence_weight: string;
  delta_to_ask: string | null;
};

export type DealView = {
  name: string;
  address: string;
  subject_address: string;
  units: number;
  purchase_price: string;
  price_per_unit: string;
  mode: string;
  blocking_unverified: string[];
  recommendation: string;
  verified_count: number;
  verified_denominator: number;
  confidence_weight: string;
  max_supportable_price: string | null;
  binding_constraint: string | null;
  noi_stabilized: string;
  entry_cap: string;
  ltv_on_price: string;
  ltc_on_total_cost: string;
  ltv_on_stabilized_value: string;
  dscr_min: string;
  breakeven_occupancy: string;
  breakeven_margin: string;
  levered_irr: string;
  equity_multiple: string;
  failures: string[];
  warnings: string[];
  conflicts: string[];
  gates: { gate: string; answer: string; blocked: boolean }[];
  scorecard: { display: string; total: string | null };
  scenarios: { name: string; mode: string; max_price: string | null; binding_constraint: string | null }[];
  inputs: Record<string, Provenance>;
};

export type Observation = {
  metric_code: string;
  metric_name?: string;
  geo_type: string;
  geo_code: string;
  value: string | number | null;
  source_code: string;
  retrieved_at: string;
  retrieval_url: string;
};

export type MarketReportPayload = {
  market_id: string;
  subject_address: string;
  run_status: string;
  missing_credentials: string[];
  completeness: { overall_fraction: number };
  observations: Observation[];
};

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${path} ${res.status}`);
  return res.json() as Promise<T>;
}

export const api = {
  deals: () => getJson<{ deals: DealListRow[] }>("/v1/deals"),
  deal: (id: string) => getJson<DealView>(`/v1/deals/${id}`),
  patchPrice: async (id: string, purchase_price: string) => {
    const res = await fetch(`/v1/deals/${id}`, {
      method: "PATCH",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ purchase_price }),
    });
    if (!res.ok) throw new Error(`patch ${res.status}`);
    return res.json() as Promise<DealView>;
  },
  market: (id: string) => getJson<MarketReportPayload>(`/v1/markets/${id}/profile`),
  simulation: (id: string) => getJson<Record<string, unknown>>(`/v1/deals/${id}/simulation`),
};
