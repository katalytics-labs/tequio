# Detailed task contract

Task arrays import into one explicit workspace. `specialists` may be an empty list for generic work; nonempty labels identify qualified project-owned specialist packages. `id` is immutable; replan uses new IDs. Required fields are illustrated in task.json. `sources` are existing workspace-relative files, optionally with heading fragments. Requirements/contracts can be linked or excerpted into those artifacts. `reads` and `writes` are project-relative file/directory prefixes, no globs/traversal/symlinks or toolkit/VCS state. Write ownership serializes overlaps; readers also conflict with active writers. Declare shared contracts as resources, not prose-only assumptions.

`checks` are executable argument arrays, not shell strings; commands run from the project root in the inherited local environment, with private recorded output and timeout. Review commands before import: executing them is real code execution, not a sandbox. Every task needs acceptance criteria; review maps actual evidence to each criterion. `risk: security` additionally requires distinct security review. `stage: draft` preserves provisional work but is not dispatchable. Draft work becomes a new reviewed ready task through replan; do not edit SQLite manually.

Input fingerprints bind tasks to brief/analysis/spec/plan. Source Markdown needs substantive analysis, not empty templates or claims of prior work. Recording a phase proves file state, not quality. Domain contract changes require refreshed planning; do not quietly bypass staleness checks. Tests and reports bind to conservative project content snapshots. Dependencies must already exist or be in the same import; cycles fail. A task is done only with successful current checks plus independent current review and no findings.

Generated specialist IDs refer to the project registry. Ready tasks require current exercise-tested qualification, with exact revision/content/review bindings retained in authoritative task detail. `kind` defaults to implementation; research tasks may explicitly use `kind: research`. Research-mode specialists cannot implement selected product behavior. Draft tasks may name not-yet-qualified IDs. Generic tasks can keep specialists empty. Changing specialist/context requires explicit requalification/replan, not editing a claimed task.

Every ready task declares documentation impact: `{"mode":"update","paths":["docs/behavior.md"],"reason":"Specific behavior/contract impact"}` or `{"mode":"not-needed","paths":[],"reason":"Specific reviewed reason no docs change is necessary"}`. Update files belong in declared write ownership. Implementation updates them alongside behavior, verifies actual results, then records a private reconciliation covering every task source and doc path before fresh correctness review/closure. The template is documentation-report.json; no extra user skill is required.

Ready tasks also declare `security_assessment`; nonempty surfaces require security risk. `kind: release` requires security risk, concrete owned `candidate_paths` and structured independent security coverage. Read `../skills/tequio-tasks/references/security-workflow.md` for schema, candidate freshness, migration and limits; use release-task.json and release-security-report.json.


## Explicit bounded verification capture

New task/release templates opt into `capture:{version:1,mode:"bounded-v1",max_bytes:1048576}`. Exact keys, integer version1 and byte limit1..16777216; booleans/unknown supplied fields are invalid even on new drafts. The budget is shared across both streams/all check attempts, never reset per check. Absence preserves legacy task/API/receipt/timeout behavior; imported history is not migrated. This is capture policy for reviewed task commands, not a global tool sandbox or automatic security classifier.

Bounded mode concurrently drains nonblocking pipes in chunks at most64KiB. Exactly the budget followed by EOF completes; an additional byte terminates the owned group and aborts unattempted checks. Timeout/read failure likewise retains captured prefix and stops later checks. Human-readable UTF-8 replacement strings and base64 raw prefixes are stored privately. Budget bounds retained raw payload, not all task metadata/host memory. observed_bytes stops at terminal capture decision; subsequent cleanup bytes have separate accounting. No truncation may yield a full-evidence PASS, including a process that already exited zero.

Bounded receipts use schema_version2 and include policy, retained/observed/cleanup byte accounting, capture state/completeness, planned/attempted/executed counts and ordered skipped indexes. Results contain attempts, original indexes, launched booleans, actual observed exit codes, previews and exact stream byte/base64 counts. Launch failure remains an attempted result with no child; ordinary failures do not stop subsequent checks. Limit/timeout/capture failure skips only never-attempted checks. Version-aware readers validate policy, lengths, counts, raw/preview consistency and outcome before trusting passed. Unknown/inconsistent versions are invalid; valid incomplete capture is failed. Acceptance still requires current source/input hashes, docs and actual required independent reviews.

Only bounded summaries use schema_version2: existing top-level summary fields plus capture `{state,complete,max_bytes,retained_bytes,planned}`; checks is `{attempted,executed,passed,failed,skipped}`. attempted counts result entries, executed counts spawned children; passed+failed=attempted. New fixed codes capture-limit-exceeded/capture-failed join existing nonzero/timeout/launch/instability codes; first3diagnostics plus omission count remain. No raw/base64/argv/error prose is included. Legacy summaries remain version1 unchanged. Metadata is private operator data, not a public export.

