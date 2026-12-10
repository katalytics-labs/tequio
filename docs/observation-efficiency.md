# Backend observation efficiency

The Python API `Workspace.status(active=True)` returns the same active projection
as `reporting.active_status(workspace.status())`, with exact all-state counts and
selection metadata. The default remains full history. Active observation retains
all active-row checks, global phase/workflow orientation, peer capacity,
integration and execution-checkpoint observations. Unknown lifecycle states stay
visible. Terminal rows retain JSON/identity and applicable freshness-shape checks, plus
verification path/symlink and lease-shape validation, but omit unnecessary detailed
verification/check/documentation projections that cannot influence active
orientation. Terminal rows with retained verification files still run the full
operation-safety observation, preserving metadata and OS-observation failures;
fileless history avoids that observer. Corrupt historical JSON, invalid stored task identifiers, malformed freshness
under stale phases and unsafe verification paths still refuse. Historical operation details remain available in full status; they do not
become active operations merely because their lifecycle row is terminal.

This optimization changes observation work, never prerequisite validity. Active
consumers still recursively validate completed prerequisites, their inputs,
outputs, acceptance evidence and scoped snapshots. A changed completed result
blocks its consumers in both paths. No current-PASS or filesystem hash cache is
introduced. The read-only database observation is not an atomic filesystem
snapshot, a privacy-certified export or authorization to recover a task.

`TaskReview.diagnostics(tasks)` provides explicit advisory preflight independently
of preparation and revision identities. It compares each specialist's declared
project context with task write resources using normalized path ancestry. Exact
and directory overlaps name the task, specialist, context and write resource.
Missing registries, unavailable or changed qualification remain visible issues;
observation creates no registry, exercises no specialist, rewrites no definition
and grants no waiver. Default preparation and revision responses are unchanged.
CLI opt-in wiring is a separate adapter responsibility.

`Factory.diagnostics(id)` reports current, context-changed, package-changed or
unavailable state. Current context drift can name declared snapshot keys because
the registry retains their original hashes; malformed snapshots remain
unavailable without echoing arbitrary stored error prose. Qualification receipt,
capture and report integrity are checked by ordinary resolution. Byte equality
cannot establish normative compatibility or authenticate reviewer independence.

`Workspace.task_diagnostics(task)` provides allowlisted causal categories for
specialist context/qualification/binding drift, task inputs, owned output,
recursive prerequisite and retained result snapshot drift. Unavailable evidence
stays unavailable. Aggregate snapshots cannot reconstruct exact historical changed
paths, and these diagnostics do not replace lifecycle acceptance checks.

## Bounded synthetic measurements

`tests/test_efficiency_backend.py` runs direct APIs without CLI or installation
fixtures. For each 100-row and 1000-row terminal history plus one ready task, it
records three samples of full/active serialized bytes, elapsed time and
verification-observer calls, asserting active/full projection equality. Observer
calls fall from 101/1001 to one for these fixtures. A shared completed prerequisite
with two consumers separately checks parity and three timing/byte samples before
an output mutation demonstrates fail-closed dispatch in both paths. Active claims,
peer capacity, integration invalidity, unknown operation metadata, unknown
lifecycle states and corrupt history are also exercised.

Preserved verification-path scans and any retained operation observations remain linear in history
size and can dominate observation time. The corrected implementation therefore
has a much narrower elapsed-time gain than its detail-observer count reduction
might suggest; shared-DAG timings can be nearly equal. These are fixture-specific
observations, not universal latency, model token or billing claims. Active dependency validation and global observations remain real
costs. Tests create all temporary material under the repository's ignored local
temporary directory; their synthetic qualification actors test mechanics only and
do not constitute actual independent engineering review.
