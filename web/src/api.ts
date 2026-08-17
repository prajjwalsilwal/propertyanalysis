export type Provenance = {
  value: string | number | null;
  status: "ASSUMED" | "ESTIMATED" | "VERIFIED" | "SUBJECTIVE" | "ASSERTED_UNVERIFIED";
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

export type CashFlowMonth = {
  month: string;
  occupancy: string;
  egi: string;
  opex: string;
  noi: string;
  debt_service: string;
  cash_flow: string;
};

export type CashFlowYear = {
  year: string;
  noi: string;
  debt_service: string;
  cash_flow: string;
};

export type SimulationPayload = {
  runs: number;
  probability_of_clearing_hurdle: number;
  irr: { p10: string; p50: string; p90: string };
  em: { p10: string; p50: string; p90: string };
  dscr_min: { p10: string; p50: string; p90: string };
  tornado: { factor: string; swing: string; low_irr: string; high_irr: string; base_irr: string }[];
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
  conditional_on?: string[] | null;
  conditional_price_low?: string | null;
  conditional_price_high?: string | null;
  binding_constraint_low?: string | null;
  binding_constraint_high?: string | null;
  call_sentence?: string | null;
  noi_current?: string;
  noi_stabilized: string;
  entry_cap: string;
  exit_cap?: string;
  ltv_on_price: string;
  ltc_on_total_cost: string;
  ltv_on_stabilized_value: string;
  annual_debt_service?: string;
  debt_yield_current?: string;
  debt_yield_stabilized?: string;
  dscr_min: string;
  breakeven_occupancy: string;
  breakeven_margin: string;
  equity_required?: string;
  levered_irr: string;
  unlevered_irr?: string;
  equity_multiple: string;
  peak_equity?: string;
  coc?: string[];
  monthly?: CashFlowMonth[];
  annual?: CashFlowYear[];
  failures: string[];
  warnings: string[];
  conflicts: string[];
  gates: { gate: string; answer: string; blocked: boolean }[];
  scorecard: { display: string; total: string | null; hidden?: boolean; rows?: unknown[] };
  scenarios: {
    name: string;
    mode: string;
    max_price: string | null;
    binding_constraint: string | null;
    opex_scale?: string | null;
    exit_cap?: string | null;
    ltp?: string | null;
    conditional_on?: string[];
  }[];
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
  simulation: (id: string) => getJson<SimulationPayload>(`/v1/deals/${id}/simulation`),
  analysisSimulation: (id: string) => getJson<SimulationPayload>(`/v1/analyses/${id}/simulation`),
  createAnalysis: async (body: {
    address: string;
    units?: number;
    year_built?: number;
    asking_price?: string;
    current_occupancy?: string;
    in_place_rent_2br?: string;
  }) => {
    const res = await fetch("/v1/analyses", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`create analysis ${res.status}`);
    return res.json() as Promise<{ analysis_id: string; status: string }>;
  },
  analysis: (id: string) =>
    getJson<{
      analysis_id: string;
      status: string;
      address: string;
      error: string | null;
      result: AnalysisResult | null;
      events: AnalysisEvent[];
      comps?: { address?: string; sale_price?: string; units?: number; year_built?: number; price_per_unit?: string }[];
      comp_surveys?: { name?: string; rent_2br?: string; occupancy?: string }[];
      in_place_rent_2br?: string | null;
      current_occupancy?: string | null;
    }>(`/v1/analyses/${id}`),
  analyses: () =>
    getJson<{
      analyses: { analysis_id: string; address: string; status: string; created_at: string }[];
    }>("/v1/analyses"),
  analysisDiff: (a: string, b: string) =>
    getJson<{ readout_changed: boolean; text_a: string; text_b: string }>(`/v1/analyses/${a}/diff/${b}`),
  putParcelFacts: async (
    id: string,
    facts: {
      field_code: string;
      value: string;
      source_url: string;
      source_name: string;
      retrieved_date: string;
      entered_by: string;
    }[],
  ) => {
    const res = await fetch(`/v1/analyses/${id}/parcel-facts`, {
      method: "PUT",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ facts }),
    });
    if (!res.ok) throw new Error(`parcel-facts ${res.status}`);
    return res.json() as Promise<{ facts: typeof facts; memo: MemoView; result: AnalysisResult }>;
  },
  postComp: async (
    id: string,
    body: {
      address: string;
      sale_date: string;
      sale_price: string;
      units: number;
      year_built?: number;
      noi?: string;
      source_url: string;
      source_name: string;
      retrieved_date: string;
      entered_by: string;
    },
  ) => {
    const res = await fetch(`/v1/analyses/${id}/comps`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`comps ${res.status}`);
    return res.json() as Promise<{ comps: unknown[]; memo: MemoView; result: AnalysisResult }>;
  },
  postCompSurvey: async (
    id: string,
    body: {
      name: string;
      address: string;
      units?: number;
      year_built?: number;
      rent_studio?: string;
      rent_1br?: string;
      rent_2br?: string;
      rent_3br?: string;
      concessions?: string;
      occupancy?: string;
      survey_date: string;
      source_url: string;
      source_name: string;
      retrieved_date: string;
      entered_by: string;
    },
  ) => {
    const res = await fetch(`/v1/analyses/${id}/comp-surveys`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`comp-surveys ${res.status}`);
    return res.json() as Promise<{ comp_surveys: unknown[]; memo: MemoView; result: AnalysisResult }>;
  },
  patchAnalysis: async (
    id: string,
    body: {
      in_place_rent_2br?: string;
      current_occupancy?: string;
      hold_years?: number;
    },
  ) => {
    const res = await fetch(`/v1/analyses/${id}`, {
      method: "PATCH",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`analysis patch ${res.status}`);
    return res.json() as Promise<unknown>;
  },
};

export type AnalysisEvent = {
  stage: string;
  label: string;
  status: string;
  elapsed_ms: number;
  detail: string | null;
};

export type AnalysisResult = {
  verdict: {
    recommendation: string;
    mode: string;
    max_supportable_price: string | null;
    blocking_unverified: string[];
    findings: { severity: string; sentence: string; rule_code: string }[];
  };
  memo?: MemoView;
  readout: { text: string; sections: Record<string, string> };
  adapter_runs: { adapter: string; status: string; error: string | null; rows_written: number }[];
  observations: {
    metric_code: string;
    geo_type: string;
    geo_code: string;
    value: string | null;
    moe: string | null;
    source_code: string;
    retrieved_at: string;
    retrieval_url: string;
    vintage: string;
    value_text?: string | null;
    period_end?: string | null;
    period_start?: string | null;
  }[];
  underwrite: DealView | null;
};

export type MemoView = {
  decision: string;
  ask: string | null;
  cannot_buy: string[];
  posture: string;
  headline: string;
  why: string;
  findings: { severity: string; sentence: string; rule_code: string }[];
  checklist: { id: string; title: string; ask_who: string; unlocks: string }[];
  next_documents: string[];
  worth_checking: { severity: string; sentence: string; rule_code: string }[];
  engine_notes: string[];
  snapshot: {
    metric: string;
    label: string;
    cells: Record<string, { value: string | null; title: string | null }>;
  }[];
  risks: string[];
  gaps: string[];
};
