"""Pure unit tests for compute_schema_hash -- no database needed."""

from app.connectors.base import (
    ColumnMetadata,
    DatabaseMetadata,
    ForeignKeyMetadata,
    IndexMetadata,
    SchemaMetadata,
    TableMetadata,
)
from app.services.schema_hashing import compute_schema_hash


def _metadata(table_names, column_names):
    columns = [ColumnMetadata(name=n, type="INTEGER", nullable=False) for n in column_names]
    tables = [TableMetadata(name=n, columns=columns, primary_key=["id"]) for n in table_names]
    return DatabaseMetadata(schemas=[SchemaMetadata(name="public", tables=tables, views=[])])


def test_hash_is_a_sha256_hex_digest():
    digest = compute_schema_hash(_metadata(["customers"], ["id", "email"]))
    assert len(digest) == 64
    assert all(c in "0123456789abcdef" for c in digest)


def test_identical_content_different_order_hashes_the_same():
    a = _metadata(["customers", "orders"], ["id", "email", "name"])
    b = _metadata(["orders", "customers"], ["name", "id", "email"])
    assert compute_schema_hash(a) == compute_schema_hash(b)


def test_different_table_name_changes_hash():
    a = _metadata(["customers"], ["id", "email"])
    b = _metadata(["clients"], ["id", "email"])
    assert compute_schema_hash(a) != compute_schema_hash(b)


def test_different_column_changes_hash():
    a = _metadata(["customers"], ["id", "email"])
    b = _metadata(["customers"], ["id", "email_address"])
    assert compute_schema_hash(a) != compute_schema_hash(b)


def test_column_type_change_changes_hash():
    a = DatabaseMetadata(
        schemas=[
            SchemaMetadata(
                name="public",
                tables=[
                    TableMetadata(
                        name="customers",
                        columns=[ColumnMetadata(name="id", type="INTEGER", nullable=False)],
                        primary_key=["id"],
                    )
                ],
            )
        ]
    )
    b = DatabaseMetadata(
        schemas=[
            SchemaMetadata(
                name="public",
                tables=[
                    TableMetadata(
                        name="customers",
                        columns=[ColumnMetadata(name="id", type="BIGINT", nullable=False)],
                        primary_key=["id"],
                    )
                ],
            )
        ]
    )
    assert compute_schema_hash(a) != compute_schema_hash(b)


def test_foreign_key_order_does_not_affect_hash():
    fk1 = ForeignKeyMetadata(constrained_columns=["customer_id"], referred_table="customers", referred_columns=["id"])
    fk2 = ForeignKeyMetadata(constrained_columns=["product_id"], referred_table="products", referred_columns=["id"])

    table_a = TableMetadata(name="orders", columns=[], primary_key=["id"], foreign_keys=[fk1, fk2])
    table_b = TableMetadata(name="orders", columns=[], primary_key=["id"], foreign_keys=[fk2, fk1])

    a = DatabaseMetadata(schemas=[SchemaMetadata(name="public", tables=[table_a])])
    b = DatabaseMetadata(schemas=[SchemaMetadata(name="public", tables=[table_b])])

    assert compute_schema_hash(a) == compute_schema_hash(b)


def test_index_change_affects_hash():
    idx = IndexMetadata(columns=["email"], unique=True, name="ix_email")
    table_a = TableMetadata(name="customers", columns=[], primary_key=["id"], indexes=[idx])
    table_b = TableMetadata(name="customers", columns=[], primary_key=["id"], indexes=[])

    a = DatabaseMetadata(schemas=[SchemaMetadata(name="public", tables=[table_a])])
    b = DatabaseMetadata(schemas=[SchemaMetadata(name="public", tables=[table_b])])

    assert compute_schema_hash(a) != compute_schema_hash(b)


def test_view_addition_affects_hash():
    a = DatabaseMetadata(schemas=[SchemaMetadata(name="public", tables=[], views=["active_users"])])
    b = DatabaseMetadata(schemas=[SchemaMetadata(name="public", tables=[], views=[])])

    assert compute_schema_hash(a) != compute_schema_hash(b)
