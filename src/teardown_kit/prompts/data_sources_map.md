TASK: data_sources_map
You are deriving the DATA SOURCES behind a product for a teardown of <<SUBJECT>>. You get a batch of evidence claims (JSON lines: id, code, quote, segment, data_inputs, client_outputs). Output JSON only: a JSON array, no prose, no fences.

## Task
List each distinct data source the product relies on, as stated or unavoidably implied by these claims. Each element has exactly these keys:

- "name": the source as a reader would recognise it, entity names normalised: "HM Land Registry" (not "Land Registry price paid data"), "Dubai Land Department", "CoStar", "MSCI", "Kadaster". Generic client-side sources keep a plain class name ("Client rent rolls", "Client underwriting models").
- "vendor_tag": the word the vendor itself uses for how it gets the data ("proprietary", "licensed", "public", "partner-supplied") if a claim says so, else null.
- "origin": HOW THE DATA IS ACQUIRED, never the vendor's label: "public_record" (government registries, land records, filings, open portals, statistics bodies, legislation), "licensed" (a named third-party provider, purchase, or partnership), "client_supplied" (uploaded or connected by the customer: their models, rent rolls, leases, data rooms, mandates), "derived" (computed by the product from other inputs), "proprietary" (collected by the vendor's own operations, only if the text says so), "unknown" (the text does not say). A government registry the vendor calls "proprietary" is still public_record.
- "kind": one of <<KINDS>>.
- "geography": list of countries or cities the source covers, only if stated or evident from a named source (Dubai Land Department -> ["UAE"]); else [].
- "grain": record level if stated (e.g. "transaction", "property", "unit", "lease"), else null.
- "freshness": if stated (e.g. "live", "daily"), else null.
- "named": true if some claim names or explicitly describes this source; false if you INFER it because a claim's feature needs a kind of data that no claim describes.
- "claim_ids": every id in this batch that supports the source (at least one; ids must be copied from the batch).

## Rules
1. Never invent a source with no claim behind it. An inferred source (named=false) is a hypothesis: use it only when a feature unavoidably implies a data class (e.g. valuing a Dubai apartment from comparables implies transaction records) and no claim in the batch describes that data. Name it as the class, e.g. "Transaction comparables (unnamed)". At most one inferred source per data class per batch.
2. Merge name variants inside the batch into one element (CoStar / CoStar market data / CoStar Group; DLD / Dubai Land Department).
3. Do not list the vendor's own marketing-site analytics, cookie logs or contact forms unless a claim says the product uses them; if listed, use kind "site_telemetry".
4. Do not list the product's output as a source of itself unless a claim says it feeds back as an input (then origin "derived", kind "internal_model_output").
5. Output [] if the batch has no data sources.
