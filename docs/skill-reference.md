# Tequio skill reference

## Everyday flow

Optional preparation: `$tequio-briefing` shapes intent through focused questions, then hands the concise brief to Explore. Skip it when a usable brief exists. Explore owns research whether existing material is available or not; briefing is not a fifth required development phase.

`$tequio-explore` → `$tequio-design` → `$tequio-tasks` → `$tequio-build`

`$tequio-status` explains where you are, the next step and remaining work.

## Core daily flow (5)

These are the normal starting points. A usable brief can go straight to Explore.

| Skill | Use it to |
| --- | --- |
| `$tequio-explore` | Investigate the brief and current source; establish requirements and contracts. |
| `$tequio-design` | Turn current analysis into a bounded architecture and delivery plan. |
| `$tequio-tasks` | Specify dependency-aware tasks and obtain distinct batch reviews before import. |
| `$tequio-build` | Implement ready work with current checks, documentation and independent review. |
| `$tequio-status` | Read where work stands and identify the next useful action. |

## Session & Recovery (4)

Use these when shaping intent, changing sessions or revising direction.

| Skill | Use it to |
| --- | --- |
| `$tequio-briefing` | Shape an idea into a usable brief; optional when a brief already exists. |
| `$tequio-handoff` | Save evidence, current state and a concrete next action. |
| `$tequio-pickup` | Reconcile saved context with actual files, receipts and live work. |
| `$tequio-redirect` | Revise affected planning and tasks after requirements or evidence change. |

## Advanced / Governance (8)

These are direct supporting entry points. Tasks and Build still include their required checking and independent review responsibilities; advanced placement does not make a required gate optional.

| Skill | Use it to |
| --- | --- |
| `$tequio-check` | Execute a task's declared checks and inspect acceptance evidence. |
| `$tequio-inspect` | Independently assess actual behavior, integration and requirement coverage. |
| `$tequio-challenge` | Challenge failure and security scenarios; retain unresolved findings. |
| `$tequio-learn` | Maintain reusable guidance from demonstrated learning. |
| `$tequio-explain` | Explain a project topic through a grounded interactive lesson. |
| `$tequio-package` | Prepare and inspect a selected local release candidate without publishing. |
| `$tequio-routing` | Control optional workspace model-routing preferences; never select or launch models. |
| `$tequio-specialists` | Research, author and qualify project-specific specialist packages when needed. |

Only these names are installed; no old skill aliases are retained. Internal Python lifecycle verbs and existing workspace state remain separate from public skill names. Upgrades remove unchanged installer-owned obsolete entries while retaining project-owned specialists and workspaces.

With a custom installation prefix such as `team-`, instructional Markdown in both discovery skills and bundled skill/reference copies uses invocations such as `$team-tequio-tasks`. Only whole known workflow invocation tokens are rendered. Bundled paths such as `.tequio/skills/tequio-tasks/SKILL.md` and reference frontmatter retain their asset identity. Unknown or already-prefixed tokens and source files are preserved; manifest hashes bind the rendered installed bytes. Default installation remains unprefixed.

## Optional project explanation

`$tequio-explain` explains a named project topic through a grounded offline interactive lesson and safe owner-selected delivery. With no topic, infer only an unambiguous immediate subject or ask one short question. The complete reference and HTML shell are installed with default and prefixed discovery. Learn/codify and the four development phase mappings are unchanged. See [Explain artifacts](explain-artifacts.md).
