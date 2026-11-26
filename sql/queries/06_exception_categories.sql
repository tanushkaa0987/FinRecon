-- Q8: most common exception reasons in the most recent reconciliation run.
-- Categories overlap: one result may produce amount, date, and duplicate
-- exception rows. Counts here are exception records, not distinct transactions.
WITH latest_run AS (
    SELECT run_id
    FROM reconciliation_runs
    ORDER BY executed_at DESC, run_id DESC
    LIMIT 1
)
SELECT
    e.exception_type,
    COUNT(*) AS exception_record_count,
    COUNT(DISTINCT rr.transaction_id) AS affected_ledger_transactions,
    SUM(CASE WHEN e.exception_status = 'OPEN' THEN 1 ELSE 0 END)
        AS currently_open_records
FROM reconciliation_exceptions AS e
JOIN reconciliation_results AS rr ON rr.result_id = e.result_id
JOIN latest_run AS lr ON lr.run_id = rr.run_id
GROUP BY e.exception_type
ORDER BY exception_record_count DESC, e.exception_type;
