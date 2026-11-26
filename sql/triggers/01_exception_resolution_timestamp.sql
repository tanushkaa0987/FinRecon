-- MySQL client script. The trigger records resolution time on status changes.
USE finrecon;
DROP TRIGGER IF EXISTS bu_reconciliation_exceptions_resolution_time;
DELIMITER $$
CREATE DEFINER = 'finrecon_user'@'localhost' TRIGGER bu_reconciliation_exceptions_resolution_time
BEFORE UPDATE ON reconciliation_exceptions
FOR EACH ROW
BEGIN
    IF OLD.exception_status <> 'RESOLVED'
       AND NEW.exception_status = 'RESOLVED' THEN
        SET NEW.resolved_at = CURRENT_TIMESTAMP;
    ELSEIF OLD.exception_status = 'RESOLVED'
       AND NEW.exception_status <> 'RESOLVED' THEN
        SET NEW.resolved_at = NULL;
    END IF;
END$$
DELIMITER ;
