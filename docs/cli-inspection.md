# Focused private CLI inspection

Existing full default responses and direct Python APIs retain their contracts.
Choose an explicit project and workspace. These are local operator views, not
public exports or authorization to claim, recover, publish or accept work.

## Active status and one task

`status --active` uses the qualified backend active path and returns exact
all-state counts and returned/omitted totals once. Global workflow, phases, peer
capacity, integration and execution advisories remain. Unknown lifecycle states
stay visible and actual completed prerequisites still undergo recursive freshness
checks. `status` and `status --all` retain full history. Existing `proof TASK`,
`progress TASK`, `verify --summary` and `resume --summary` remain available.

`show Task-A` reads one task's stored immutable definition, current effective
dependencies, lifecycle, allowlisted checks/docs/review states and evidence
references, and causal diagnostics. It does not build full workspace status.
Definition fields are explicitly allowlisted; supported nested contracts strip
unknown keys and reject malformed field types. Runtime fields, claim tokens,
raw check output, unrestricted events, report prose and owner/reason fields are
omitted. Declared checks, acceptance, sources and handoff prose remain private
operator material and can themselves be sensitive; this is not content sanitation
or a permission to share the definition.

Missing tasks in an existing workspace fail. Missing workspaces return the usual
read-only intake guidance without initialization. Corrupt bodies/contracts refuse;
missing/stale/failed/invalid/unavailable evidence stays explicit. A registered lane
routes inspection to its original controller, while lifecycle mutations still
require the original controller. The task/evidence observation is sequential,
not an atomic filesystem/SQLite snapshot or a new semantic certification.

## Compact checkpoint publication

`checkpoint --summary TEXT --next TEXT --compact` writes the same complete
checkpoint as the existing command. Only stdout is compact: schema version, exact
saved time and private path/hash, checkpoint version, phase/context digests,
policy state/digest and task totals/counts. Summary/next-action prose and detailed
tasks are omitted. The returned checkpoint object is encoded using the existing
`core.write` text format with the same default text encoding/newline handling
to bind the exact publication on supported POSIX hosts; rendering never rereads a
potentially replaced `checkpoint.json`. A publication failure propagates without
a compact success response. The mutable path may subsequently change; the hash
identifies the publication at that time, not a promise of permanent retention or
an atomic observation of later disk state. The full default response is unchanged.

## Compact revision and explicit diagnostics

`revise preview --proposal tasks/change.json --compact` and
`revise prepare --proposal tasks/change.json --author AUTHOR --compact` retain
revision identity, proposal/context/graph hashes and actionable scope/blockers.
Only the unaffected historical ID array becomes exact total/returned/omitted
counts. Preparation retains the complete intent in SQLite; the compact reference
names `state.sqlite3` and its `revision-intent:DIGEST` metadata key. Preview remains
read-only and invents no stored receipt. Request the existing full preview without
`--compact` to inspect omitted history. Actionable scope can still be large; this
is not a universal byte cap or a cheaper acceptance gate.

Add `--diagnostics` explicitly to `prepare-tasks`, `revise preview` or
`revise prepare` to render the backend's advisory specialist-context/write overlap
API. Default envelopes and reviewed identities stay unchanged. Task diagnostics
revalidate the canonical batch/context identity; revision diagnostics compare the
exact proposal bytes with the observed proposal hash before rendering. A changed
input refuses rather than silently attaching diagnostics for a different proposal.
Existing preparation and revision refusals remain authoritative. Missing or stale
specialists stay unavailable; diagnostics creates no registry, runs no exercise,
qualifies nothing and waives no review. A new task can fail normal preparation
before advisory diagnostics are available; use the direct advisory API for
preparation-time investigation without treating it as readiness authority.

## Compatible argument forms

`claim Task-A --owner WORKER` aliases `claim --task Task-A --owner WORKER`.
Omitting both still selects the next ready nonconflicting task. Likewise,
`revise apply DIGEST` aliases `revise apply --revision DIGEST`. Supplying both
identity forms refuses, even if they match. Revision apply still requires one
identity and all normal exact-current reviewed gates. Token requirements, wrong
owner refusals and existing exit behavior are unchanged.

Focused synthetic CLI tests exercise these actual command paths, exact checkpoint
bytes and replacement race, revision identity/omissions, read-only routing and
malformed state, diagnostic input binding, compatible aliases and unchanged gate
refusals. Fixture review records test mechanics only; actual independent engineering
reviews remain separate. Byte comparisons are fixture-specific, not inferred
model-token, billing or whole-session productivity measurements.