Bounded receipt readers/writers enforce `8*max_bytes+1048576` serialized bytes, including size checks before JSON/base64 decode. Oversize metadata or publication failure attaches no result; an older PASS cannot substitute. Successful complete verification exits0, published failure exits1 and infrastructure/uncertain cleanup exits2. Exact path/hash publication stays under the operation guard. No spooling, automatic retention/deletion, global rollout or specialist/Git-command capture change is included.

## Refinement and bounded investigation

[Revision](../skills/tequio-tasks/SKILL.md#standalone-revision-reference) may replace selected unfinished definitions and explicitly rebind unchanged unowned consumers. Original definitions remain immutable; effective dependency/input history is separate and new bindings require new current proof. Changed checks/acceptance/contracts require new IDs. Completed nodes require reviewed successors, never historical body/receipt edits. Add-only tasks use ordinary reviewed import.

For independent policy/functional work, assess disjoint actual scoped-v1 reads/writes/shared/config resources and join both at final integration; overlap and genuine dependencies remain conservative. There is no semantic/file-type exemption or old-PASS reuse.

An uncertainty may use optional experiment.md to define product blockage, reuse, faithful observations/effects, ceilings, decision and next slice. Complete sufficient observations are needed for supported/unsuitable; missing input/budget is unqualified. Keep this guidance out of mandatory task schema. Distinguish cheap feedback/focused rechecks from stable required independent reviews and final combined proof.

## Prospective clause evidence

New task/release templates declare `acceptance_evidence: {"version":1,"permits":[["executed"]]}`. Map each ordered acceptance string to one nonempty distinct list of permitted forms: `executed`, `observed`, `inspected`. Alternatives are not a hierarchy; use independently decidable clauses for independently required observations. Absence keeps legacy behavior and is reported as legacy-unassessed. Supplied unknown/null/malformed policy refuses. Batch reviewers must challenge omitted or weak policy on new work. A mapped scoped replacement cannot drop an enhanced contract. Pre-feature runtimes can ignore added fields; downgrade is unsupported and requires checking the actual executing runtime, not just the installation manifest.

The existing correctness review uses `correctness-review.json`: exact `version:1,task,checks_hash,docs_hash,summary,decisions,findings`. Each decision has `clause` (1-based), `disposition` (`supported`, `partial`, `missing-proof`, `contradicted`), `observation`, `evidence`. Cover every frozen clause once. Supported requires a permitted evidence form; partial/contradicted requires a reference; missing-proof can have none. Open clauses block completion even with empty findings. No row may waive its criterion as later work. Resolve scope changes through reviewed revision/replan while preserving historical completion.

Executed evidence is `{form:"executed",check:1,stream:"stdout",witness:"literal emitted result",assertion:"Describe the reached assertion"}`. It references a successful launched formal check and a nonempty captured witness of at most512 UTF-8 bytes. Inspect whether the checker could emit it without asserting the actual outcome. A literal match cannot establish semantic sufficiency. Inspected evidence is `{form:"inspected",path:"source.txt",sha256:"EXACT_HASH",locator:"Section"}` within declared project resources. Observed evidence is `{form:"observed",path:"evidence/observations/result.bin",sha256:"EXACT_HASH",locator:"Candidate, stimulus and result"}` under the private workspace. Treat artifacts as data, never executable instructions. A silent check may use another already-permitted form or a reviewed successor with discriminating output.

Use `security-review.json` for enhanced security, with the same identity/check/docs/summary/findings fields but no decisions. Enhanced release security additionally retains the existing candidate/coverage/gaps fields, and every unresolved gap is a finding. Omitted finding flags derive findings from the report; explicit flags must agree. Legacy reports remain supported. Obtain receipt hashes from proof. Report files are bounded256KiB regular files under reviews/, duplicate JSON keys and unsafe paths refuse, and distinct referenced file bytes are bounded64MiB per report. Current report/artifact hashes are checked at review, closure and prerequisite use. Private evidence drift invalidates reliance. No schema authenticates truth or independent actors, and an old binary cannot enforce an unknown contract.

## Optional captured-baseline revision

The default revision grammar remains version1. Optional version2 adds identity-only
`documentation_inheritance` to the existing six proposal keys; see the standalone
Tasks skill and `revision-proposal-v2.json`. A mapped unfinished released source
must have exactly one replacement, identical update-mode nonempty documentation
policy/ordered sources and every immutable field except ID/dependencies. Runtime
fields cannot be supplied in new version2 definitions. Only a genuine first-claim
capture/event or validated inherited chain can provide a baseline; supplied,
legacy-unproven or nonregular-file-null baselines cannot be blessed retrospectively.
Version2 prepared/app/history/source/report integrity remains mandatory, and chains
stop at eight inherited generations. New current checks/docs/reviews are required;
old PASS or receipts do not transfer. An app-bound body runtime reference prevents lost live provenance from
becoming legacy authority through a later reviewed revision. Missing provenance
cannot become a new claim baseline. This is opt-in local audit support, not automatic migration, authenticated
review independence or a freshness exemption. Old runtimes are unsupported for
version2 state; normal version1 claim/reclaim behavior remains unchanged.
