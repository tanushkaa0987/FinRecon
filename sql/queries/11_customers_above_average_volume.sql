-- Explicit subquery example: customers whose total INR volume exceeds the
-- average customer total. The inner query first calculates each customer's sum.
SELECT
    c.customer_id,
    c.customer_name,
    SUM(t.amount_inr) AS customer_volume_inr
FROM customers AS c
INNER JOIN transactions AS t ON t.customer_id = c.customer_id
GROUP BY c.customer_id, c.customer_name
HAVING SUM(t.amount_inr) > (
    SELECT AVG(customer_volume_inr)
    FROM (
        SELECT SUM(amount_inr) AS customer_volume_inr
        FROM transactions
        GROUP BY customer_id
    ) AS customer_totals
)
ORDER BY customer_volume_inr DESC;
