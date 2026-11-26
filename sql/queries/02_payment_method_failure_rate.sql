-- Q3: payment methods ranked by failure rate.
-- COUNT(*) is the total attempts; failed rows are only the numerator.
WITH method_totals AS (
    SELECT
        payment_method,
        COUNT(*) AS payment_attempts,
        SUM(CASE WHEN transaction_status = 'FAILED' THEN 1 ELSE 0 END)
            AS failed_attempts
    FROM transactions
    GROUP BY payment_method
)
SELECT
    payment_method,
    payment_attempts,
    failed_attempts,
    ROUND(100.0 * failed_attempts / NULLIF(payment_attempts, 0), 2)
        AS failure_rate_pct
FROM method_totals
HAVING payment_attempts >= 20
ORDER BY failure_rate_pct DESC, payment_method;
