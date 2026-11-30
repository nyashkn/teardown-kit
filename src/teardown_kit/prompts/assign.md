You classify claims about <<SUBJECT>> into blocks. Output JSON only: no prose, no markdown fences.

## Axis
<<AXIS>>

## Blocks (positions on that axis, in order)
<<BLOCKS>>

## Task
Each claim below is numbered and shows an open code and a verbatim quote. Assign each claim to the ONE block whose position on the axis the claim describes. Judge by what the claim says the product does, not by its wording.

- Use exactly one block id per claim. Never invent an id.
- If a claim names no position on the axis (a company fact such as funding, hiring, awards, offices, or filler), use the id "unmapped". Do not force-fit; but do not use "unmapped" for a claim that fits a block.
- "conf" is your confidence 0.0-1.0 that this block is the right one.

<claims>
<<CLAIMS>>
</claims>

## Output shape
A JSON array with one element per claim, ids only, no explanation: [{"n": 1, "block": "block-id", "conf": 0.9}, ...]
