Several independent passes each derived candidate blocks from a different stratified sample of the same open codes. Merge them into ONE final block set. Output JSON only.

## Provisional axis
<<AXIS>>

## Candidate sets
<<CANDIDATES>>

## Task
Decide whether the provisional axis holds (if the passes disagree on this or proposed a better axis, prefer the axis most passes agree on). Produce <<MIN>> to <<MAX>> final blocks: positions on that single axis, mutually exclusive, collectively exhaustive, ordered along it. Merge candidates that name the same position; keep any position that only one pass found if it is distinct. Names must not contain "and", "other", "misc", "general" or "various". Each definition is one line and names its neighbouring block.

## Output shape
{"axis_holds": true|false, "axis": "the final one-sentence axis", "evidence": "2-4 sentences", "off_axis_share": 0.0-1.0, "blocks": [{"id": "kebab-case-id", "name": "...", "position": "short phrase for where on the axis", "definition": "one line"}]}
