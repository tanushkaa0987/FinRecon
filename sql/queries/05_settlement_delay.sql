-- Q7: average settlement delay derived from the transaction and payout dates.
-- Delay is calculated here rather than trusting the imported delay_days field.
SELECT
    'ALL_SETTLEMENTS' AS settlement_group,
    COUNT(*) AS settlement_count,
    ROUND(AVG(DATEDIFF(s.settlement_date, DATE(t.transaction_timestamp))), 2)
        AS average_delay_days,
    MAX(DATEDIFF(s.settlement_date, DATE(t.transaction_timestamp)))
        AS maximum_delay_days,
    SUM(s.settlement_amount_inr) AS settlement_volume_inr
FROM settlements AS s
INNER JOIN transactions AS t ON t.transaction_id = s.transaction_id
UNION ALL
SELECT
    s.settlement_status AS settlement_group,
    COUNT(*) AS settlement_count,
    ROUND(AVG(DATEDIFF(s.settlement_date, DATE(t.transaction_timestamp))), 2)
        AS average_delay_days,
    MAX(DATEDIFF(s.settlement_date, DATE(t.transaction_timestamp)))
        AS maximum_delay_days,
    SUM(s.settlement_amount_inr) AS settlement_volume_inr
FROM settlements AS s
INNER JOIN transactions AS t ON t.transaction_id = s.transaction_id
GROUP BY s.settlement_status;
