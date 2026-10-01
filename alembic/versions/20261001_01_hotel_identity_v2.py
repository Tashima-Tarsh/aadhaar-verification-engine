"""Hotel identity verification V2 baseline and upgrade.

Revision ID: 20261001_01
Revises:
Create Date: 2026-10-01
"""
from alembic import op
import sqlalchemy as sa

from src.db.models import Base

revision = "20261001_01"
down_revision = None
branch_labels = None
depends_on = None


def _columns(inspector, table):
    return {c["name"] for c in inspector.get_columns(table)}


def _unique_names(inspector, table):
    return {c["name"] for c in inspector.get_unique_constraints(table) if c.get("name")}


def upgrade():
    bind = op.get_bind()

    # Fresh installations: create the complete V2 schema from metadata.
    Base.metadata.create_all(bind=bind)

    inspector = sa.inspect(bind)

    # Existing V1 installations: add the V2 hotel/verification evidence fields.
    vr_cols = _columns(inspector, "verification_requests")
    additions = [
        ("verification_outcome", sa.String(length=32), True),
        ("purpose", sa.String(length=64), False),
        ("consent_obtained", sa.Boolean(), False),
        ("consent_timestamp", sa.DateTime(), True),
        ("consent_version", sa.String(length=32), True),
        ("biometric_mode", sa.String(length=20), True),
        ("biometric_result", sa.String(length=24), True),
        ("biometric_transaction_ref", sa.String(length=128), True),
        ("document_storage_key", sa.String(length=500), True),
    ]
    for name, typ, nullable in additions:
        if name not in vr_cols:
            if name == "purpose":
                op.add_column(
                    "verification_requests",
                    sa.Column(name, typ, nullable=False, server_default="HOTEL_CHECKIN"),
                )
                op.alter_column("verification_requests", name, server_default=None)
            elif name == "consent_obtained":
                op.add_column(
                    "verification_requests",
                    sa.Column(name, typ, nullable=False, server_default=sa.false()),
                )
                op.alter_column("verification_requests", name, server_default=None)
            else:
                op.add_column("verification_requests", sa.Column(name, typ, nullable=nullable))

    result_cols = _columns(inspector, "verification_results")
    if "credential_signature_valid" not in result_cols:
        op.add_column(
            "verification_results",
            sa.Column("credential_signature_valid", sa.Boolean(), nullable=True),
        )
    if "qr_version" not in result_cols:
        op.add_column(
            "verification_results",
            sa.Column("qr_version", sa.String(length=32), nullable=True),
        )

    # These constraints are security/idempotency boundaries. If historical duplicates
    # exist, migration must fail so an operator can reconcile them without losing evidence.
    inspector = sa.inspect(bind)
    tenant_uniques = _unique_names(inspector, "tenants")
    if "uq_tenant_name" not in tenant_uniques:
        op.create_unique_constraint("uq_tenant_name", "tenants", ["name"])

    request_uniques = _unique_names(inspector, "verification_requests")
    if "uq_verification_tenant_reference" not in request_uniques:
        op.create_unique_constraint(
            "uq_verification_tenant_reference",
            "verification_requests",
            ["tenant_id", "reference_id"],
        )


def downgrade():
    # Destructive downgrade is intentionally not automated for identity/audit data.
    raise RuntimeError("V2 downgrade is disabled to protect identity verification audit evidence")
