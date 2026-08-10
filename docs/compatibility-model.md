# Compatibility Model

SchemaHandshake evaluates four pairings for every release candidate.

## Matrix

| Key | Purpose |
|---|---|
| `old_app_old_schema` | Baseline consistency. A failing baseline makes other conclusions suspect. |
| `old_app_new_schema` | Expand-first safety while old instances remain live. |
| `new_app_old_schema` | Application rollback/canary compatibility before schema rollback. |
| `new_app_new_schema` | Target-state structural compatibility. |

## Decisions

`forward_rollout_ready` requires no errors in old/old, old/new, and new/new.

`app_rollback_ready` additionally requires no errors in new-app/old-schema.

`strict_ready` requires all four cells to be `PASS`, with no warnings or unknowns.

## Status semantics

- `PASS`: all observed structural requirements are satisfied and no unknowns exist.
- `WARN`: no contradiction was found, but some behavior or type is unresolved.
- `FAIL`: at least one required table/column is absent or one known type family is incompatible.

Warnings do not prove safety. Teams that require complete static confidence should use `--policy strict`.

## Type families

SchemaHandshake compares conservative families: integer, numeric, text, boolean, datetime, date, UUID, JSON, binary, and array. Unknown types warn. Exact families match; integer storage may satisfy a numeric-reading requirement. Other cross-family conversions fail.

## Evidence

Every finding carries source or DDL evidence when available. Because snapshots are structural, evidence identifies declarations and statements—not runtime query traces.

