# Sources note: product-design-edtech lens (as of 2026-12-09)

30 terms in `product-design-edtech.yml`. All 30 are `source_checked: primary` and `verified: true`; none rest on memory. Four of them (`join-by-code`, `preview-as-student`, `draft-before-publish`, `activity-feed`) are primary only in the sense that the vendor help page or pattern library I read is the original description of a shipped pattern. They attest that the pattern exists, not that it works, and no framework or study defines them. Keep or drop them knowing that.

Term `name` fields reuse the source's own phrase where one exists (for example "Make clear why the system did what it did", "Pull revelations", "Provide global controls"). Where the lens needs an observable tag that no source names, the name is a composite of the source phrase and the pattern (for example "Human in the loop (teacher review and override of AI output)"). The tags describe what is visible. None implies legal compliance; COPPA, ICO and DfE items apply to different jurisdictions (US, UK, England).

## Opened (title, what I took)

ICO base for the Internet Archive rows: `https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/childrens-information/childrens-code-guidance-and-resources/age-appropriate-design-a-code-of-practice-for-online-services/`.

| # | Source | URL | What I took |
|---|---|---|---|
| 1 | NN/g, 10 Usability Heuristics (reviewed 2024-01-30) | https://www.nngroup.com/articles/ten-usability-heuristics/ | Wording of H1-H10. Used only for cross-references (H5 error prevention, H6, H9, H10) |
| 2 | NN/g, Progressive Disclosure (2006) | https://www.nngroup.com/articles/progressive-disclosure/ | Definition, staged-disclosure comparison table, two-level limit, claimed benefits |
| 3 | NN/g, Empty States in Complex Applications (2021) | https://www.nngroup.com/articles/empty-state-interface-design/ | Three guidelines (status, learning cues, direct pathways), misleading "No records" warning, demo-data example |
| 4 | NN/g, Error-Message Guidelines (2023) | https://www.nngroup.com/articles/error-message-guidelines/ | Visibility, communication and efficiency guidelines; National Geographic Kids example (child-facing wording) |
| 5 | NN/g, Onboarding Tutorials vs. Contextual Help (2023) | https://www.nngroup.com/articles/onboarding-tutorials/ | Push versus pull revelations, five guidelines, Clippy failure, AR exception |
| 6 | NN/g, Indicators, Validations, and Notifications (2024) | https://www.nngroup.com/articles/indicators-validations-notifications/ | Definitions of indicator, validation, notification (page text extracted by script) |
| 7 | Shneiderman, Eight Golden Rules (author's page) | https://www.cs.umd.edu/users/ben/goldenrules.html | Rules 1-8 (cross-references: rule 4 closure, rule 5 prevent errors, rule 6 reversal) |
| 8 | Shneiderman, Human-Centered AI (arXiv draft, Feb 2020) | https://arxiv.org/abs/2002.04087 and https://arxiv.org/pdf/2002.04087 | Two-dimensional control-by-automation framework, audit trails ("flight data recorders"), Prometheus principles; first 298 of 332 lines |
| 9 | Microsoft HAX, Guidelines for Human-AI Interaction | https://www.microsoft.com/en-us/haxtoolkit/ai-guidelines/ | Overview, 18 guidelines, link to the CHI 2019 paper |
| 10 | Microsoft HAX Design Library | https://www.microsoft.com/en-us/haxtoolkit/library/ | Exact titles and one-line definitions of G1-G18 |
| 11 | Amershi et al., CHI 2019 (publication page and camera-ready PDF) | https://www.microsoft.com/en-us/research/publication/guidelines-for-human-ai-interaction/ | Table 1; method (49 practitioners, 20 products, 785 examples: 313 applications, 277 violations, 89 neutral, 106 not applicable); which guidelines were widely or rarely implemented; G1/G2/G11 and G9/G17 confusions. First 203 of 422 lines read |
| 12 | Google PAIR, People + AI Guidebook landing page | https://pair.withgoogle.com/guidebook/ | Third-edition chapter list (April 2025), principles list |
| 13 | Google PAIR, Mental Models chapter (earlier edition) | https://pair.withgoogle.com/chapter/mental-models/ | Onboard in stages, only introduce features when needed, design for experimentation, re-boarding, human-like interaction, "make extremely clear that the product is not a human" |
| 14 | Dillenbourg, Design for classroom orchestration (2013), EPFL record | https://infoscience.epfl.ch/entities/publication/bbec9b4f-062f-4312-ab4e-df44d307af2d | Bibliographic record only (full text not obtained, see below) |
| 15 | Dillenbourg et al., Classroom Orchestration: The Third Circle of Usability (CSCL 2011) | https://infoscience.epfl.ch/entities/publication/016c1f8c-6ae8-42e6-bbf3-875e7fc6ec5c (PDF read through the record's bitstream link) | Orchestration definition and constraints, awareness versus student modelling, minimalism, "global orchestration load", Lantern/Shelf results (62% to 16% and 6%), four design principles. Read in full |
| 16 | Prieto, Classroom Technology Design Guidelines: A Focused Survey (2015) | https://ceur-ws.org/Vol-1411/paper-03.pdf | 11 guideline clusters from 11 works, incl. "do not break the classroom flow" (no complex login), "keep easy control in the hands of the teacher", tensions. Read in full; secondary synthesis |
| 17 | Holstein, McLaren & Aleven, Lumilo (AIED 2018) | https://www.cs.cmu.edu/~bmclaren/pubs/HolsteinMcLarenAleven-StudentLearningBenefitsMixedRealityTeacherAwarnessTool-AIED2018.pdf | Indicators above students' heads, deep-dive screens, class-level summaries, detectors, experiment (286 analysed of 343; r = 0.21 and 0.11; one week). Read in full |
| 18 | Holstein, McLaren & Aleven, Co-designing a real-time classroom orchestration tool (JLA 2019) | https://learning-analytics.info/index.php/JLA/article/download/6336/7175/30946 | Teacher needs (10 themes incl. override and customise), speed-dating results (reject time-management nudges), design findings 4-7, alert-threshold and accuracy-versus-interpretability notes. Lines 1-135 of 316 plus targeted passages |
| 19 | Verbert et al., Learning dashboards (2014), Springer page | https://link.springer.com/article/10.1007/s00779-013-0751-2 | Abstract only (dashboards visualise traces of learning activity to promote awareness, reflection and sense-making) |
| 20 | US ED OET, AI and the Future of Teaching and Learning (2023), ERIC copy | https://files.eric.ed.gov/fulltext/ED631097.pdf | "Human in the loop" and "Inspectable, Explainable, Overridable AI" key recommendations, three teacher loops, electric-bike versus robot-vacuum image. Passages around those headings, not the whole 71 pages |
| 21 | US ED OET, Designing for Education with AI: Guide for Developers (2024), ERIC copy | https://files.eric.ed.gov/fulltext/ED661949.pdf | "Asking an educator to review every use of AI or every AI-based output is neither practical nor fair"; developers share the loop. Targeted passages |
| 22 | ICO Children's code, main page (Internet Archive 2026-01-01) | https://web.archive.org/web/20260101041255/ + ICO base | Foreword, 15 standards, banner: under review after Data (Use and Access) Act 2025 |
| 23 | ICO standard 4, Transparency (Archive 2025-12-13) | https://web.archive.org/web/20251213035306/ + ICO base + `4-transparency/` | Bite-sized just-in-time notices, child-friendly formats, age-band table |
| 24 | ICO standard 7, Default settings (Archive 2026-01-20) | https://web.archive.org/web/20260120085925/ + ICO base + `7-default-settings/` | High privacy by default (cross-reference, not a term) |
| 25 | ICO standard 8, Data minimisation (Archive 2026-02-15) | https://web.archive.org/web/20260215020421/ + ICO base + `8-data-minimisation/` | Collect only what the element in active use needs; separate choices |
| 26 | ICO standard 11, Parental controls (Archive 2026-01-22) | https://web.archive.org/web/20260122070503/ + ICO base + `11-parental-controls/` | "Obvious sign to the child when they are being monitored" (lit-up icon example) |
| 27 | ICO standard 13, Nudge techniques (Archive 2026-01-13) | https://web.archive.org/web/20260113021628/ + ICO base + `13-nudge-techniques/` | Nudges and pro-wellbeing nudges (pause and save); not a term (excluded, below) |
| 28 | FTC, Complying with COPPA: FAQ | https://www.ftc.gov/business-guidance/resources/complying-coppa-frequently-asked-questions | Rule summary incl. limit on collection; neutral age screens; section N (COPPA and schools: school consent limited to educational context, verify it is the school, schools or districts rather than teachers decide). Banner: Rule amended April 22, 2025 |
| 29 | Federal Register 90 FR 16918, COPPA final rule (2025-04-22), govinfo PDF | https://www.federalregister.gov/documents/2025/04/22/2025-05904/childrens-online-privacy-protection-rule | Effective June 23, 2025; compliance by April 22, 2026 for most provisions; Commission did not finalise the proposed ed-tech and school-authorisation amendments and will enforce consistently with existing guidance. Summary and targeted passages only |
| 30 | DfE (England), Generative AI: product safety standards (updated 2026-01-19) | https://www.gov.uk/government/publications/generative-ai-product-safety-standards/generative-ai-product-safety-standards | All sections read: filtering, monitoring and reporting, cognitive development, emotional and social development, mental health, manipulation, governance, security, privacy, design and testing |
| 31 | W3C, WCAG 2.2 Recommendation (2024-12-12) | https://www.w3.org/TR/WCAG22/ | Status and date; SC titles checked in the spec text |
| 32 | WCAG 2.2 Understanding pages | https://www.w3.org/WAI/WCAG22/Understanding/ + `reading-level.html`, `contrast-minimum.html`, `keyboard.html`, `timing-adjustable.html`, `dragging-movements.html`, `target-size-minimum.html`, `accessible-authentication-minimum.html`, `redundant-entry.html` | SC text and intent; for 3.1.5, sufficient technique G79 "Providing a spoken version of the text" and Level AAA. Fetched and text-extracted by script |
| 33 | Google Classroom Help, Join a class with a class code | https://support.google.com/edu/classroom/answer/15605102?hl=en | Join by link, code or email invite; code is 6 to 8 letters or digits |
| 34 | Google Classroom Help, Create an assignment | https://support.google.com/edu/classroom/answer/6020265?hl=en | "Post it immediately, save a draft, or schedule it"; recipients chooser |
| 35 | Instructure Community, Student View | https://community.instructure.com/en/en/kb/articles/661143-how-do-i-view-a-course-as-a-test-student-using-student-view | Student View creates a Test Student shown in gradebook views; some Test Student data cannot be reset |
| 36 | SchoolAI Help Center, Create, launch, and share Spaces (2026-10-13) | https://help.schoolai.com/en/articles/17591237-create-launch-and-share-spaces | AI drafts a Space "for you to review", auto-saved drafts, "Previewing as a student" panel, projectable join screen with code, QR and joined counter, Pause/End session, Smart Groups |
| 37 | SchoolAI Help Center, Student Safety: Critical Alerts (2026-07-06) | https://help.schoolai.com/en/articles/14756370-student-safety-critical-alerts-real-time-monitoring | Alert header with View/Dismiss, alerts panel, student chat view, email routing by category, "a prompt to take a closer look, but not a verdict" |
| 38 | UI-Patterns.com, Activity Stream | https://ui-patterns.com/patterns/ActivityStream | Actor-verb-object anatomy, aggregation, relevance and transience caveats |

## Tried and could not open (or opened only in part)

- `ico.org.uk` pages returned HTTP 403 (Cloudflare) to my reader. I read Internet Archive captures (taken 2025-12-13 to 2026-02-15) of standards 4, 7, 8, 11, 13 and the main page (rows 22-27). Standards 1-3, 5, 6, 9, 10, 12, 14, 15 were not read. The pages show publication dates of December 2024 and carry the "under review" banner.
- Dillenbourg (2013) *Design for classroom orchestration*: ScienceDirect returned 403; only the EPFL bibliographic record loaded. The lens uses Dillenbourg et al. (2011) and Prieto's survey of the 2013 paper instead. `opened: false` in the frameworks list.
- Verbert et al. (2014): paywalled, abstract only. `opened: false`. It is mentioned only in the `class-awareness-dashboard` evidence note and is not the source of any term.
- `ed.gov` PDFs: direct downloads returned a bot-check page; I read the ERIC copies (rows 20, 21).
- PAIR third-edition (April 2025) chapter pages (for example `/chapters/mental-models-and-expectations/introduce-ai-in-stages`) returned 404 to my reader. I read the earlier-edition Mental Models chapter at `/chapter/mental-models/`; the 2025 landing page lists the same four sections, but I did not check that the wording is unchanged. Other PAIR chapters (explainability, feedback and controls, errors) were not read.
- Microsoft HAX per-guideline pages (design patterns and examples) were not opened; I used the library page and the paper's Table 1.
- Holstein et al. (2019) on the CMU server timed out; I read the JLA download instead (partial, see row 18).
- Seen only as search snippets, never opened: Google Classroom Community threads on "student view", SchoolAI "Your Guide to Mission Control", "Student Insights Dashboard" and "Getting students into Spaces", the DfE consultation on an edtech certification scheme (launched 2026-11-10), Kahoot join-PIN documentation (not searched).

## Open questions where sources disagree or leave a term's meaning unsettled

1. **AI persona.** PAIR says first-person voice can cue conversational use but urges a clear statement that the product is not a human and a level of humanisation matched to real capability. DfE (2026) expects products to avoid I-statements, names, avatars and characters except in bounded role-play. Shneiderman's draft doubts that a system should "endear itself" or form an "emotional bond". `ai-persona-cues` is deliberately a neutral tag (cues versus explicit non-human framing) so it does not pick a side.
2. **"Progressive disclosure".** NN/g uses it for revealing interface options. DfE uses it for revealing answer content (hints before solutions). `progressive-disclosure` and `hint-before-answer` are separate tags for that reason.
3. **How much human review.** US ED (2023) makes human in the loop a policy priority; US ED (2024) says per-output educator review is neither practical nor fair and shifts part of the loop to developers. Holstein et al. (2019) found teachers rejected tools that nudged where to spend time but welcomed information without a direct recommendation. Prieto notes Sharples proposes sharing orchestration load with students or systems. Dillenbourg et al. (2011) say awareness tools should not analyse, predict or decide for teachers, which sits uneasily with AI-generated session insights. `human-approval-gate` records the pattern, not a verdict on how much gating is right.
4. **Alert.** Holstein (awareness indicators that avoid recommending actions), NN/g (indicator versus notification versus validation) and a vendor's safety "critical alert" (a prompt, not a verdict) use the word for different things. `teacher-alert-card` is detector-triggered and teacher-facing; `safeguarding-filter-and-flag` covers safety escalation.
5. **Monitoring disclosure.** ICO standard 11 is written for parental controls. The DfE standards say it can apply to edtech used in schools. Whether a teacher-visible chat log needs a persistent learner-side sign is therefore an extension of the ICO text (flagged in the term), not something the ICO text says outright.
6. **Join codes and accessibility.** WCAG 3.3.8 (Accessible Authentication) names retyping one-time passcodes as a cognitive function test, with copy-and-paste as an accepted mechanism. None of the sources I read says whether a class join code counts as an "authentication process". Prieto lists no-login ease of use as in tension with individual assessment.
7. **COPPA currency.** The FTC FAQ banner says the Rule was amended in 2025 and the FAQ is staff guidance. The 2025 final rule left the school-authorisation question to existing guidance, so FAQ section N is still the working text, but I did not read the amended Rule's other changes (for example third-party disclosure consent) because no term needs them.
8. **Orchestration framing.** Dillenbourg's "classroom as the user" and minimalism principle (few controls, reduced resolution) differ from product dashboards that add AI summaries and many drill-downs. `class-awareness-dashboard` follows Dillenbourg's definition of awareness and notes the contrast.
9. **Jurisdictions.** COPPA (US, under 13), the ICO code (UK, under 18) and the DfE standards (England) differ in scope and age. A product can show the pattern without being subject to the rule.

## Verified but not in the 30 (cap), available on request

| Candidate | Source read |
|---|---|
| error-prevention-confirmation (confirm before a high-cost action) | NN/g H5; Shneiderman rule 5 (rows 1, 7) |
| reversible-actions (undo, clear exit) | NN/g H3; Shneiderman rule 6 (rows 1, 7) |
| system-status-feedback (progress, "AI is thinking", saved) | NN/g H1; Shneiderman rule 3 (rows 1, 7) |
| completion-confirmation | Shneiderman rule 4 and "completion reports" in the HCAI draft (rows 7, 8) |
| granular-feedback (per-response thumbs or report) | Amershi G15 (rows 10, 11) |
| scope-services-when-in-doubt (clarifying question, graceful degrade) | Amershi G10; the paper says it is hard to observe in one session (row 11) |
| efficient-invocation, efficient-dismissal, notify-about-changes | Amershi G7, G8, G18 (row 10) |
| high-privacy-defaults | ICO standard 7 (row 24) |
| bite-sized-privacy-notice (just-in-time notice) | ICO standard 4 (row 23) |
| nudge-restraint and wellbeing nudges (pause and save) | ICO standard 13 (row 27) |
| usage-limits-and-breaks (default limits, hard stop, teacher override with recorded rationale, "Stop for now") | DfE, emotional and social development (row 30) |
| cognitive-offload-reporting (track reveal-solution, paste, autocomplete) | DfE, cognitive development (row 30); partly folded into `hint-before-answer` |
| distress-detection pathway | DfE, mental health (row 30) |
| manipulation-restraint (no flattery, peer pressure, dark patterns) | DfE, manipulation (row 30) |
| target-size-minimum | WCAG 2.5.8 (row 32) |
| dragging-alternative (drag-and-drop needs a single-pointer route) | WCAG 2.5.7 (row 32) |
| timing-adjustable (extra time on timed work; the page does not say whether timed tests fall under its "essential" exception) | WCAG 2.2.1 (row 32) |
| accessible-authentication; redundant-entry | WCAG 3.3.8, 3.3.7 (row 32) |
| orchestration-load (every menu or option adds to teacher load) | Dillenbourg et al. 2011 (row 15) |
| selective-shared-awareness (teacher-only by default, share per class) | Holstein et al. 2019 design finding 5 (row 18) |
| adjustable-alert-thresholds | Holstein et al. 2019, future-work item 2 (row 18) |
| raw-evidence-behind-inference (show student artefacts next to AI summaries) | Holstein et al. 2019 design finding 6 (row 18) |
| human-control-by-automation (2D framework) and augment-automate-leave-alone | Shneiderman 2020; Holstein et al. 2019 (rows 8, 18) |
| three teacher loops (moment-to-moment, planning and reflection, design and selection) | US ED 2023, Figure 5 (row 20) |
| low-risk-first-try and re-onboarding | PAIR Mental Models (row 13); folded into `scaffolded-onboarding` |
