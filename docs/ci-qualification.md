# POSIX CI qualification

`.github/workflows/qualification.yml` defines six source checks: `ubuntu-latest`
and `macos-latest`, each on CPython 3.11, 3.12 and 3.14. It runs on pushes, pull
requests and manual dispatch. A workflow definition is not compatibility evidence;
see [actual qualification and limits](compatibility.md).

Each job runs the full unittest suite and the quickstart, existing-project and
integrated-build demos. The demos exercise deterministic examples and intentionally
retain their independent-review boundaries; they do not demonstrate model reasoning.
The suite and each demo have separate steps. After successful checkout and Python
setup, a failed test or demo does not suppress later examples. Failed steps still
fail the job. Cancellation, timeout or failed setup means incomplete qualification,
not a pass. Each cell has a 20-minute ceiling; matrix fail-fast is disabled.

Logs identify the source SHA, Python version, platform and architecture. Consult
the job's setup log for the exact runner image: `-latest` labels can move. A green
matrix qualifies only the observed combinations and exact source, not every Linux
distribution, container init, filesystem, Windows or WSL environment.

## Permissions and dependencies

The workflow uses only pinned checkout and setup-python actions, `contents: read`,
and checkout with `persist-credentials: false`. It has no publishing, deployment,
package installation, custom secrets, caches or artifact-upload steps. The actions
use GitHub's automatic limited job token for source/interpreter access; it is not
persisted for project commands. Python execution uses the standard library only.

Pins were checked against the official [checkout v7.0.1 release](https://github.com/actions/checkout/releases/tag/v7.0.1)
and [setup-python v7.1.0 release](https://github.com/actions/setup-python/releases/tag/v7.1.0).
The [runner image inventory](https://github.com/actions/runner-images) describes the
moving hosted environments. Interpreter availability is established by actual
setup results; a missing interpreter remains an unqualified cell. Third-party
JavaScript actions are CI tooling, not added Python runtime dependencies.

Machine-local `tools/check_checkout.py` identity validation is not a hosted CI
step: hosted clones do not have the canonical development machine's local Git
configuration. Tests for checkout tooling use isolated fixtures. CI does not
initialize another development controller or install into an owner's project.

## Running and retaining qualification

Prepare and independently review the local candidate first. A private push and
hosted execution require explicit owner authorization; installing this workflow
locally grants neither. Keep private project state, reports and unrelated files
out of staged source and logs. Never copy a private workspace into CI fixtures.

Use an initial six-cell probe before making compatibility claims, then a fresh
six-cell run on the final integrated candidate. Retain run/job links, exact source
SHAs, image/interpreter observations, executed steps and failures in private
qualification evidence. Inspect all cells and all four validation steps; a green
aggregate without that evidence is insufficient. Reserve at most two focused
correction iterations after the initial probe. Beyond that ceiling, retain
findings and plan the next bounded correction rather than retry indefinitely.

In particular, orphan reaping can differ between POSIX hosts. Existing tests
exercise killed controllers, live child groups, lock exclusion, timeout and capture
cleanup. Do not weaken a live/unknown process guard or skip its assertions to make
Linux green. A demonstrated fixture defect needs a reviewed successor with
faithful supervision/reaping; a production defect needs bounded design and
security assessment. Changes to completed producer inputs require supported
successors/rebinding and fresh affected proof, never an old-PASS override.
