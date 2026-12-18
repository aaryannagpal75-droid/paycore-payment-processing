from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import case, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import selectinload

from app.domain.ledger import LedgerPosting, LedgerTransaction
from app.domain.payments import (
    IdempotencyConflict,
    InvalidPaymentTransition,
    Payment,
    PaymentStatus,
)
from app.infrastructure.models import (
    LedgerAccountRecord,
    LedgerPostingRecord,
    LedgerTransactionRecord,
    PaymentEventRecord,
    PaymentRecord,
)


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _to_domain(record: PaymentRecord) -> Payment:
    return Payment(
        id=record.id,
        merchant_id=record.merchant_id,
        amount_minor=record.amount_minor,
        currency=record.currency,
        payment_method=record.payment_method,
        idempotency_key=record.idempotency_key,
        status=PaymentStatus(record.status),
        provider_name=record.provider_name,
        provider_reference=record.provider_reference,
        capture_reference=record.capture_reference,
        captured_amount_minor=record.captured_amount_minor,
        created_at=_aware(record.created_at),
        captured_at=_aware(record.captured_at),
    )


def _to_ledger_domain(record: LedgerTransactionRecord) -> LedgerTransaction:
    postings = tuple(
        LedgerPosting(
            id=posting.id,
            account_code=posting.account.account_code,
            account_name=posting.account.account_name,
            account_type=posting.account.account_type,
            direction=posting.direction,
            amount_minor=posting.amount_minor,
        )
        for posting in record.postings
    )
    return LedgerTransaction(
        id=record.id,
        reference_type=record.reference_type,
        reference_id=record.reference_id,
        currency=record.currency,
        description=record.description,
        debit_total_minor=record.debit_total_minor,
        credit_total_minor=record.credit_total_minor,
        created_at=_aware(record.created_at),
        postings=postings,
    )


