# Friction log

Add a line whenever something surprised you, slowed you down or nearly went wrong. A recurring entry becomes a rule or a parameter and is marked **promoted**.

| Date | Who | What happened | Cost | Status |
|---|---|---|---|---|
| 2026-12-09 | MomentsKit | `gemini_decisions` told the model every subject was "a real-estate investment software vendor" (kinds "IC memo, valuation report" and "buildings, skyline", a "decision-stage" heading). The SchoolAI frames were classified under it. Measured on those 195: none got `document_or_report_mockup` or `dashboard_or_chart`, 33 are flagged low-confidence (11 of the 12 labelled `other`), 73 have no stage block; whether the prompt caused any of that is not measured (no re-run) | Prompt is subject-neutral and set by `subject`, `domain`, `kinds_file` (ADR 0009); a test fails if real-estate words come back. The same wording is in examples of three Claude prompts (`data_sources_map.md`, `data_sources_merge.md`, `lineage_map.md`), not changed | Fixed in the kit; SchoolAI frames not re-classified |
| 2026-12-09 | MomentsKit | ffmpeg `fps=1/5` on a 12 s clip gave frames at 0 and 5 s, never 10 s: the filter drops the last, partly filled slot | Sampling on a clock uses `select=eq(n,0)+gte(t-prev_selected_t,N)`, which keeps real frame times and the last slot | Fixed |
| 2026-12-09 | MomentsKit | `--force` stopped at the runner, so a provider that keeps its own answers (moments `cache_dir`) could not be told to ask again | The runner passes `force=True` to the provider after the manifest hash is taken | Fixed |
| 2026-12-09 | MomentsKit | `Screen` has no origin: vendor or third-party is known only from the directory a record was produced in, and is lost once screens are merged | `decide_moments` takes `origins=` (SourceDoc or Seed JSONL files or dirs, url to origin) and stamps `Moment.origin` | Open: stamp origin on `Screen` at capture |
| 2026-12-09 | MomentsKit | The OpenRouter Decisions docs say text items in `state` are plain strings; `gemini_decisions` sends `{"type": "text", ...}` parts (worked on 195 frames), `decide_moments` sends the documented plain strings | A plain-string text with a `video_url` part worked in a live probe on a public YouTube url (Main, 2026-12-09). An image part with `detail: high` and a base64 `data:video/mp4` part have only run against a stubbed transport | Open: confirm both on the first live run |
| 2026-12-09 | MomentsKit | A video answer belongs to the request: the Decisions `processing` start and end offsets are accepted and ignored (docs and the `openrouter-video-analysis` skill; not re-tested), so a moment inside a long video cannot be asked for by time | Videos are cut to the span to be judged (`segment`: 30 s clips, 5 s overlap) and a time inside a clip comes only from the frame pass; the picks say so in their `time` field (ADR 0009) | Fixed by design |
| 2026-12-09 | MomentsKit | The video transcripts carry no duration, so a cost plan for a whole-video or a segment pass cannot be made from the corpus | The `segment` dry run reads a `durations` JSON file `{url: seconds}`, else asks yt-dlp (`--print duration`, no download) | Fixed |

## Promoted from the four subject runs (2026-12-10)

Each line was a subject's workaround that is now kit behaviour, with a test that catches its bad case.

