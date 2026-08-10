from schemahandshake.domain import TypeFamily
from schemahandshake.type_utils import normalize_type, types_compatible


def test_normalize_common_python_and_postgres_types() -> None:
    assert normalize_type("Mapped[int]") == TypeFamily.INTEGER
    assert normalize_type("VARCHAR(255)") == TypeFamily.TEXT
    assert normalize_type("TIMESTAMPTZ") == TypeFamily.DATETIME
    assert normalize_type("JSONB") == TypeFamily.JSON
    assert normalize_type(None) == TypeFamily.UNKNOWN
    assert normalize_type("Geography") == TypeFamily.UNKNOWN


def test_compatibility_is_conservative() -> None:
    assert types_compatible(TypeFamily.TEXT, TypeFamily.TEXT) is True
    assert types_compatible(TypeFamily.NUMERIC, TypeFamily.INTEGER) is True
    assert types_compatible(TypeFamily.INTEGER, TypeFamily.NUMERIC) is False
    assert types_compatible(TypeFamily.UNKNOWN, TypeFamily.TEXT) is None
