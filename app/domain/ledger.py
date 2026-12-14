from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class LedgerPosting:
    id: UUID
    account_code: str
    account_name: str
    account_type: str
    direction: str
    amount_minor: int


@dataclass(frozen=True)
class LedgerTransaction:
    id: UUID
    reference_type: str
    reference_id: UUID
    currency: str
    description: str
    debit_total_minor: int
    credit_total_minor: int
    created_at: datetime
    postings: tuple[LedgerPosting, ...]

    @property
    def is_balanced(self) -> bool:
        debit_sum = sum(
            posting.amount_minor
            for posting in self.postings
            if posting.direction == "debit"
        )
        credit_sum = sum(
            posting.amount_minor
            for posting in self.postings
            if posting.direction == "credit"
        )
        return (
            self.debit_total_minor == self.credit_total_minor
            and debit_sum == credit_sum
            and debit_sum == self.debit_total_minor
            and all(posting.amount_minor > 0 for posting in self.postings)
        )
