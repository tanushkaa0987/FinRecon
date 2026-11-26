-- Q1 and Q2: transaction count/value and success rate by month.
-- The denominator includes all ledger transactions in that month.
SELECT
    DATE_FORMAT(transaction_timestamp, '%Y-%m') AS transaction_month,
    COUNT(*) AS transaction_count,
    SUM(amount_inr) AS total_transaction_volume_inr,
    SUM(CASE WHEN transaction_status = 'SUCCESS' THEN 1 ELSE 0 END)
        AS successful_transactions,
    SUM(CASE WHEN transaction_status = 'FAILED' THEN 1 ELSE 0 END)
        AS failed_transactions,
    ROUND(
        100.0 * SUM(CASE WHEN transaction_status = 'SUCCESS' THEN 1 ELSE 0 END)
        / NULLIF(COUNT(*), 0),
        2
    ) AS success_rate_pct
FROM transactions
WHERE transaction_timestamp >= '2025-01-01'
  AND transaction_timestamp < '2026-01-01'
GROUP BY DATE_FORMAT(transaction_timestamp, '%Y-%m')
HAVING COUNT(*) > 0
ORDER BY transaction_month;
