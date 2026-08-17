/** Index and query analysis observations for charts. */

export type ObsRow = {
  metric_code: string;
  geo_type: string;
  geo_code: string;
  value: string | number | null;
  moe?: string | number | null;
  period_end?: string | null;
  period_start?: string | null;
  vintage?: string | null;
  retrieval_url?: string | null;
  retrieved_at?: string | null;
  source_code?: string | null;
  value_text?: string | null;
  subject_address?: string | null;
};

export type GeoKey = "1mi" | "3mi" | "5mi" | "tract" | "county";

export const SNAPSHOT_GEOS: GeoKey[] = ["1mi", "3mi", "5mi", "tract", "county"];

export const GEO_LABELS: Record<GeoKey, string> = {
  "1mi": "1 mile",
  "3mi": "3 miles",
  "5mi": "5 miles",
  tract: "this tract",
  county: "parish",
};

export type IndexedObservations = {
  byKey: Map<string, ObsRow[]>;
  all: ObsRow[];
};

function keyOf(metric: string, geoType: string, geoCode: string): string {
  return `${metric}|${geoType}|${geoCode}`;
}

export function indexObservations(rows: ObsRow[]): IndexedObservations {
  const byKey = new Map<string, ObsRow[]>();
  for (const row of rows) {
    const k = keyOf(row.metric_code, row.geo_type, row.geo_code);
    const bucket = byKey.get(k);
    if (bucket) bucket.push(row);
    else byKey.set(k, [row]);
  }
  for (const bucket of byKey.values()) {
    bucket.sort((a, b) => String(a.period_end ?? "").localeCompare(String(b.period_end ?? "")));
  }
  return { byKey, all: rows };
}

export function pickObs(
  index: IndexedObservations | ObsRow[],
  metric: string,
  geo: GeoKey,
): ObsRow | undefined {
  const idx = Array.isArray(index) ? indexObservations(index) : index;
  if (geo === "1mi" || geo === "3mi" || geo === "5mi") {
    const rows = idx.byKey.get(keyOf(metric, "ring", geo)) ?? [];
    return rows.length ? rows[rows.length - 1] : undefined;
  }
  const geoType = geo === "tract" ? "tract" : "county";
  let latest: ObsRow | undefined;
  for (const [k, bucket] of idx.byKey) {
    if (!k.startsWith(`${metric}|${geoType}|`)) continue;
    const row = bucket[bucket.length - 1];
    if (!latest) latest = row;
    else if (String(row.period_end ?? "") >= String(latest.period_end ?? "")) latest = row;
  }
  return latest;
}

export function seriesFor(
  index: IndexedObservations | ObsRow[],
  metric: string,
  geoType: string,
  geoCode?: string,
): { period: string; value: number; moe: number | null }[] {
  const idx = Array.isArray(index) ? indexObservations(index) : index;
  const rows = idx.all.filter((o) => {
    if (o.metric_code !== metric || o.geo_type !== geoType) return false;
    if (geoCode != null && o.geo_code !== geoCode) return false;
    return o.value != null && o.value !== "";
  });
  rows.sort((a, b) => String(a.period_end ?? "").localeCompare(String(b.period_end ?? "")));
  return rows
    .map((o) => ({
      period: String(o.period_end ?? o.vintage ?? ""),
      value: Number(o.value),
      moe: o.moe != null && o.moe !== "" ? Number(o.moe) : null,
    }))
    .filter((r) => Number.isFinite(r.value));
}

export function ringLadder(
  index: IndexedObservations | ObsRow[],
  metric: string,
): { geo: GeoKey; label: string; value: number | null; moe: number | null; title: string }[] {
  const idx = Array.isArray(index) ? indexObservations(index) : index;
  return SNAPSHOT_GEOS.map((geo) => {
    const obs = pickObs(idx, metric, geo);
    const value = obs?.value != null && obs.value !== "" ? Number(obs.value) : null;
    const moe = obs?.moe != null && obs.moe !== "" ? Number(obs.moe) : null;
    const title = [
      obs?.source_code,
      obs?.retrieval_url,
      obs?.retrieved_at,
      obs?.vintage,
      moe != null ? `moe=${moe}` : null,
    ]
      .filter(Boolean)
      .join(" · ");
    return {
      geo,
      label: GEO_LABELS[geo],
      value: value != null && Number.isFinite(value) ? value : null,
      moe: moe != null && Number.isFinite(moe) ? moe : null,
      title: title || "no provenance",
    };
  });
}

export function withMoe(value: number | null, moe: number | null): { value: number; err: number } | null {
  if (value == null || !Number.isFinite(value)) return null;
  return { value, err: moe != null && Number.isFinite(moe) ? moe : 0 };
}

export function groupByValueText(
  index: IndexedObservations | ObsRow[],
  metric: string,
  geoType = "county",
): { name: string; value: number }[] {
  const idx = Array.isArray(index) ? indexObservations(index) : index;
  const out: { name: string; value: number }[] = [];
  for (const row of idx.all) {
    if (row.metric_code !== metric || row.geo_type !== geoType) continue;
    const n = Number(row.value);
    if (!Number.isFinite(n)) continue;
    out.push({ name: String(row.value_text ?? row.geo_code), value: n });
  }
  return out.sort((a, b) => b.value - a.value);
}
