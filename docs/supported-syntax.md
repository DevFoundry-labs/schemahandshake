# Supported Syntax and Limitations

## Python application snapshots

Supported:

- classes with a literal `__tablename__`;
- `Mapped[T] = mapped_column(...)`;
- `name = Column(Type, ...)`;
- literal schema names in `__table_args__` dictionaries;
- literal SQL in `text("...")`;
- literal/f-string SQL passed directly to common `execute(...)` call sites.

Reported as unknown:

- dynamically computed SQL strings;
- ambiguous unqualified columns in multi-table static SQL;
- files that are invalid UTF-8, syntactically invalid, or over the size limit;
- types that cannot be mapped conservatively.

Not yet supported:

- imperative/reflection-based model construction;
- hybrid properties and behavioral ORM semantics;
- Django ORM, Prisma, Java/JPA, Kotlin, or MySQL;
- runtime-generated table/schema names.

## PostgreSQL DDL snapshots

Supported in ordered input:

- `CREATE TABLE`;
- `ALTER TABLE ... ADD COLUMN`;
- `ALTER TABLE ... DROP COLUMN`;
- `ALTER TABLE ... RENAME COLUMN`;
- `ALTER TABLE ... ALTER COLUMN ... TYPE`;
- `DROP TABLE`;
- common PostgreSQL column types, nullability, primary keys, and defaults.

Indexes, extensions, comments, and grants are ignored because they do not change the v0.1 table/column contract. Unsupported table-altering constructs become warnings. DDL directories must form a complete ordered schema, starting with required table creation.

## Live snapshots

The optional PostgreSQL provider captures table/column metadata only. It does not capture views, functions, triggers, permissions, row-level security, generated behavior, or data distribution.

