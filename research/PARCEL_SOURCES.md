# Parcel sources — Calcasieu Parish (research only)

This pass does **not** ship a parcel adapter. Manual `deal.parcel_facts` entry with five-field provenance is the product. Automation waits on a documented, terms-respecting endpoint.

## Protocol

1. Identify the parish assessor and clerk of court of record.
2. Confirm whether a public ArcGIS FeatureServer, REST assessor, or bulk file exists **without** violating terms of use or wrapping a login wall.
3. Save one real request (URL, HTTP status, field list) under `research/samples/`.
4. Map fields to `parcel_id`, `assessed_value_total`, `assessed_land`, `assessed_improvement`, `lot_size_acres`, `zoning`, `current_tax_bill`, `last_sale_date`, `last_sale_price`, `legal_description`, `lura_recorded`, `lura_document_ref`.
5. Only then write an adapter. A 200 that still requires a session cookie is `BLOCKED_EXTERNAL`, not a scrape.

## Calcasieu

| Office | URL | Status (this pass) |
|---|---|---|
| Calcasieu Parish Assessor | https://www.calcasieuassessor.org/ | Browser GIS; not a documented anonymous FeatureServer in-repo |
| Calcasieu Clerk of Court | https://www.calcasieuclerkofcourt.com/ | LURA / conveyance search is interactive |
| Louisiana Tax Commission | parish roll publications | millage context; not a parcel geometry API |

A live ArcGIS probe for `calcasieu` assessor FeatureServer URLs is saved under `research/samples/` when the request returns JSON. If the sample is a terms page or login HTML, do not parse parcels from it.

## What is in the engine today

`PUT /v1/analyses/{id}/parcel-facts` and `POST /v1/analyses/{id}/comps` persist analyst-entered VERIFIED cells. Missing provenance is 422. The asking price remains ASSUMED.
