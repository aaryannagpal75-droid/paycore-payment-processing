from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.infrastructure.models import LedgerAccountRecord


DEFAULT_LEDGER_ACCOUNTS = (
    ("processor_clearing", "Processor clearing", "asset"),
    ("merchant_payable", "Merchant payable", "liability"),
)


async def seed_ledger_accounts(sessions: async_sessionmaker) -> None:
    """Create the small demo chart of accounts when a schema is auto-created."""
    async with sessions() as session:
        async with session.begin():
            for code, name, account_type in DEFAULT_LEDGER_ACCOUNTS:
                existing = await session.scalar(
                    select(LedgerAccountRecord).where(
                        LedgerAccountRecord.account_code == code
                    )
                )
                if existing is None:
                    session.add(
                        LedgerAccountRecord(
                            account_code=code,
                            account_name=name,
                            account_type=account_type,
                        )
                    )
