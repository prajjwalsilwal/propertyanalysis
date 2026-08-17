import { describe, expect, it } from "vitest";
import { formatMoney, formatPercent, formatWithMoe } from "./format";
import { indexObservations, pickObs, ringLadder, seriesFor } from "./observations";

const FIXTURE = [
  {
    metric_code: "pep_population",
    geo_type: "county",
    geo_code: "22019",
    value: "200000",
    period_end: "2020-07-01",
    retrieval_url: "https://example.test/pep",
  },
  {
    metric_code: "pep_population",
    geo_type: "county",
    geo_code: "22019",
    value: "208000",
    period_end: "2024-07-01",
    retrieval_url: "https://example.test/pep",
  },
  {
    metric_code: "acs_median_gross_rent",
    geo_type: "ring",
    geo_code: "1mi",
    value: "900",
    moe: "40",
    retrieval_url: "https://example.test/acs",
    source_code: "census_acs",
  },
  {
    metric_code: "acs_median_gross_rent",
    geo_type: "county",
    geo_code: "22019",
    value: "950",
    moe: "25",
    retrieval_url: "https://example.test/acs",
    source_code: "census_acs",
  },
];

describe("format", () => {
  it("formats money and percent", () => {
    expect(formatMoney("1250.4")).toBe("$1,250");
    expect(formatPercent("0.32")).toBe("32%");
    expect(formatWithMoe("900", "40", "money")).toContain("±");
  });
});

describe("observations", () => {
  it("indexes series by period_end", () => {
    const idx = indexObservations(FIXTURE);
    const series = seriesFor(idx, "pep_population", "county");
    expect(series).toHaveLength(2);
    expect(series[0].value).toBe(200000);
    expect(series[1].value).toBe(208000);
  });

  it("builds a ring ladder with moe titles", () => {
    const ladder = ringLadder(FIXTURE, "acs_median_gross_rent");
    expect(ladder[0].geo).toBe("1mi");
    expect(ladder[0].value).toBe(900);
    expect(ladder[0].moe).toBe(40);
    expect(ladder[0].title).toContain("https://example.test/acs");
    expect(pickObs(FIXTURE, "acs_median_gross_rent", "county")?.value).toBe("950");
  });
});
