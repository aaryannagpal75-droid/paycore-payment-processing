# Payment-to-ledger reconciliation report

## Endpoint

~~~http
GET /reconciliation/report
Authorization: Bearer <merchant-api-key>
~~~

The endpoint requires a valid merchant API key. The merchant scope is derived from the authenticated key; callers cannot request another merchant's report by supplying a merchant ID.

## What it checks

The report compares the authenticated merchant's captured payments with their local payment_capture ledger transactions. It checks:

- Each captured payment has exactly one capture journal.
- The journal currency matches the payment currency.
- The journal header debit and credit totals equal the captured payment amount.
- Actual debit and credit posting totals equal the captured payment amount.
- The journal header and actual postings are balanced.
- A capture journal has the expected two posting lines.
- Capture journals are not attached to payments that are still in a non-captured state.

The report is an internal consistency check on PayCore's database. It is not an external processor statement reconciliation, settlement report or bank reconciliation.

## Response fields

- is_reconciled: true only when no exceptions exist and all currency totals are balanced with zero debit and credit variances.
- captured_payment_count: number of captured payments for the merchant.
- ledger_transaction_count: number of capture ledger transactions linked to the merchant's payment records.
- matched_payment_count: captured payments with exactly one matching journal and no detected mismatch.
- exception_count: number of reported exceptions.
- currency_totals: captured payment totals, actual ledger debit/credit posting totals, variances and balance flags, grouped by currency.
- exceptions: details for each missing, duplicate, mismatched or unexpected capture journal.

Amounts are integer minor units. For GBP, 10000 minor units represents £100.00. Different currencies are reported separately and are never added together.

## Illustrative successful response

The following example is fictional and uses two simulated GBP captures: £100.00 and £25.00.

~~~json
{
  "is_reconciled": true,
  "captured_payment_count": 2,
  "ledger_transaction_count": 2,
  "matched_payment_count": 2,
  "exception_count": 0,
  "currency_totals": [
    {
      "currency": "GBP",
      "captured_payment_total_minor": 12500,
      "ledger_debit_total_minor": 12500,
      "ledger_credit_total_minor": 12500,
      "debit_variance_minor": 0,
      "credit_variance_minor": 0,
      "is_balanced": true,
      "is_reconciled": true
    }
  ],
  "exceptions": []
}
~~~

## Exception types

| Exception type | Meaning |
|---|---|
| missing_ledger_transaction | A captured payment has no matching capture journal. |
| duplicate_ledger_transactions | More than one capture journal is linked to the same captured payment. |
| ledger_mismatch | Currency, header amount, posting amount, balance or posting-count checks fail. The response includes a reasons array. |
| unexpected_ledger_transaction | A capture journal is linked to a payment that is not currently captured. |

A non-zero variance or any exception makes the overall report unreconciled.

## Example request

Set a merchant API key in your terminal session (do not commit it or paste it into source code):

~~~bash
export PAYCORE_API_KEY='your-generated-plaintext-key'
curl https://paycore-api-production-48caf3a6.up.railway.app/reconciliation/report \
  -H "Authorization: Bearer $PAYCORE_API_KEY"
~~~

Use a key configured by the operator for the deployed environment. No shared demo credentials are published.

## Test coverage

The automated tests cover successful matching, exclusion of non-captured payments from captured totals, merchant isolation and reconciliation exceptions.
