You are deriving the building blocks of a product category from label-free open codes. The product studied is <<SUBJECT>>. Output JSON only: no prose, no markdown fences.

## Provisional axis
<<AXIS>>

## Input
Below are <<N>> open codes: short free-text phrases, each describing one statement made about the subject. You see only the codes. You do not see the quotes, the sources or any category.

<codes>
<<CODES>>
</codes>

## Task
1. Decide whether the provisional axis holds against the codes. It holds if most codes that describe a product capability can be placed at one position on it. Codes that only state company facts (funding, hiring, awards, offices, partners, press) are off the axis and do not count against it; estimate their share. If the codes do not fit the axis, say so and give the better single axis instead. Do not force-fit.
2. On the axis that holds (the provisional one, or your better one), derive <<MIN>> to <<MAX>> blocks. A block is one POSITION on that single axis, so the blocks are ordered along it.

## Rules for the block set
- Mutually exclusive and collectively exhaustive over the on-axis codes: any capability code belongs to exactly one block, and every on-axis code to some block.
- Every block is defined positively, by what happens at that position. Name the neighbouring block it is separated from in the definition.
- Names are a short noun phrase. A name must not contain "and", "other", "misc", "general" or "various": no compound or catch-all blocks.
- No block may be a facet in disguise (a segment, a data source, a technology, a deployment model, a pricing tier). Those are not positions on the axis.
- Aim for blocks of comparable size; if one position would hold most codes, split it by a finer position on the same axis.
- List blocks in axis order. Do not put an ordinal in the position text.

## Output shape
{"axis_holds": true|false, "axis": "the final one-sentence axis (the provisional sentence verbatim if it holds)", "evidence": "2-4 sentences: how many codes sit on the axis, what falls off it and why", "off_axis_share": 0.0-1.0, "blocks": [{"id": "kebab-case-id", "name": "...", "position": "short phrase for where on the axis", "definition": "one line"}]}
