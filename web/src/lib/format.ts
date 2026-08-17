/** Shared number formatting for analysis charts and tables. */

export function asNumber(raw: string | number | null | undefined): number | null {
  if (raw == null || raw === "") return null;
  const n = typeof raw === "number" ? raw : Number(raw);
  return Number.isFinite(n) ? n : null;
}

export function formatMoney(raw: string | number | null | undefined, digits = 0): string {
  const n = asNumber(raw);
  if (n == null) return "—";
  return n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: digits });
}

export function formatPercent(raw: string | number | null | undefined, digits = 0): string {
  const n = asNumber(raw);
  if (n == null) return "—";
  const pct = n > 0 && n <= 1 ? n * 100 : n;
  return `${pct.toFixed(digits)}%`;
}

export function formatCount(raw: string | number | null | undefined, digits = 0): string {
  const n = asNumber(raw);
  if (n == null) return "—";
  return n.toLocaleString("en-US", { maximumFractionDigits: digits });
}

export function formatRatio(raw: string | number | null | undefined, digits = 2): string {
  const n = asNumber(raw);
  if (n == null) return "—";
  return n.toFixed(digits);
}

export function formatWithMoe(
  value: string | number | null | undefined,
  moe: string | number | null | undefined,
  kind: "money" | "percent" | "count" = "count",
): string {
  const base =
    kind === "money" ? formatMoney(value) : kind === "percent" ? formatPercent(value) : formatCount(value);
  const m = asNumber(moe);
  if (m == null || base === "—") return base;
  const moeText =
    kind === "money" ? formatMoney(m) : kind === "percent" ? formatPercent(m) : formatCount(m);
  return `${base} ± ${moeText}`;
}

const MONEY = new Set([
  "acs_median_hh_income_renter",
  "acs_median_hh_income",
  "acs_median_gross_rent",
  "rent_to_income_gap",
  "hud_fmr_2br",
  "fmr_2br",
  "lihtc_max_rent_2br_60",
  "affordable_rent_30pct_renter_median",
]);

const PERCENT = new Set([
  "rent_burden_gt30",
  "rent_burden_gt50",
  "emp_construction_share",
  "acs_vacancy_rate",
  "renter_share",
]);

export function formatMetric(metric: string, raw: string | number | null | undefined): string {
  if (raw == null || raw === "") return "—";
  if (MONEY.has(metric)) return formatMoney(raw);
  if (PERCENT.has(metric)) return formatPercent(raw);
  return formatCount(raw);
}
