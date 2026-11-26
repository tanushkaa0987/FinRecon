-- Q6: customers with the greatest transaction counts and INR volumes.
SELECT
    c.customer_id,
    c.customer_name,
    c.city,
    c.state,
    COUNT(t.transaction_id) AS transaction_count,
    SUM(t.amount_inr) AS total_transaction_volume_inr,
    SUM(CASE WHEN t.transaction_status = 'SUCCESS' THEN 1 ELSE 0 END)
        AS successful_transactions
FROM customers AS c
INNER JOIN transactions AS t ON t.customer_id = c.customer_id
GROUP BY c.customer_id, c.customer_name, c.city, c.state
HAVING COUNT(t.transaction_id) > 0
ORDER BY total_transaction_volume_inr DESC, transaction_count DESC
LIMIT 20;