class SqlPaymentRepository:
    """Async SQLAlchemy adapter; database constraints arbitrate concurrent requests."""

    def __init__(self, sessions: async_sessionmaker) -> None:
        self._sessions = sessions

    async def create_or_get(
        self, payment: Payment, request_fingerprint: str
    ) -> tuple[Payment, bool]:
        record = PaymentRecord(
            id=payment.id,
            merchant_id=payment.merchant_id,
            amount_minor=payment.amount_minor,
            currency=payment.currency,
            payment_method=payment.payment_method,
            idempotency_key=payment.idempotency_key,
            request_fingerprint=request_fingerprint,
            status=payment.status.value,
            provider_name=payment.provider_name,
            provider_reference=payment.provider_reference,
            capture_reference=None,
            captured_amount_minor=None,
            created_at=payment.created_at,
            updated_at=payment.created_at,
        )
        try:
            async with self._sessions() as session:
                session.add(record)
                session.add(
                    PaymentEventRecord(
                        payment_id=payment.id,
                        event_type="payment.created",
                        event_data={"status": payment.status.value},
                    )
                )
                await session.commit()
            return payment, True
        except IntegrityError:
            # The unique merchant/key constraint resolves concurrent create races.
            async with self._sessions() as session:
                existing = await session.scalar(
                    select(PaymentRecord).where(
                        PaymentRecord.merchant_id == payment.merchant_id,
                        PaymentRecord.idempotency_key == payment.idempotency_key,
                    )
                )
                if existing is None:
                    raise
                if existing.request_fingerprint != request_fingerprint:
                    raise IdempotencyConflict(
                        "Idempotency key was already used with different input"
                    )
                return _to_domain(existing), False

    async def get(self, payment_id: UUID, *, merchant_id: str) -> Payment | None:
        async with self._sessions() as session:
            record = await session.scalar(
                select(PaymentRecord).where(
                    PaymentRecord.id == payment_id,
                    PaymentRecord.merchant_id == merchant_id,
                )
            )
            return _to_domain(record) if record else None

    async def get_ledger_transaction(
        self, payment_id: UUID, *, merchant_id: str
    ) -> LedgerTransaction | None:
        async with self._sessions() as session:
            record = await session.scalar(
                select(LedgerTransactionRecord)
                .join(
                    PaymentRecord,
                    PaymentRecord.id == LedgerTransactionRecord.reference_id,
                )
                .where(
                    LedgerTransactionRecord.reference_type == "payment_capture",
                    LedgerTransactionRecord.reference_id == payment_id,
                    PaymentRecord.merchant_id == merchant_id,
                )
                .options(
                    selectinload(LedgerTransactionRecord.postings).selectinload(
                        LedgerPostingRecord.account
                    )
                )
            )
            return _to_ledger_domain(record) if record else None

    async def list_payments(
        self, *, merchant_id: str, limit: int = 50, offset: int = 0
    ) -> tuple[list[Payment], int]:
        async with self._sessions() as session:
            scope = PaymentRecord.merchant_id == merchant_id
            total = await session.scalar(
                select(func.count()).select_from(PaymentRecord).where(scope)
            )
            records = (
                await session.scalars(
                    select(PaymentRecord)
                    .where(scope)
                    .order_by(PaymentRecord.created_at.desc())
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
            return [_to_domain(record) for record in records], int(total or 0)

    async def list_payment_events(
        self, *, merchant_id: str, limit: int = 100, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]:
        async with self._sessions() as session:
            total = await session.scalar(
                select(func.count())
                .select_from(PaymentEventRecord)
                .join(PaymentRecord, PaymentRecord.id == PaymentEventRecord.payment_id)
                .where(PaymentRecord.merchant_id == merchant_id)
            )
            records = (
                await session.scalars(
                    select(PaymentEventRecord)
                    .join(PaymentRecord, PaymentRecord.id == PaymentEventRecord.payment_id)
                    .where(PaymentRecord.merchant_id == merchant_id)
                    .order_by(PaymentEventRecord.created_at.desc())
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
            items = [
                {
                    "event_id": record.id,
                    "payment_id": record.payment_id,
                    "event_type": record.event_type,
                    "event_data": record.event_data,
                    "created_at": _aware(record.created_at),
                }
                for record in records
            ]
            return items, int(total or 0)

    async def list_ledger_transactions(
        self, *, merchant_id: str, limit: int = 100, offset: int = 0
    ) -> tuple[list[LedgerTransaction], int]:
        async with self._sessions() as session:
            total = await session.scalar(
                select(func.count())
                .select_from(LedgerTransactionRecord)
                .join(
                    PaymentRecord,
                    PaymentRecord.id == LedgerTransactionRecord.reference_id,
                )
                .where(
                    LedgerTransactionRecord.reference_type == "payment_capture",
                    PaymentRecord.merchant_id == merchant_id,
                )
            )
            records = (
                await session.scalars(
                    select(LedgerTransactionRecord)
                    .join(
                        PaymentRecord,
                        PaymentRecord.id == LedgerTransactionRecord.reference_id,
                    )
                    .where(
                        LedgerTransactionRecord.reference_type == "payment_capture",
                        PaymentRecord.merchant_id == merchant_id,
                    )
                    .options(
                        selectinload(LedgerTransactionRecord.postings).selectinload(
                            LedgerPostingRecord.account
                        )
                    )
                    .order_by(LedgerTransactionRecord.created_at.desc())
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
            return [_to_ledger_domain(record) for record in records], int(total or 0)

    async def get_reconciliation_report(self, *, merchant_id: str) -> dict[str, Any]:
        """Compare captured payments with their merchant-scoped capture journals."""
        async with self._sessions() as session:
            payment_rows = (
                await session.execute(
                    select(
                        PaymentRecord.id,
                        PaymentRecord.status,
                        PaymentRecord.currency,
                        PaymentRecord.captured_amount_minor,
                    ).where(PaymentRecord.merchant_id == merchant_id)
                )
            ).all()

            debit_postings = func.coalesce(
                func.sum(
                    case(
                        (LedgerPostingRecord.direction == "debit", LedgerPostingRecord.amount_minor),
                        else_=0,
                    )
                ),
                0,
            ).label("posting_debit_total_minor")
            credit_postings = func.coalesce(
                func.sum(
                    case(
                        (LedgerPostingRecord.direction == "credit", LedgerPostingRecord.amount_minor),
                        else_=0,
                    )
                ),
                0,
            ).label("posting_credit_total_minor")

            ledger_rows = (
                await session.execute(
                    select(
                        LedgerTransactionRecord.reference_id,
                        LedgerTransactionRecord.currency,
                        LedgerTransactionRecord.debit_total_minor,
                        LedgerTransactionRecord.credit_total_minor,
                        debit_postings,
                        credit_postings,
                        func.count(LedgerPostingRecord.id).label("posting_count"),
                    )
                    .join(
                        PaymentRecord,
                        PaymentRecord.id == LedgerTransactionRecord.reference_id,
                    )
                    .outerjoin(
                        LedgerPostingRecord,
                        LedgerPostingRecord.transaction_id == LedgerTransactionRecord.id,
                    )
                    .where(
                        LedgerTransactionRecord.reference_type == "payment_capture",
                        PaymentRecord.merchant_id == merchant_id,
                    )
                    .group_by(
                        LedgerTransactionRecord.reference_id,
                        LedgerTransactionRecord.currency,
                        LedgerTransactionRecord.debit_total_minor,
                        LedgerTransactionRecord.credit_total_minor,
                    )
                )
            ).all()

        payments_by_id = {
            row.id: row for row in payment_rows
        }
        ledger_by_payment: dict[UUID, list[Any]] = {}
        currency_totals: dict[str, dict[str, int]] = {}

        def totals_for(currency: str) -> dict[str, int]:
            return currency_totals.setdefault(
                currency,
                {
                    "captured_payment_total_minor": 0,
                    "ledger_debit_total_minor": 0,
                    "ledger_credit_total_minor": 0,
                },
            )

        exceptions: list[dict[str, Any]] = []
        for row in ledger_rows:
            ledger_by_payment.setdefault(row.reference_id, []).append(row)
            totals = totals_for(row.currency)
            totals["ledger_debit_total_minor"] += int(row.posting_debit_total_minor or 0)
            totals["ledger_credit_total_minor"] += int(row.posting_credit_total_minor or 0)

        captured_payment_count = 0
        matched_payment_count = 0

        for payment in payment_rows:
            if payment.status != PaymentStatus.CAPTURED.value:
                continue

            captured_payment_count += 1
            expected_amount = payment.captured_amount_minor
            totals = totals_for(payment.currency)
            if expected_amount is not None:
                totals["captured_payment_total_minor"] += int(expected_amount)

            matching = ledger_by_payment.get(payment.id, [])
            if not matching:
                exceptions.append(
                    {
                        "exception_type": "missing_ledger_transaction",
                        "payment_id": str(payment.id),
                        "currency": payment.currency,
                        "expected_amount_minor": expected_amount,
                        "message": "Captured payment has no corresponding ledger transaction.",
                    }
                )
                continue

            if len(matching) != 1:
                exceptions.append(
                    {
                        "exception_type": "duplicate_ledger_transactions",
                        "payment_id": str(payment.id),
                        "currency": payment.currency,
                        "expected_amount_minor": expected_amount,
                        "message": "Captured payment has more than one capture ledger transaction.",
                    }
                )
                continue

            ledger = matching[0]
            problems: list[str] = []
            if expected_amount is None or expected_amount <= 0:
                problems.append("captured_amount_missing_or_invalid")
            if ledger.currency != payment.currency:
                problems.append("currency_mismatch")
            if expected_amount is not None and (
                ledger.debit_total_minor != expected_amount
                or ledger.credit_total_minor != expected_amount
            ):
                problems.append("journal_header_amount_mismatch")
            if expected_amount is not None and (
                ledger.posting_debit_total_minor != expected_amount
                or ledger.posting_credit_total_minor != expected_amount
            ):
                problems.append("journal_posting_amount_mismatch")
            if ledger.debit_total_minor != ledger.credit_total_minor:
                problems.append("journal_header_unbalanced")
            if ledger.posting_debit_total_minor != ledger.posting_credit_total_minor:
                problems.append("journal_postings_unbalanced")
            if ledger.posting_count != 2:
                problems.append("unexpected_posting_count")

            if problems:
                exceptions.append(
                    {
                        "exception_type": "ledger_mismatch",
                        "payment_id": str(payment.id),
                        "currency": payment.currency,
                        "expected_amount_minor": expected_amount,
                        "ledger_currency": ledger.currency,
                        "ledger_debit_total_minor": int(ledger.debit_total_minor),
                        "ledger_credit_total_minor": int(ledger.credit_total_minor),
                        "posting_debit_total_minor": int(ledger.posting_debit_total_minor or 0),
                        "posting_credit_total_minor": int(ledger.posting_credit_total_minor or 0),
                        "posting_count": int(ledger.posting_count),
                        "reasons": problems,
                        "message": "Captured payment and ledger journal do not agree.",
                    }
                )
            else:
                matched_payment_count += 1

        for payment_id, ledgers in ledger_by_payment.items():
            payment = payments_by_id.get(payment_id)
            if payment is not None and payment.status == PaymentStatus.CAPTURED.value:
                continue
            for ledger in ledgers:
                exceptions.append(
                    {
                        "exception_type": "unexpected_ledger_transaction",
                        "payment_id": str(payment_id),
                        "currency": ledger.currency,
                        "ledger_debit_total_minor": int(ledger.debit_total_minor),
                        "ledger_credit_total_minor": int(ledger.credit_total_minor),
                        "message": "A capture ledger transaction is linked to a payment that is not captured.",
                    }
                )

        currency_reports = []
        for currency, totals in sorted(currency_totals.items()):
            debit_variance = (
                totals["captured_payment_total_minor"]
                - totals["ledger_debit_total_minor"]
            )
            credit_variance = (
                totals["captured_payment_total_minor"]
                - totals["ledger_credit_total_minor"]
            )
            is_balanced = (
                totals["ledger_debit_total_minor"]
                == totals["ledger_credit_total_minor"]
            )
            currency_reports.append(
                {
                    "currency": currency,
                    **totals,
                    "debit_variance_minor": debit_variance,
                    "credit_variance_minor": credit_variance,
                    "is_balanced": is_balanced,
                    "is_reconciled": is_balanced and debit_variance == 0 and credit_variance == 0,
                }
            )

        is_reconciled = not exceptions and all(
            item["is_reconciled"] for item in currency_reports
        )
        return {
            "is_reconciled": is_reconciled,
            "captured_payment_count": captured_payment_count,
            "ledger_transaction_count": len(ledger_rows),
            "matched_payment_count": matched_payment_count,
            "exception_count": len(exceptions),
            "currency_totals": currency_reports,
            "exceptions": exceptions,
        }

    async def get_ledger_summary(self, *, merchant_id: str) -> list[dict[str, Any]]:
        async with self._sessions() as session:
            rows = (
                await session.execute(
                    select(
                        LedgerAccountRecord.account_code,
                        LedgerAccountRecord.account_name,
                        LedgerAccountRecord.account_type,
                        LedgerTransactionRecord.currency,
                        LedgerPostingRecord.direction,
                        func.sum(LedgerPostingRecord.amount_minor).label("amount_minor"),
                    )
                    .join(
                        LedgerPostingRecord,
                        LedgerPostingRecord.account_id == LedgerAccountRecord.id,
                    )
                    .join(
                        LedgerTransactionRecord,
                        LedgerTransactionRecord.id == LedgerPostingRecord.transaction_id,
                    )
                    .join(
                        PaymentRecord,
                        PaymentRecord.id == LedgerTransactionRecord.reference_id,
                    )
                    .where(
                        LedgerTransactionRecord.reference_type == "payment_capture",
                        PaymentRecord.merchant_id == merchant_id,
                    )
                    .group_by(
                        LedgerAccountRecord.account_code,
                        LedgerAccountRecord.account_name,
                        LedgerAccountRecord.account_type,
                        LedgerTransactionRecord.currency,
                        LedgerPostingRecord.direction,
                    )
                    .order_by(
                        LedgerTransactionRecord.currency,
                        LedgerAccountRecord.account_code,
                    )
                )
            ).all()

        grouped: dict[tuple[str, str, str, str], dict[str, int]] = {}
        for code, name, account_type, currency, direction, amount in rows:
            key = (code, name, account_type, currency)
            grouped.setdefault(key, {"debit_total_minor": 0, "credit_total_minor": 0})
            field = "debit_total_minor" if direction == "debit" else "credit_total_minor"
            grouped[key][field] += int(amount or 0)

        return [
            {
                "account_code": code,
                "account_name": name,
                "account_type": account_type,
                "currency": currency,
                **totals,
                "net_balance_minor": (
                    totals["debit_total_minor"] - totals["credit_total_minor"]
                    if account_type == "asset"
                    else totals["credit_total_minor"] - totals["debit_total_minor"]
                ),
            }
            for (code, name, account_type, currency), totals in grouped.items()
        ]

    async def check_database(self) -> bool:
        async with self._sessions() as session:
            await session.execute(select(1))
        return True

    async def save(self, payment: Payment) -> None:
        async with self._sessions() as session:
            async with session.begin():
                record = await session.scalar(
                    select(PaymentRecord)
                    .where(PaymentRecord.id == payment.id)
                    .with_for_update()
                )
                if record is None:
                    raise LookupError(f"Payment {payment.id} does not exist")

                old_status = record.status
                record.status = payment.status.value
                record.provider_name = payment.provider_name
                record.provider_reference = payment.provider_reference
                record.capture_reference = payment.capture_reference
                record.captured_amount_minor = payment.captured_amount_minor
                record.captured_at = payment.captured_at
                record.updated_at = datetime.now(timezone.utc)

                if old_status != payment.status.value:
                    session.add(
                        PaymentEventRecord(
                            payment_id=payment.id,
                            event_type=f"payment.{payment.status.value}",
                            event_data={
                                "from": old_status,
                                "to": payment.status.value,
                            },
                        )
                    )

    async def claim_capture(
        self, payment_id: UUID, *, merchant_id: str
    ) -> tuple[Payment | None, bool]:
        """Atomically claim a capture only for the authenticated merchant."""
        async with self._sessions() as session:
            async with session.begin():
                scope = (
                    PaymentRecord.id == payment_id,
                    PaymentRecord.merchant_id == merchant_id,
                )
                result = await session.execute(
                    update(PaymentRecord)
                    .where(
                        *scope,
                        PaymentRecord.status.in_(
                            [
                                PaymentStatus.AUTHORIZED.value,
                                PaymentStatus.CAPTURE_FAILED.value,
                            ]
                        ),
                    )
                    .values(
                        status=PaymentStatus.CAPTURING.value,
                        updated_at=datetime.now(timezone.utc),
                    )
                )
                record = await session.scalar(
                    select(PaymentRecord).where(*scope)
                )
                if record is None:
                    return None, False

                claimed = result.rowcount == 1
                if claimed:
                    session.add(
                        PaymentEventRecord(
                            payment_id=payment_id,
                            event_type="payment.capturing",
                            event_data={"status": PaymentStatus.CAPTURING.value},
                        )
                    )
                return _to_domain(record), claimed

    async def finish_capture(self, payment: Payment) -> Payment:
        if payment.status not in {
            PaymentStatus.CAPTURED,
            PaymentStatus.CAPTURE_FAILED,
        }:
            raise InvalidPaymentTransition(
                "Capture completion must be captured or capture_failed"
            )

        async with self._sessions() as session:
            async with session.begin():
                result = await session.execute(
                    update(PaymentRecord)
                    .where(
                        PaymentRecord.id == payment.id,
                        PaymentRecord.status == PaymentStatus.CAPTURING.value,
                    )
                    .values(
                        status=payment.status.value,
                        capture_reference=payment.capture_reference,
                        captured_amount_minor=payment.captured_amount_minor,
                        captured_at=payment.captured_at,
                        updated_at=datetime.now(timezone.utc),
                    )
                )
                if result.rowcount != 1:
                    raise InvalidPaymentTransition(
                        "Payment is no longer awaiting capture completion"
                    )
                session.add(
                    PaymentEventRecord(
                        payment_id=payment.id,
                        event_type=f"payment.{payment.status.value}",
                        event_data={"status": payment.status.value},
                    )
                )

                if payment.status is PaymentStatus.CAPTURED:
                    amount_minor = payment.captured_amount_minor
                    if amount_minor is None or amount_minor <= 0:
                        raise ValueError("A captured payment must have a positive amount")

                    processor_account = await session.scalar(
                        select(LedgerAccountRecord).where(
                            LedgerAccountRecord.account_code == "processor_clearing"
                        )
                    )
                    merchant_account = await session.scalar(
                        select(LedgerAccountRecord).where(
                            LedgerAccountRecord.account_code == "merchant_payable"
                        )
                    )
                    if processor_account is None or merchant_account is None:
                        raise RuntimeError(
                            "Default ledger accounts are missing; apply database migrations"
                        )

                    # The capture state and both journal lines commit or roll back together.
                    ledger_transaction = LedgerTransactionRecord(
                        reference_type="payment_capture",
                        reference_id=payment.id,
                        currency=payment.currency,
                        description=f"Captured payment {payment.id}",
                        debit_total_minor=amount_minor,
                        credit_total_minor=amount_minor,
                    )
                    session.add(ledger_transaction)
                    await session.flush()
                    session.add_all(
                        [
                            LedgerPostingRecord(
                                transaction_id=ledger_transaction.id,
                                account_id=processor_account.id,
                                direction="debit",
                                amount_minor=amount_minor,
                            ),
                            LedgerPostingRecord(
                                transaction_id=ledger_transaction.id,
                                account_id=merchant_account.id,
                                direction="credit",
                                amount_minor=amount_minor,
                            ),
                        ]
                    )

                record = await session.get(PaymentRecord, payment.id)
                if record is None:
                    raise LookupError(f"Payment {payment.id} does not exist")
                return _to_domain(record)
