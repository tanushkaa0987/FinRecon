-- EXPLAIN plan comparison for a status + timestamp filter.
-- The first statement suppresses the composite index to show the optimizer's
-- plan without it; the second lets MySQL choose among available indexes.
-- Actual plan and timing depend on the server, statistics, and data volume.
EXPLAIN ANALYZE
SELECT transaction_id, transaction_timestamp, amount_inr
FROM transactions IGNORE INDEX (idx_transactions_status_time)
WHERE transaction_status = 'FAILED'
  AND transaction_timestamp >= '2025-06-01'
  AND transaction_timestamp < '2025-07-01';

EXPLAIN ANALYZE
SELECT transaction_id, transaction_timestamp, amount_inr
FROM transactions
WHERE transaction_status = 'FAILED'
  AND transaction_timestamp >= '2025-06-01'
  AND transaction_timestamp < '2025-07-01';