| Date | Who | What happened | Where it lives now | Test |
|---|---|---|---|---|
| 2026-12-10 | KitPipeline | Direct mp4 URLs broke file stems: a plain `.../v1.mp4` gave the whole URL as a path (ExamAI, Smart Paper); the `#v=` fragment workaround lived in subject data | `providers/_screen_media.py:media_stem` (fragment, then `v=` query, then the path stem) used by `video_frames`, `clip_frames`, `video_segments` | `test_media_stem_uses_the_v_fragment_then_the_query_then_the_path` |
| 2026-12-10 | KitPipeline | Scene-change frames were too sparse on UI screen recordings (5–6 a video); `every=6` gave 328 usable frames (ExamAI) | `video_frames` takes `every=auto` (6 s) and the template's `screens` recipe asks for `every=6`; scene mode stays opt-in | `test_every_auto_is_one_frame_every_six_seconds` |
| 2026-12-10 | KitPipeline | `screens` raised `TypeError` when `og:image` was a list (Smart Paper, indianexpress.com); the two photos were fetched by hand | `screens` expands a list-valued `og:image`; `slice_height=0` no longer crashes on `range(..., 0)` | `test_og_image_as_a_list_is_fetched` |
| 2026-12-10 | KitPipeline | Two `moments pick --frames` runs on one cache dir raced on a shared `.tmp` rename (`FileNotFoundError`, Smart Paper) | `decide_moments._save` uses a per-process, per-thread temp name and an atomic replace | `test_two_writers_on_one_cache_file_do_not_steal_the_temp_name` |
| 2026-12-10 | KitPipeline | `noul` questions returned P(true), not a count; every subject re-asked "how many" as choice bands (ExamAI, Graide, Smart Paper) | `questions.count_bands` builds the band choice and `questions.statement` the separate noul; `docs/process.md` says so | `test_a_count_is_a_choice_band_never_a_noul` |
| 2026-12-10 | KitPipeline | Firecrawl's ~10 scrapes/min slot is shared by every run on the machine; a rate limit without a `retry after` waited a flat 15 s (Graide, Smart Paper) | `firecrawl._run` backs off exponentially with jitter when no wait is advertised; third-party pages have the `tavily` `discover`/`harvest` providers | `test_shared_slot_backoff_without_an_advertised_wait_grows`, `test_search_keeps_matching_hits_and_drops_the_rest` |
| 2026-12-10 | KitPipeline | Reddit refused both Firecrawl and Tavily (ExamAI); the refusal had to be written as a gap by hand | `tavily.tavily_extract` writes a `blocked` gap SourceDoc for a refusal, `absent` for an empty extraction | `test_extract_classifies_refusal_and_empty_as_gaps` |
| 2026-12-10 | KitPipeline | `merge_seeds.py` was copied per subject and its blog/legal/events filter was hard-coded inside it; ExamAI still let `?ref=` through | `merge-seeds` is a kit command; `subject.yml` carries `harvest.include`/`harvest.exclude`, matched on path+query only | `test_harvest_rules_match_path_and_query_never_the_host`, `test_cli_merge_seeds_applies_the_subject_rules` |
| 2026-12-10 | KitPipeline | `gates.json` covered web claims only; the 94 video and 221 third-party quotes were checked inside a site build (SchoolAI) | `teardown-kit gates` checks every claim set against its own source file and writes `gates.json` | `test_evidence_report_gates_every_claim_set_including_video` |
| 2026-12-10 | KitPipeline | The sha256 merge into `evidence/screens-raw` was not a recipe and its comment pointed at a missing doc (SchoolAI) | `teardown-kit merge-screens` folds by sha256, records every fold, and keeps gap records apart | `test_merge_screens_folds_by_sha_and_keeps_gaps_apart` |
| 2026-12-10 | KitPipeline | `decide_claims.py` was not portable and was copied four times; `export` raised a `KeyError` for claims added after the assign run, and `around()` matched case-sensitively while the kit's grounding ignored case (Smart Paper) | `judge_claims/decide_claims` stage with the bank in `prompts/decide_claims.yml`, lens options from `lenses/*.yml`, case-insensitive locate, and no `differs_sonnet` reason without an assignment | `tests/test_decide_claims.py` |
| 2026-12-10 | KitPipeline | The decisions catalogue had four layouts and its checks lived in two subject scripts; the review collectors were written twice | `Decision`/`Review` contracts, `decisions.load`/`validate`, `reviews.load`/`themes`, `providers/stores.py` (ADR 0010) | `tests/test_decisions.py`, `tests/test_reviews.py` |

## Promoted from the cross-product comparison (2026-12-10)

