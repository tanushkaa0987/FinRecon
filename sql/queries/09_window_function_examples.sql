-- ROW_NUMBER: largest individual transactions within each customer.
WITH customer_transactions AS (
    SELECT
        customer_id,
        transaction_id,
        transaction_timestamp,
        amount_inr,
        ROW_NUMBER() OVER (
            PARTITION BY customer_id
            ORDER BY amount_inr DESC, transaction_timestamp, transaction_id
        ) AS amount_position
    FROM transactions
)
SELECT customer_id, transaction_id, transaction_timestamp, amount_inr, amount_position
FROM customer_transactions
WHERE amount_position <= 3
ORDER BY customer_id, amount_position;

-- RANK and DENSE_RANK: tied customer totals share a rank. RANK leaves gaps;
-- DENSE_RANK does not. The totals come from actual transaction rows.
WITH customer_totals AS (
    SELECT customer_id, SUM(amount_inr) AS total_volume_inr
    FROM transactions
    GROUP BY customer_id
)
SELECT
    customer_id,
    total_volume_inr,
    RANK() OVER (ORDER BY total_volume_inr DESC) AS volume_rank,
    DENSE_RANK() OVER (ORDER BY total_volume_inr DESC) AS dense_volume_rank
FROM customer_totals
ORDER BY volume_rank, customer_id
LIMIT 50;
