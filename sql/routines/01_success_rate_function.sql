-- MySQL client script. DELIMITER is a client command, not sent to the server.
USE finrecon;
DROP FUNCTION IF EXISTS fn_success_rate_pct;
DELIMITER $$
CREATE DEFINER = 'finrecon_user'@'localhost' FUNCTION fn_success_rate_pct(
    p_start_date DATE,
    p_end_date DATE
)
RETURNS DECIMAL(5, 2)
READS SQL DATA
BEGIN
    DECLARE total_count BIGINT DEFAULT 0;
    DECLARE successful_count BIGINT DEFAULT 0;

    IF p_start_date IS NULL OR p_end_date IS NULL OR p_end_date < p_start_date THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Provide an inclusive date range with end on or after start';
    END IF;

    SELECT
        COUNT(*),
        COALESCE(SUM(transaction_status = 'SUCCESS'), 0)
    INTO total_count, successful_count
    FROM transactions
    WHERE transaction_timestamp >= p_start_date
      AND transaction_timestamp < DATE_ADD(p_end_date, INTERVAL 1 DAY);

    IF total_count = 0 THEN
        RETURN 0.00;
    END IF;
    RETURN ROUND(100.0 * successful_count / total_count, 2);
END$$
DELIMITER ;