| Date | Who | What happened | Where it lives now | Test |
|---|---|---|---|---|
| 2026-12-10 | KitCross | The Re-weight page labelled the E parts of a row by position in the rubric list, so a row whose parts differ from the rubric order read the wrong words | The engine returns the part keys and the page names them from `DATA.e_row` (the rubric's own labels) | `test_every_page_is_built_and_the_site_checks_clean` (labels are read back by `cross check`) |
| 2026-12-10 | KitCross | The decision-type pill decided "converged" from a fixed `k >= 3` in the page script while the scorer reads `converged_k` and `converged_share` from the weights | The convergence label is computed from the weights in the engine and the pack, and the check compares the label with the options the cells show | `test_the_engine_ranks_exactly_as_the_scorer_for_every_weight_set`, selftest defect "a convergence label changed" |
| 2026-12-10 | KitCross | The hygiene check flagged the English sentence "None of the products ..." as a printed Python `None` | `RENDER_ACCIDENT` passes `None` before a verb word; the selftest defect uses `NaN` | `test_a_printed_python_value_is_a_rendering_accident_but_english_none_is_not` |
| 2026-12-10 | KitCross | `--skip-parity` still ran the engine when node existed, and `--print` without weights still wrote `out/backlog.jsonl` | `skip` leaves the gate out and says so; the selftest skips only the one defect that gate alone sees; `--print`, `--json` and `--types` never write | `test_skipping_the_parity_gate_never_runs_the_engine_and_says_so`, `test_printing_ranks_under_the_default_weights_and_writes_nothing` |
| 2026-12-10 | KitCross | Picture origin (vendor app, website mock-up, third-party, video frame) was subject Python, so each portfolio needed its own code | Ordered declarative `[[subject.picture]]` rules; a picture no rule covers is an error | `test_picture_origin_is_the_first_matching_rule_and_never_a_guess` |
| 2026-12-10 | KitCross | The client's name, the fit parts and the per-type notes were hard-coded in the scripts and the page | `product_name`, `version_key`, `notes_key`, `fit_parts`, `type_notes` in `portfolio.toml`; the kit's code and template name no subject or client | `test_nothing_the_kit_ships_for_a_comparison_names_a_subject_or_a_client` |
| 2026-12-10 | KitCross | The cross page stylesheet repeats the subject site's stamp rules; one drifting from the other would change what a stamp looks like between the two sites | A test compares the stamp rules of both stylesheets | `test_the_cross_pages_style_a_stamp_exactly_as_a_subjects_pages_do` |

## Not promoted (subject-specific, logged here so they are not lost)

- **Decision-model stage answers on the wrong option** ("yes, always", 0.65, against the vendor's own strings, ExamAI; "scan and transcribe" at p=1.00 against the visible frames, Graide). Not a kit bug: the kit keeps `judges_differ` and the frame check is a human step.
- **Gemini image classification low confidence on marketing mock-ups** (median 0.55, 112 of 202 flagged, ExamAI; art-only store slides labelled `product_ui`, ExamAI). A subject chooses images by reading; the kit keeps the flag.
- **A subject's own claims-video records said grade B while the briefs said C** (SchoolAI). Grade policy is subject data.
- **Captions are null on every classified screen** (SchoolAI, Smart Paper): the gallery needs hand captions. A caption field is a site decision, not a contract.
- **Release notes cannot date features** (ExamAI); the founder's release log was the dated source. Source choice is subject data.
- **Storylane tours are cross-origin iframes**; each tour step needed a browser and a tooltip overlay (Graide). Driving 72 steps is a capture technique, not a stage the kit can promise.
- **The clip pass labelled 94% of clips as slides or talking heads** (Graide). A whole-video pass first or a transcript-gated clip set is a subject budget choice, not kit law.
- **PDF strikes keep list and current price in one string** (`~~$12~~ $0`, Smart Paper). Extraction reads what the page says; a human prices it.
- **Semantic Scholar, the Wayback Machine and several APK mirrors answered 403/429/410** (Graide, Smart Paper). Sources, not kit behaviour; each was a gap record.
- **The write tool reformats CSS and resolves relative paths against the repo root** (SchoolAI, ExamAI, Smart Paper). The agent harness, not the pipeline.
- **macOS `sips` thumbnails** (SchoolAI): the site build's image step; owned by the site package.
- **Two agents on one `/tmp/mob` overwrote each other** (Smart Paper): a run rule, now in `docs/process.md`.
- **`agent-browser screenshot --full` stitched long pages wrongly** (SchoolAI): a tool limit; scroll then viewport shots.

## Workarounds from the 2026-12-22 subject runs, fixed at the root

| Date | Who | What happened | Where it lives now | Test |
|---|---|---|---|---|
| 2026-12-22 | KitFix | `verify --model Decision` rejected the rows `site decisions` writes (string `lens`) and read `patterns.jsonl` as decisions; `just` variables rendered empty under copier (`bin=`); `site build` could not size GIF or WebP; `segments` given as mappings raised `TypeError`; no recipe extracted `sources-3p`; `discover` had no input | `runner.verify` reads decisions through `decisions.load` (skips patterns); template justfile escapes; `site/base.img_size`; `subject.segments`; `extract-3p` recipe; `seeds` writes `evidence/seeds-root` from `homepage` | `tests/test_workarounds.py` |
