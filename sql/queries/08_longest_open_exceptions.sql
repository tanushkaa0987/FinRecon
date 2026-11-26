-- Q10: oldest unresolved transaction exceptions, using event date as an age proxy.
-- reference_date is the transaction date (or bank value date for bank-only rows),
-- not an asserted date when an analyst first noticed the exception.
WITH latest_run AS (
    SELECT run_id
    FROM reconciliation_runs
    ORDER BY executed_at DESC, run_id DESC
    LIMIT 1
)
SELECT
    e.exception_id,
    e.exception_type,
    e.discrepancy_reason,
    rr.transaction_id,
    t.transaction_reference,
    t.amount_inr,
    COALESCE(t.transaction_timestamp, b.value_date) AS reference_event_date,
    DATEDIFF(
        CURRENT_DATE,
        DATE(COALESCE(t.transaction_timestamp, b.value_date))
    ) AS age_from_event_days,
    e.exception_status
FROM reconciliation_exceptions AS e
JOIN reconciliation_results AS rr ON rr.result_id = e.result_id
JOIN latest_run AS lr ON lr.run_id = rr.run_id
LEFT JOIN transactions AS t ON t.transaction_id = rr.transaction_id
LEFT JOIN bank_statements AS b ON b.bank_transaction_id = e.bank_transaction_id
WHERE e.exception_status = 'OPEN'
  AND rr.transaction_id IS NOT NULL
ORDER BY age_from_event_days DESC, e.exception_id
LIMIT 100;
