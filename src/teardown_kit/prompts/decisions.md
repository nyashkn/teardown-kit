# Decisions catalogue: the extraction prompt

You write one row per micro design decision that is visible on a screen the evidence already holds (or, marked so, one
that is only readable in the product's UI strings). A decision is a small interface choice a designer made on purpose:
how a score is shown, what a badge says, where an override sits, what an empty state promises. Not a page summary.

Look at the image before you write a row. Never infer a row from a brief or a claim alone: a row's `what` describes what
is on the picture, and `box` marks it.

Write JSONL, one object per row, validated by `teardown-kit decisions validate`:

- `id`: `D01` .. `Dnn`, in order, no gaps.
- `title`: one plain sentence naming the choice (what a reader would say to a colleague).
- `screen`: the picture's path from the subject folder, exactly as the evidence names it. `also` lists other pictures
  that show the same choice.
- `box`: `[x, y, width, height]` as percent of the image, drawn by hand around the element the row is about.
- `seen`: `screen` (a picture was looked at) or `string` (the product's UI text is the only evidence; then there is no
  `box`, and the row cites the claim that carries the string).
- `element`: what the choice is made of: `label`, `chip`, `badge`, `colour`, `layout`, `copy wording`, `default`,
  `empty state`, `notification`, `chart`, `progress cue`, `override affordance`, `threshold`, `ordering`, ...
- `kind` (or `cls`): the screen class when the subject has one (`result`, `feedback`, `analytics`, `review`, `alert`,
  `onboarding`, `pricing`, `error`, ...). Most rows must sit on result, feedback or review screens: those are where the
  product's decisions are load-bearing.
- `what`: what the picture shows, concretely. Quote the visible words.
- `communicates` (optional): what the reader is meant to understand at a glance.
- `why`: the reason the choice works, or the reason it is a trap. This is OUR READ (`why_by: read`) unless a source
  states the reason, in which case `why_by: stated` and `claims` (or `why_claims`) carries the claim id.
- `claims`: the evidence claim ids the row rests on (the picture's origin is not a claim). Every `stated` reason needs
  one; a `string` row needs the claim that carries the string.
- `lens`: the terms the choice matches, one tag per lens: an existing term id from `lenses/*.yml` **only when its
  definition fits**, otherwise a new term with a key, a name and a one-line definition. No tag is not an option.
- `actor`: who the choice serves (`teacher`, `learner`, `marker`, `admin`, `buyer`, ... — the subject's own words).
- `stage`: the axis block the screen belongs to (or `none`).
- `patterns` (optional): the subject's numbered UX-pattern ids the row belongs to.
- `handoffs` (optional): the interaction-map numbers the row takes part in.
- `kuze` (optional): what we would build instead, in one or two sentences, for a version aimed at our own users.
- `caveat` (optional): what the screen hides, and what a reader must not conclude from it.

Rules:

1. A picture on the vendor's website is a MOCK-UP, a frame of the vendor's own video is STATED, a third party's recording
   is THIRD-PARTY LIVE, and our judgement is OUR READ. Define the four stamps once per subject and take a row's stamp
   from its picture's origin; never mark our reading as the vendor's statement.
2. A lens term is not a synonym for the row's title. Read its definition (`lenses/*.yml`) and `not_this` first; if the
   definition does not fit, write a new term rather than stretch it.
3. A row that only repeats a claim is not a decision. A row that describes a whole page is not a decision either.
4. Do not mark a box on something that is not visible in the picture; drop the row or mark it `seen: string`.
