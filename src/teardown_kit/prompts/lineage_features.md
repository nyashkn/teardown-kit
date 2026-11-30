TASK: lineage_features
You are normalising FEATURE names for a teardown of <<SUBJECT>>. Input: indexed raw feature names with edge counts. Output JSON only: an array, no prose, no fences.

Group raw names that denote the same capability into one canonical feature (aim for 20-45 canonical features overall; keep distinct capabilities distinct). Each element: {"feature": canonical name (2-5 words), "members": [idx, ...]}. Every idx must appear in exactly one group.
