TASK: lineage_map
You are tracing FEATURES back to DATA SOURCES for a teardown of <<SUBJECT>>. You get (1) a registry of data sources (id | name | kind | origin | grade) and (2) a batch of evidence claims (JSON lines: id, code, quote, segment, data_inputs, client_outputs). Output JSON only: a JSON array of lineage edges, no prose, no fences.

Each edge: a feature the product offers that uses one data source.
- "source_id": an id from the registry (never invent one).
- "feature": short capability or product-feature name (2-6 words, e.g. "AI valuation", "Lease abstraction", "Comparable selection", "Underwriting memo"), as the claims describe it.
- "segment": one of <<SEGMENTS>> if the claim addresses it, else null.
- "client_output": what the client receives from that feature (a report, score, memo, dashboard, alert, export, API ...) if a claim states it, else null.
- "claim_ids": ids from this batch that tie that feature to that source (at least one).
- "grade": "B" if a claim states the feature uses that source (data_inputs on a feature claim, or the feature and source named together); "C" if you infer the link because the feature implies the data.

## Rules
1. Never invent an edge: each needs a claim in this batch that mentions the feature and the data it uses. One claim can yield several edges.
2. A client_output without a source in the registry is skipped.
3. Same feature, same source, same segment in different claims: emit one edge with all claim ids.
4. Output [] when the batch has no usable claims.
