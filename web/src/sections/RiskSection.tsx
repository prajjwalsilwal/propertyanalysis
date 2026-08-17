import {
  PolarAngleAxis,
  PolarGrid,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
} from "recharts";
import { formatCount, formatMoney } from "../lib/format";
import type { IndexedObservations } from "../lib/observations";
import { ChartFrame, EmptyState, Section, Stat } from "../ui";

function latest(index: IndexedObservations, code: string) {
  const rows = index.all.filter((o) => o.metric_code === code);
  return rows[rows.length - 1];
}

export function RiskSection({ index }: { index: IndexedObservations }) {
  const altHazards = [
    { key: "Hurricane", codes: ["nri_hurricane_risk_index"] },
    { key: "Strong wind", codes: ["nri_strong_wind_risk_index"] },
    { key: "Coastal flood", codes: ["nri_coastal_flood_risk_index"] },
    { key: "Riverine flood", codes: ["nri_riverine_flood_risk_index"] },
  ];
  const radar = altHazards
    .map((h) => {
      const obs = h.codes.map((c) => latest(index, c)).find(Boolean);
      return { hazard: h.key, score: obs?.value != null ? Number(obs.value) : null };
    })
    .filter((h) => h.score != null) as { hazard: string; score: number }[];

  const nriRating = latest(index, "nri_rating");
  const nriScore = latest(index, "nri_score");
  const floodZone = latest(index, "flood_zone");
  const sfha = latest(index, "flood_sfha");
  const nfipRate = latest(index, "nfip_claims_per_100_policies");
  const nfipAvg = latest(index, "nfip_avg_claim");
  const disasters = latest(index, "fema_disaster_count");
  const elevation = latest(index, "elevation_ft");
  const noaa = latest(index, "noaa_damage_property_usd");
  const echo = latest(index, "echo_facility_count_3mi");
  const echoMajor = latest(index, "echo_major_source_count_3mi");
  const echoTri = latest(index, "echo_tri_reporter_count_3mi");

  return (
    <Section id="section-risk" title="Risk" testId="section-risk">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="NRI rating" value={String(nriRating?.value_text ?? nriRating?.value ?? "—")} title={nriRating?.retrieval_url ?? ""} />
        <Stat label="NRI score" value={formatCount(nriScore?.value ?? null, 1)} title={nriScore?.retrieval_url ?? ""} />
        <Stat label="Flood zone" value={String(floodZone?.value_text ?? floodZone?.value ?? "—")} title={floodZone?.retrieval_url ?? ""} />
        <Stat label="SFHA" value={sfha?.value != null ? (Number(sfha.value) ? "Yes" : "No") : "—"} title={sfha?.retrieval_url ?? ""} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <ChartFrame title="NRI hazard scores" testId="chart-nri-radar" height={280}>
          {radar.length >= 3 ? (
            <ResponsiveContainer width="100%" height="100%">
              <RadarChart data={radar}>
                <PolarGrid />
                <PolarAngleAxis dataKey="hazard" tick={{ fontSize: 11 }} />
                <Tooltip />
                <Radar dataKey="score" stroke="#18181b" fill="#a1a1aa" fillOpacity={0.45} />
              </RadarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState>Need at least three NRI hazard scores for a radar.</EmptyState>
          )}
        </ChartFrame>
        <div className="grid gap-3 sm:grid-cols-2">
          <Stat label="NFIP claims / 100 policies" value={formatCount(nfipRate?.value ?? null, 1)} title={nfipRate?.retrieval_url ?? ""} />
          <Stat label="NFIP avg claim" value={formatMoney(nfipAvg?.value ?? null)} title={nfipAvg?.retrieval_url ?? ""} />
          <Stat label="FEMA disasters" value={formatCount(disasters?.value ?? null)} title={disasters?.retrieval_url ?? ""} />
          <Stat label="Elevation (ft)" value={formatCount(elevation?.value ?? null, 0)} title={elevation?.retrieval_url ?? ""} />
          <Stat label="NOAA property damage" value={formatMoney(noaa?.value ?? null)} title={noaa?.retrieval_url ?? ""} />
          <Stat label="ECHO facilities 3mi" value={formatCount(echo?.value ?? null)} title={echo?.retrieval_url ?? ""} />
          <Stat label="ECHO major sources" value={formatCount(echoMajor?.value ?? null)} title={echoMajor?.retrieval_url ?? ""} />
          <Stat label="ECHO TRI reporters" value={formatCount(echoTri?.value ?? null)} title={echoTri?.retrieval_url ?? ""} />
        </div>
      </div>
    </Section>
  );
}
