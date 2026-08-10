# Roadmap

## v0.1 — Structural contract

- SQLAlchemy/SQLModel and PostgreSQL support.
- Offline snapshots, four-cell verification, evidence, CI-friendly output.

## Candidate v0.2 work

- Alembic snapshot adapter.
- Richer SQLAlchemy relationship and schema inference.
- SARIF and GitHub step-summary output.
- Report-schema migration helpers.

## Later, based on real demand

- Django ORM, Prisma, and Spring/JPA adapters.
- MySQL dialect support.
- Optional runtime query-trace import to reduce static unknowns.

The roadmap is intentionally evidence-driven. SchemaHandshake will not become a migration executor or generic database platform.

