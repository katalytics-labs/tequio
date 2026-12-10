# Reviewed backlog revision

Use Redirect/Tasks to refine a bounded part of a current backlog. Broad `replan --reason TEXT` remains available when the remaining plan needs replacement: it supersedes unfinished work and invalidates phase receipts. Revision preserves unaffected definitions and uses explicit per-consumer dependency changes. It does not infer semantic compatibility or waive current acceptance.

Installed projects use the standalone revision reference in `.tequio/skills/tequio-tasks/SKILL.md`; the source `docs/` tree is not an installed payload.

## Proposal and commands

All commands use `python3 bin/tequio --project ROOT --workspace NAME` before the command below. Proposal/report paths are workspace-relative JSON files.

```text
revise preview --proposal tasks/refinement.json
revise prepare --proposal tasks/refinement.json --author AUTHOR
revise review REVISION --actor CORRECTNESS_REVIEWER --kind correctness --report reviews/revision-correctness.json
revise review REVISION --actor REDTEAM_REVIEWER --kind redteam --report reviews/revision-redteam.json
revise status REVISION
revise apply --revision DIGEST
```

Preview and status are read-only: they do not initialize revision schema, locks or attempts. Preparation returns `revision` plus preview fields; use that exact identity to review/apply. Status distinguishes `review-required`, `reviewed` and `applied`. Apply returns `revision`, `superseded`, `imported` and `rebound`; a validated repeat also reports `already_applied`. Author, correctness reviewer and red-team reviewer must be distinct actual actors. Review uses the existing task-review report coverage and binds the revision operation, proposal, prospective graph and current context. Reports contain exactly `operation: "revision"`, `revision: DIGEST`, a substantive `summary` (at least 80 characters), normal task-review `coverage` and `findings`. Use the maintained task-review coverage areas and no unresolved findings; do not submit an import report with a renamed identity. Ordinary import reviews cannot authorize revision. Identity fields are local audit metadata, not authentication.

Version 1 accepts exactly these keys:

```json
{
  "version": 1,
  "reason": "Split one producer while retaining its unchanged consumer",
  "supersede": ["PRODUCER"],
  "replacements": {"PRODUCER": ["PRODUCER-A", "PRODUCER-B"]},
  "tasks": [],
  "rebindings": [{"consumer": "CONSUMER", "from": ["PRODUCER"], "to": ["PRODUCER-A", "PRODUCER-B"]}]
}
```

This illustrates the envelope only: `tasks` must contain full valid new definitions for both replacement IDs before submission. Reason must be nonblank. Selected old IDs and new IDs are unique; every selected old ID maps to a nonempty unique list of newly defined IDs, and every new definition is covered. Replacement relations record lineage; they create no implicit graph edges. New tasks declare their own dependencies and pass normal source, readiness, specialist, documentation and security validation.

Each rebinding has exactly `consumer`, `from`, `to`. Dependency vectors are ordered unique ID arrays; `from` must equal the current effective vector. Cover every unfinished incoming edge to superseded work. Duplicate edges, missing/superseded targets, cycles, self-dependencies, reused IDs and empty material changes refuse. For a rebind-only proposal, `supersede`, `replacements` and `tasks` are empty and `rebindings` is nonempty. Add-only work uses ordinary reviewed import, followed by a rebind-only revision if needed.

## Identity, evidence and impact

Only definition-unchanged, unowned unfinished ready/draft/eligible blocked consumers can be rebound. Changed acceptance, checks or contracts require new task IDs. Preview exposes supersessions/new IDs, old/new dependency vectors, affected unfinished descendants, completed historical consumers, retained identities, digests and blockers; it omits tokens and task/report prose.

SQLite retains original definitions, including original `depends_on`, and raw checks/docs/reviews/events. Append-only revision intent, review, application and dependency/input-binding history support a separate current projection. Lifecycle, recursive freshness, reporting, integration and later import validation resolve effective dependencies centrally. A rebound consumer retains its ID and definition but receives a new input binding salted by the revision in every freshness mode. Affected unfinished descendants also receive refreshed current input bindings so they can execute against the revised graph; their earlier proof is stale. Only explicitly listed direct consumer edges change; downstream input rebinding creates no implicit task alias or extra graph edge. Old checks/docs/reviews remain historical and cannot satisfy current acceptance, even with identical project bytes. Obtain new current checks, reconciliation and required actual reviews.

