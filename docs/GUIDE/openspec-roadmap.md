# OpenSpec roadmaps

OpenSpec records specs and changes, but not which of them a goal such as MVP-1 needs. `zinet.openspec.roadmap` reads a plan file
beside the artifacts and builds one graph of both.

## The plan: `openspec/milestones.yaml`

You write it; zinet only reads it. Without it the roadmap has no milestones and every change is unassigned.

```yaml
milestones:
  - id: mvp-1
    goal: A human can review every agent checkpoint     # optional
    target: 2026-12-31                                  # optional
    must:
      - add-checkpoint-engine
      - {change: add-review-console, size: M}           # size is optional: S, M or L
  - id: mvp-2
    must:
      - {change: add-roadmap-page, size: M}             # no such change yet: shown as planned
    optional:
      - {change: add-roadmap-graph-view, size: L}
```

- An item is a change's folder name, without the archive date. A legacy `<repo>__<change>` folder also matches `<change>`.
- An item belongs to one milestone. Repeated ids or items, other sizes and unknown keys are errors.
- Only `must` items count towards a milestone; `optional` ones are reported separately.

## States

| What | State | Meaning |
|---|---|---|
| change | `planned` | named in the plan, no folder yet |
| change | `active` | unarchived, with open or no tasks |
| change | `complete` | unarchived, all tasks checked |
| change | `archived` | under `changes/archive/` |
| spec | `published` | has `specs/<capability>/spec.md` |
| spec | `draft` | only in unarchived changes |

**Done means archived.** A `complete` change still counts as remaining. Tasks are counted as the `openspec` CLI counts them: any
list item with a box, done only when the box holds `x`.

## The graph

| Layer | Nodes | Depends on |
|---|---|---|
| primitives | `doc:<change>/<explore\|proposal\|security\|design\|tasks\|verify\|review\|specs/capability>` | nothing |
| concepts | `change:<name>`, `spec:<capability>` | a change on its documents; a spec on the changes touching it |
| applications | `milestone:<id>` | its changes |

State, task counts, sizes, progress and paths (relative to `openspec/`) are in each node's `meta`. The graph passes
`zinet validate` and works with `zinet render`. A planned change has no documents, so `zinet validate --strict` reports it as
`not_reducible`. The same files always give the same text.
