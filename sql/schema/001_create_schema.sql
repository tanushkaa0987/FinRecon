-- FinRecon normalized tables for MySQL 8.0.16+.
-- synthetic_scenario is retained only as source-data provenance. Reconciliation
-- statuses below come from the Python reconciliation engine.

CREATE TABLE IF NOT EXISTS customers (
    customer_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    customer_name VARCHAR(80) NOT NULL,
    customer_type VARCHAR(16) NOT NULL,
    city VARCHAR(50) NOT NULL,
    state VARCHAR(50) NOT NULL,
    customer_since DATETIME NOT NULL,
    risk_tier VARCHAR(12) NOT NULL,
    PRIMARY KEY (customer_id),
    CONSTRAINT chk_customers_type CHECK (customer_type IN ('INDIVIDUAL', 'BUSINESS')),
    CONSTRAINT chk_customers_risk CHECK (risk_tier IN ('LOW', 'MEDIUM', 'HIGH'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS transactions (
    transaction_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    transaction_reference VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    customer_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    transaction_timestamp DATETIME NOT NULL,
    amount_inr DECIMAL(15, 2) NOT NULL,
    currency CHAR(3) CHARACTER SET ascii NOT NULL DEFAULT 'INR',
    payment_method VARCHAR(16) NOT NULL,
    transaction_status VARCHAR(16) NOT NULL,
    channel VARCHAR(20) NOT NULL,
    merchant_category VARCHAR(24) NOT NULL,
    synthetic_scenario VARCHAR(32) NOT NULL COMMENT 'Source label only; never used as a reconciliation result',
    PRIMARY KEY (transaction_id),
    UNIQUE KEY uq_transactions_reference (transaction_reference),
    KEY idx_transactions_customer_time (customer_id, transaction_timestamp),
    KEY idx_transactions_status_time (transaction_status, transaction_timestamp),
    KEY idx_transactions_method_status (payment_method, transaction_status),
    CONSTRAINT fk_transactions_customer FOREIGN KEY (customer_id)
        REFERENCES customers (customer_id),
    CONSTRAINT chk_transactions_amount CHECK (amount_inr > 0),
    CONSTRAINT chk_transactions_currency CHECK (currency = 'INR'),
    CONSTRAINT chk_transactions_status CHECK (
        transaction_status IN ('SUCCESS', 'FAILED', 'PENDING')
    )
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bank_statements (
    bank_transaction_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    transaction_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NULL,
    transaction_reference VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    value_date DATETIME NOT NULL,
    amount_inr DECIMAL(15, 2) NOT NULL,
    currency CHAR(3) CHARACTER SET ascii NOT NULL DEFAULT 'INR',
    payment_method VARCHAR(16) NOT NULL,
    bank_status VARCHAR(16) NOT NULL,
    synthetic_scenario VARCHAR(32) NOT NULL COMMENT 'Source label only; never used as a reconciliation result',
    PRIMARY KEY (bank_transaction_id),
    KEY idx_bank_reference_date (transaction_reference, value_date),
    KEY idx_bank_transaction (transaction_id),
    CONSTRAINT fk_bank_transaction FOREIGN KEY (transaction_id)
        REFERENCES transactions (transaction_id),
    CONSTRAINT chk_bank_amount CHECK (amount_inr > 0),
    CONSTRAINT chk_bank_currency CHECK (currency = 'INR')
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS settlements (
    settlement_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    transaction_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    payout_reference VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    settlement_date DATETIME NOT NULL,
    settlement_amount_inr DECIMAL(15, 2) NOT NULL,
    currency CHAR(3) CHARACTER SET ascii NOT NULL DEFAULT 'INR',
    settlement_status VARCHAR(16) NOT NULL,
    delay_days SMALLINT UNSIGNED NOT NULL,
    PRIMARY KEY (settlement_id),
    UNIQUE KEY uq_settlements_payout_reference (payout_reference),
    KEY idx_settlements_transaction_date (transaction_id, settlement_date),
    CONSTRAINT fk_settlements_transaction FOREIGN KEY (transaction_id)
        REFERENCES transactions (transaction_id),
    CONSTRAINT chk_settlements_amount CHECK (settlement_amount_inr > 0),
    CONSTRAINT chk_settlements_currency CHECK (currency = 'INR'),
    CONSTRAINT chk_settlements_status CHECK (settlement_status IN ('SETTLED', 'DELAYED'))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS disputes (
    dispute_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    transaction_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    dispute_reason VARCHAR(40) NOT NULL,
    disputed_amount_inr DECIMAL(15, 2) NOT NULL,
    currency CHAR(3) CHARACTER SET ascii NOT NULL DEFAULT 'INR',
    opened_date DATE NOT NULL,
    dispute_status VARCHAR(16) NOT NULL,
    resolution_date DATE NULL,
    PRIMARY KEY (dispute_id),
    KEY idx_disputes_transaction (transaction_id),
    KEY idx_disputes_status_date (dispute_status, opened_date),
    CONSTRAINT fk_disputes_transaction FOREIGN KEY (transaction_id)
        REFERENCES transactions (transaction_id),
    CONSTRAINT chk_disputes_amount CHECK (disputed_amount_inr > 0),
    CONSTRAINT chk_disputes_currency CHECK (currency = 'INR'),
    CONSTRAINT chk_disputes_status CHECK (
        dispute_status IN ('OPEN', 'UNDER_REVIEW', 'WON', 'LOST', 'ACCEPTED')
    )
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS reconciliation_runs (
    run_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    executed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    amount_tolerance_inr DECIMAL(10, 2) NOT NULL,
    date_tolerance_days SMALLINT UNSIGNED NOT NULL,
    ledger_transaction_count INT UNSIGNED NOT NULL,
    bank_statement_row_count INT UNSIGNED NOT NULL,
    PRIMARY KEY (run_id),
    CONSTRAINT chk_run_amount_tolerance CHECK (amount_tolerance_inr >= 0)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS reconciliation_results (
    result_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    run_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    result_number INT UNSIGNED NOT NULL,
    transaction_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NULL,
    transaction_reference VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    transaction_status VARCHAR(16) NULL,
    transaction_amount_inr DECIMAL(15, 2) NULL,
    bank_transaction_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NULL,
    bank_reference VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    bank_amount_inr DECIMAL(15, 2) NULL,
    amount_difference_inr DECIMAL(15, 2) NULL,
    transaction_date DATETIME NULL,
    bank_value_date DATETIME NULL,
    date_difference_days INT NULL,
    duplicate_bank_transaction_ids TEXT NOT NULL,
    candidate_bank_count SMALLINT UNSIGNED NOT NULL,
    reconciliation_status VARCHAR(40) NOT NULL,
    discrepancy_reasons TEXT NOT NULL,
    PRIMARY KEY (result_id),
    UNIQUE KEY uq_results_run_number (run_id, result_number),
    UNIQUE KEY uq_results_run_transaction (run_id, transaction_id),
    UNIQUE KEY uq_results_run_bank_row (run_id, bank_transaction_id),
    KEY idx_results_status_date (reconciliation_status, transaction_date),
    KEY idx_results_transaction (transaction_id),
    KEY idx_results_bank_row (bank_transaction_id),
    CONSTRAINT fk_results_run FOREIGN KEY (run_id)
        REFERENCES reconciliation_runs (run_id),
    CONSTRAINT fk_results_transaction FOREIGN KEY (transaction_id)
        REFERENCES transactions (transaction_id),
    CONSTRAINT fk_results_bank_row FOREIGN KEY (bank_transaction_id)
        REFERENCES bank_statements (bank_transaction_id),
    CONSTRAINT chk_results_has_source CHECK (
        transaction_id IS NOT NULL OR bank_transaction_id IS NOT NULL
    )
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS reconciliation_exceptions (
    exception_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    exception_key VARCHAR(200) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    result_id BIGINT UNSIGNED NOT NULL,
    bank_transaction_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NULL,
    exception_type VARCHAR(50) NOT NULL,
    discrepancy_reason VARCHAR(255) NOT NULL,
    exception_status VARCHAR(16) NOT NULL DEFAULT 'OPEN',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    resolved_at DATETIME NULL,
    PRIMARY KEY (exception_id),
    UNIQUE KEY uq_exception_key (exception_key),
    KEY idx_exceptions_status_result (exception_status, result_id),
    KEY idx_exceptions_result (result_id),
    KEY idx_exceptions_bank_row (bank_transaction_id),
    CONSTRAINT fk_exceptions_result FOREIGN KEY (result_id)
        REFERENCES reconciliation_results (result_id),
    CONSTRAINT fk_exceptions_bank_row FOREIGN KEY (bank_transaction_id)
        REFERENCES bank_statements (bank_transaction_id),
    CONSTRAINT chk_exception_status CHECK (
        exception_status IN ('OPEN', 'RESOLVED', 'IGNORED')
    )
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS reconciliation_audit (
    audit_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    run_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    decision_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    transaction_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NULL,
    bank_transaction_id VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NULL,
    transaction_reference VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    action VARCHAR(50) NOT NULL,
    reconciliation_status VARCHAR(40) NOT NULL,
    amount_difference_inr DECIMAL(15, 2) NULL,
    date_difference_days INT NULL,
    reason TEXT NOT NULL,
    PRIMARY KEY (audit_id),
    UNIQUE KEY uq_audit_run_decision (run_id, decision_id),
    KEY idx_audit_run_action (run_id, action),
    KEY idx_audit_transaction (transaction_id),
    KEY idx_audit_bank_row (bank_transaction_id),
    CONSTRAINT fk_audit_run FOREIGN KEY (run_id)
        REFERENCES reconciliation_runs (run_id),
    CONSTRAINT fk_audit_transaction FOREIGN KEY (transaction_id)
        REFERENCES transactions (transaction_id),
    CONSTRAINT fk_audit_bank_row FOREIGN KEY (bank_transaction_id)
        REFERENCES bank_statements (bank_transaction_id)
) ENGINE=InnoDB;
