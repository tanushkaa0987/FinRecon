-- Q4 and Q5: unmatched successful ledger transactions and financial exposure.
-- A result row is one ledger record, or one bank-only record. Duplicate bank
-- rows excluded by the Python engine are not added to the exposure sum again.
WITH latest_run AS (
    SELECT run_id
    FROM reconciliation_runs
    ORDER BY executed_at DESC, run_id DESC
    LIMIT 1
), latest_results AS (
    SELECT rr.*
    FROM reconciliation_results AS rr
    JOIN latest_run AS lr ON lr.run_id = rr.run_id
), measures AS (
    SELECT
        SUM(CASE
                WHEN transaction_id IS NOT NULL
                 AND transaction_status = 'SUCCESS'
                 AND reconciliation_status <> 'matched'
                THEN 1 ELSE 0
            END) AS unmatched_successful_transactions,
        SUM(CASE
                WHEN transaction_id IS NOT NULL
                 AND reconciliation_status <> 'matched'
                THEN transaction_amount_inr
                WHEN transaction_id IS NULL
                 AND reconciliation_status = 'bank_only'
                THEN bank_amount_inr
                ELSE 0
            END) AS amount_involved_in_exceptions_inr,
        SUM(CASE
                WHEN discrepancy_reasons LIKE '%amount_mismatch%'
                THEN ABS(amount_difference_inr)
                ELSE 0
            END) AS absolute_amount_variance_inr
    FROM latest_results
)
SELECT
    COALESCE(unmatched_successful_transactions, 0)
        AS unmatched_successful_transactions,
    COALESCE(amount_involved_in_exceptions_inr, 0.00)
        AS amount_involved_in_exceptions_inr,
    COALESCE(absolute_amount_variance_inr, 0.00)
        AS absolute_amount_variance_inr
FROM measures;
