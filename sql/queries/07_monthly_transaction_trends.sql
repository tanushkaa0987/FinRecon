-- Q9: monthly counts and value by payment method, with month-over-month change.
WITH monthly AS (
    SELECT
        payment_method,
        DATE_FORMAT(transaction_timestamp, '%Y-%m-01') AS month_start,
        COUNT(*) AS transaction_count,
        SUM(amount_inr) AS transaction_volume_inr
    FROM transactions
    GROUP BY payment_method, DATE_FORMAT(transaction_timestamp, '%Y-%m-01')
), with_prior_month AS (
    SELECT
        payment_method,
        month_start,
        transaction_count,
        transaction_volume_inr,
        LAG(transaction_count) OVER (
            PARTITION BY payment_method ORDER BY month_start
        ) AS prior_month_count,
        LEAD(transaction_count) OVER (
            PARTITION BY payment_method ORDER BY month_start
        ) AS next_month_count
    FROM monthly
)
SELECT
    payment_method,
    month_start,
    transaction_count,
    transaction_volume_inr,
    prior_month_count,
    next_month_count,
    transaction_count - prior_month_count AS change_from_prior_month
FROM with_prior_month
ORDER BY payment_method, month_start;
