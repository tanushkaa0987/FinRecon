-- MySQL client script. DELIMITER is a client command, not sent to the server.
USE finrecon;
DROP PROCEDURE IF EXISTS sp_monthly_transaction_summary;
DELIMITER $$
CREATE PROCEDURE sp_monthly_transaction_summary(
    IN p_start_date DATE,
    IN p_end_date DATE
)
READS SQL DATA
BEGIN
    IF p_start_date IS NULL OR p_end_date IS NULL OR p_end_date < p_start_date THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Provide an inclusive date range with end on or after start';
    END IF;

    SELECT
        DATE_FORMAT(transaction_timestamp, '%Y-%m') AS transaction_month,
        COUNT(*) AS transaction_count,
        SUM(amount_inr) AS transaction_volume_inr,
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
    WHERE transaction_timestamp >= p_start_date
      AND transaction_timestamp < DATE_ADD(p_end_date, INTERVAL 1 DAY)
    GROUP BY DATE_FORMAT(transaction_timestamp, '%Y-%m')
    ORDER BY transaction_month;
END$$
DELIMITER ;