Done nodes cannot be rebound or superseded. A completed consumer keeps its historic edge/body/result; if its prerequisite becomes superseded, that dependency acceptance is noncurrent for unfinished downstream work. Continuing it requires a reviewed new task. For completed policy work needing change, import a reviewed successor normally, then explicitly rebind unfinished integration consumers; never rewrite or inherit historical approval.

With no overlay, existing hashes/read behavior remain unchanged. Unaffected evidence survives only where its actual declared resources, sources, phases and dependencies remain current. Revision neither edits phase files nor refreshes/deletes approvals. Required analysis/plan receipts must already be current; requirement/source changes still invalidate affected proof normally.

## Atomic application and recovery

Prepared identity binds exact proposal content/canonical meaning, prospective graph, phase/source/task-review context, relevant task state/ownership/results/edges/input bindings and report hashes. Apply revalidates under existing operation-guard-before-database ordering, project claim coordination and sorted nonblocking affected operation guards. Affected transitive unfinished descendants are included. Running/review/owner-bearing tasks, held/live/unknown verification and unresolved blocked attempts refuse, including expired leases. Inspect genuine handles; revision never kills/reassigns agents or disturbs unrelated active work.

Before revision, an ordinary owner release now clears owner/token/lease and current checks/reviews, retaining the claimed actor in event history. If an older controller left a released-ready owner, use supported `recover` only after inspecting actual activity: the row must be ready with a nonempty owner and null token, lease, checks and reviews. This normalization does not require fresh execution dependencies. It refuses ordinary unowned-ready or inconsistent rows and held/live/unknown verification even with a stopped-check acknowledgement. A known absent recorded group may be reconciled through the existing guard. Revision continues to reject every owner-bearing row; it never clears ownership or weakens that refusal itself. Normal recovery of running/review/blocked work, current dependency/phase requirements and independent revision review still apply. Never edit a workspace database or remove a lock file to normalize ownership.

One immediate SQLite transaction applies supersessions, new tasks, bindings and application event together or rolls back. No postcommit per-ID task-file writes are required; stored proposal/intent remain inspectable after refusal/failure. Retry an exact already-applied digest returns its recorded outcome after integrity checks without duplicate mutation. Changed content/context/report requires reconciliation and fresh preparation/review. A recorded application is distinct from later workspace readiness and qualification. Do not repair state by editing SQLite.

Mutations run only at the original controller; linked-lane mutation refuses and read-only observations follow controller routing. Revision schema is lazy/versioned; supported entry points reject unsupported capability versions/corruption. Back up and explicitly upgrade the controller before first apply. Downgrade of an overlay workspace is unsupported: an old 0.12 runtime cannot automatically enforce a future capability marker. Do not open a revised workspace with it or mutate historical runtime snapshots to pretend protection exists.

## Stale completed prerequisite recovery

See [supported successor recovery](prerequisite-recovery.md). Add reviewed fresh successors through normal import/lifecycle, then explicitly rebind unfinished consumers; completed bodies/results remain historical. Revision context still hashes historical sources/state but excludes completed specialist bindings from live resolution. Current new/unfinished tasks retain qualification checks. Snapshot-only drift does not waive fresh acceptance, and exact historical changed paths cannot be reconstructed from aggregate hashes alone.

## Acceptance evidence policy

Revision preparation validates a supplied `acceptance_evidence` contract just like ordinary batch authoring and reports enhanced/legacy proposal counts. A mapped replacement of an enhanced task cannot omit its policy. Changes to acceptance, permitted evidence or required observations require reviewed new definitions; they cannot be waivers in a completion report. A frozen write boundary limits repairs, not findings: retain a failed/unverified acceptance decision and revise the affected unfinished task, or create a fresh successor and explicitly rebind unfinished consumers when the earlier task is complete. Preserve original definitions, observations and completion history. Broad replan has no machine-readable replacement map; reviewers must guard against acceptance narrowing. See [acceptance evidence](acceptance-evidence.md).

