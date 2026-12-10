# Active status

`python3 bin/tequio --project /path/to/project --workspace main status --active`
returns detailed entries for every task except `done` and `superseded`. This includes
blocked and draft tasks, running and review claims, and any unfamiliar stored state.
Task order is unchanged. No rows or receipts are changed.

`status` without flags retains the existing full response; `status --all` explicitly
requests that same view. `--active` and `--all` are mutually exclusive. These flags
apply only to `status`; doctor, hook, checkpoints, resume and the Python
`Workspace.status()` API keep their existing behavior.

The active view adds `task_counts` across **all tasks in the selected workspace**,
including zero entries for draft, ready, running, review, blocked, done and
superseded. Unfamiliar states have their own counts. Peer workspace claims can
still affect capacity, but are not added to these workspace totals. `selection`
contains `mode: "active"`, `total_tasks`, `returned_tasks` and `omitted_tasks`.
For a missing or empty workspace these totals are zero; missing-workspace
orientation is preserved without initialization.

All other observations remain those of the full response: workflow counts and
next action, phase staleness, execution/checkpoint information, integration and
Git-lane diagnostics. An active claim is still not proof of a live agent.
Inspection does not grant recovery authority or certify acceptance.

The CLI uses `Workspace.status(active=True)` to avoid unnecessary fileless
terminal detail observations while preserving the same active projection and
exact history counts. Historical shape/path validation, retained operation
observations and completed-prerequisite checks remain real work; see
[backend observation efficiency](observation-efficiency.md) for the precise
boundary and synthetic measurement limits. The default `Workspace.status()`
continues to compute full history.

Integration/lane sections remain full, so this is neither a fixed byte limit nor
a public-safe export. Historical details remain available through the default
view. Counts are exact for the task rows observed; the entire multi-source report
is not an atomic filesystem snapshot.
