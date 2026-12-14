"""Add double-entry ledger accounts, transactions and postings.

Revision ID: 0002_double_entry_ledger
Revises: 0001_initial_payments
Create Date: 2026-12-14
"""

from uuid import UUID

from alembic import op
import sqlalchemy as sa


revision = "0002_double_entry_ledger"
down_revision = "0001_initial_payments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ledger_accounts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("account_code", sa.String(length=80), nullable=False),
        sa.Column("account_name", sa.String(length=120), nullable=False),
        sa.Column("account_type", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("account_code", name="uq_ledger_accounts_code"),
    )

    op.create_table(
        "ledger_transactions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("reference_type", sa.String(length=50), nullable=False),
        sa.Column("reference_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("debit_total_minor", sa.BigInteger(), nullable=False),
        sa.Column("credit_total_minor", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "reference_type",
            "reference_id",
            name="uq_ledger_transactions_reference",
        ),
        sa.CheckConstraint(
            "debit_total_minor > 0",
            name="ck_ledger_transactions_debit_positive",
        ),
        sa.CheckConstraint(
            "debit_total_minor = credit_total_minor",
            name="ck_ledger_transactions_balanced_totals",
        ),
    )
    op.create_index(
        "ix_ledger_transactions_reference",
        "ledger_transactions",
        ["reference_type", "reference_id"],
    )

    op.create_table(
        "ledger_postings",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "transaction_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("ledger_transactions.id"),
            nullable=False,
        ),
        sa.Column(
            "account_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("ledger_accounts.id"),
            nullable=False,
        ),
        sa.Column("direction", sa.String(length=6), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "transaction_id",
            "account_id",
            "direction",
            name="uq_ledger_postings_transaction_account_direction",
        ),
        sa.CheckConstraint(
            "direction IN ('debit', 'credit')",
            name="ck_ledger_postings_direction",
        ),
        sa.CheckConstraint(
            "amount_minor > 0",
            name="ck_ledger_postings_amount_positive",
        ),
    )
    op.create_index(
        "ix_ledger_postings_transaction_id",
        "ledger_postings",
        ["transaction_id"],
    )

    account_table = sa.table(
        "ledger_accounts",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("account_code", sa.String(length=80)),
        sa.column("account_name", sa.String(length=120)),
        sa.column("account_type", sa.String(length=20)),
    )
    op.bulk_insert(
        account_table,
        [
            {
                "id": UUID("00000000-0000-4000-8000-000000000001"),
                "account_code": "processor_clearing",
                "account_name": "Processor clearing",
                "account_type": "asset",
            },
            {
                "id": UUID("00000000-0000-4000-8000-000000000002"),
                "account_code": "merchant_payable",
                "account_name": "Merchant payable",
                "account_type": "liability",
            },
        ],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_ledger_postings_transaction_id", table_name="ledger_postings"
    )
    op.drop_table("ledger_postings")
    op.drop_index(
        "ix_ledger_transactions_reference", table_name="ledger_transactions"
    )
    op.drop_table("ledger_transactions")
    op.drop_table("ledger_accounts")