## Opt-in captured documentation inheritance (version 2)

Version 1 remains the default grammar and retains its response, claim/reclaim and
fresh-evidence behavior. Version 2 adds exactly one key to the existing six:
`documentation_inheritance`, a nonempty object mapping a new task ID to its
selected predecessor ID. Each mapped predecessor must have exactly that one
replacement. Values are identities only; no baseline digests, commits or evidence
receipts may be supplied. New version2 definitions reject runtime fields such as
`documentation_baseline`, `inputs`, specialist bindings and prior receipts.
The synthetic opt-in envelope is `templates/revision-proposal-v2.json`; substitute
actual matching definitions and an eligible existing source before use.

Inheritance is deliberately narrow. The predecessor must be unfinished, released,
unowned and free of live/unknown verification operations. Its documentation
policy must be `update` with nonempty owned paths, identical to the replacement;
ordered sources and all immutable fields other than ID/dependencies must also
match. Changes to acceptance, checks, writes, qualification requirements or docs
policy cannot inherit. Completed tasks cannot be rewritten through this feature.

A genuine new first claim computes the baseline and records versioned capture
metadata plus a matching capture event in the same SQLite claim transaction.
Definition, exact baseline and event bytes are integrity-bound. A null entry means
an actually absent file. Existing directories and other nonregular states cannot
obtain capture eligibility. Existing supplied or legacy baselines retain ordinary
claim/reclaim behavior but are not retroactively authenticated or silently
recaptured after edits. Without a genuine capture or a valid inherited chain,
version2 inheritance refuses; hashing an old stored value now does not prove its
original observation. No automatic historical migration is provided.

Preparation and both actual revision reviewers bind the mapping, source body and
projection, capture/event reference, baseline, current doc bytes/modes and graph.
Apply rechecks them under the existing ownership/operation guards, then atomically
stores the new inherited baseline, version2 effective binding/history, app-bound
required-provenance reference and capability marker. Source body/history and raw
receipts remain unchanged. Public operator preview exposes only mapping identities
and a capture-material hash; full baseline material stays in private intent/state.
Compact revision preserves the actionable mapping without printing raw baselines.

Each current version2 binding revalidates definition/history/application, actual
revision report hashes, immutable origin, source body/projection, capture/event,
chain and target-baseline equality. The provenance identity participates in input
salting. A small versioned `documentation_provenance` runtime reference in the
new target body binds its origin and provenance hash to the original application;
it is excluded from immutable definition hashing but checked on every relevant
binding resolution. Missing live metadata cannot erase this obligation or be
washed into new legacy authority by a later reviewed revision. A new target's existing `inputs`
slot retains the salted expected-input witness: even losing both live binding and
required-provenance pointers cannot silently make it an executable legacy task.
Normal later version1 rebindings preserve inherited provenance and workspace
capability2. Chains permit at most eight inherited generations and refuse cycles
or deeper continuation. Repeat apply validates retained evidence rather than
recreating or silently repairing it.

A carried-forward real doc change can satisfy the new task without a dummy edit;
unchanged docs still fail. Checks, source-to-actual documentation reconciliation,
applicable independent reviews and acceptance decisions must all be newly obtained
for the replacement. No source PASS, documentation receipt or review transfers.
Corrupt/missing provenance blocks execution/current proof but does not prevent the
ordinary token-authenticated release of a claim; release grants no new acceptance.

Supporting runtimes refuse missing/unsupported/corrupt capability state. Older
runtimes cannot retroactively be made to honor a future marker: using them with a
version2 workspace is unsupported and prohibited, not technically guaranteed
impossible. Metadata/event/report hashes are local audit integrity, not
cryptographic authentication against a malicious local owner rewriting all state.
This feature changes neither specialist freshness nor completed-prerequisite
validity, dependency ownership, required independent actors or publication scope.
