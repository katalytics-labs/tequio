# Efficient checks with unchanged protection

## Establish ownership first

Tequio does not install or generate a generic pre-push scanner. A project's hook,
classification ledger, reviewed inventory and exception rules belong to that
project. Inspect their actual source before changing behavior. Source checkout
`tools/public_inventory.py` is a separate development-only inventory helper:
it reads one exact committed source tree, enforces its existing path/mode boundary
and hashes bytes. It is not a content-secret detector, a push hook, an export
writer or publication authorization. Changing Tequio guidance does not upgrade
an existing project's hook or silently replace a custom policy.

## Separate reusable facts from contextual decisions

Use one invocation-local Git object reader, such as `git cat-file --batch`, rather
than a process per file. Read each distinct content identity once while the
bounded cache fits. Keep content facts (digest and byte-analysis results) separate
from acceptance. Evaluate each commit's path, basename, mode, reviewed inventory,
classification, exact exception spans and current rules. The same bytes at another
path may require refusal. A final tree/path decision can be reused only with an
exactly equivalent tree and every policy/rule/context input; a blob hash alone
cannot authorize anything. Inspect commit metadata independently.

Enumerate every outgoing commit reachable from every attempted update, including
merge ancestry and introduced-then-removed content. Deduplicate overlapping update
sets without reducing inspection to the final tip or working-tree diff. Define
new-branch, deletion, unavailable-object and non-fast-forward behavior explicitly.
Recheck the actual approved destination, current visibility and fast-forward
relationship for the attempted update; they are not reusable content facts.

Start without persistent caching. Only add successful-result persistence after
measuring a meaningful need. Such a cache would require owner-controlled private
storage, repository/object identity, scanner implementation/rules and full context
binding, atomic publication, bounded size and defined invalidation. Unknown,
corrupt or incomplete entries require real verification. Never retain raw content,
secrets or matched excerpts. No persistent acceptance cache is supplied here.

## Bound work and show actual progress

Parse exact batch object identities/types/lengths and terminators; truncated,
missing or malformed responses fail. Preserve NUL-delimited paths, Git object
formats, file modes, binary and encoding policy. Streaming byte analysis must
retain sufficient overlap for patterns crossing chunk boundaries. Do not introduce
binary or decoding exemptions as an optimization.

Bound object size, total bytes, cache entries/retained facts, command output and
wall time. Exhaustion means incomplete/refused: inspect the named budget and actual
candidate, then explicitly retry with reviewed limits or split genuinely separate
work. Never silently skip objects, emit PASS from truncated output, disable a hook
or automatically increase limits. On cancellation, stop and reap owned children;
unknown cleanup is not permission to overlap another check.

Write progress to stderr at bounded intervals, including during slow object reads:
total/completed commits, unique blobs read/scanned, reuse, bytes and elapsed time.
Preserve hook stdin/stdout protocols. Counters should not include paths, matched
contents, secret excerpts or speculative ETAs. Final outcome and incomplete-state
reporting must remain distinct from progress. A cached byte fact is not a fresh
acceptance receipt or independent semantic review.

## Source reference and bounded qualification

The source helper uses `tools/git_objects.py` for one bounded object stream and
invocation-local digest reuse. Its optional `--progress` leaves stdout JSON intact.
Regular Git command capture is capped at 16 MiB/120 seconds; object reads default
to 64 MiB per object, 512 MiB total, 100,000 objects and 120 seconds. These are
resource refusals, not a claim that a larger otherwise-permitted file is unsafe.
No destination is created, no credentials are inspected and no remote is contacted.

Source-only `tests/git_scan_reference.py` is an intentionally synthetic policy
example, not an installed guard or a real credential detector. It demonstrates
both rules on every byte analysis, per-commit contextual decisions, exact private
exception spans and a separate public mode that never uses them. It holds no
persistent acceptance entries. This example supports only exact direct-commit branch
updates; annotated tags/other object updates, deletion and non-fast-forward updates
are explicitly refused, not silently omitted. Its baseline repeats byte work using batch reads;
its optimized mode reuses only byte facts. Neither is claimed to reproduce any
existing project's scanner. Tests cover removed content/metadata, merge ancestry,
multiple updates, policy/rule/exception drift, binary/encoding policy, path/mode
refusals, malformed streams, limits and cancellation. Custom policy adoption needs
comparison with that project's actual maintained baseline.

Run from a source checkout:

- `python3 -m unittest discover -s tests -p test_git_object_reads.py -v`
- `python3 -m unittest discover -s tests -p test_development_tools.py -v`

`tools/benchmark_git_reads.py` builds one disposable 6,000-file/43-commit fixture.
Supply a trusted snapshot of the maintained inventory helper with
`--baseline-inventory PATH`. It measures that helper versus the batched inventory
on one tip, then separately measures repeated byte work versus reuse across the
synthetic history. Retain actual wall time, payload bytes, unique work, Git process
count, per-worker peak RSS and progress; do not conflate these comparisons or claim
an existing hook speedup. Fixture setup and measurement metadata are outside timed
workers. Worker stdout is limited to 16 KiB and time to 360 seconds; progress has
bounded intervals. Preserve completed worker measurements if a later worker fails.
Run a small smoke fixture before the representative workload; do not repeatedly
rerun an expensive baseline to decorate another receipt.

## Keep release authority separate

A private-development guard enforces its actual destination and repository policy.
Public packaging still needs an explicit reviewed allowlist, selected immutable
source, exact byte digests and actual semantic review where required. A private
exception or scan cache never authorizes public material. Preparation and
publication remain separately authorized operations. After a correction, use
narrow faithful feedback for affected behavior, then current required integrated
proof; do not rescan unchanged content merely to manufacture another receipt.
