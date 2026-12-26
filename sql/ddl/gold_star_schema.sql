-- ============================================================================
-- OmniPulse Lakehouse — Gold Kimball Star Schema DDL Reference (DuckDB / ANSI)
-- ============================================================================

CREATE TABLE IF NOT EXISTS dim_customer (
    customer_sk         VARCHAR PRIMARY KEY,
    customer_id         VARCHAR NOT NULL,
    email_hash          VARCHAR NOT NULL,
    email_masked        VARCHAR NOT NULL,
    phone_hash          VARCHAR,
    name_masked         VARCHAR,
    country             VARCHAR NOT NULL,
    segment             VARCHAR NOT NULL,
    loyalty_tier        VARCHAR NOT NULL,
    acquisition_channel VARCHAR NOT NULL,
    signup_date         DATE NOT NULL,
    valid_from          TIMESTAMP NOT NULL,
    valid_to            TIMESTAMP NOT NULL,
    is_current          INTEGER NOT NULL,
    record_version      INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_product (
    product_id          VARCHAR PRIMARY KEY,
    product_name        VARCHAR NOT NULL,
    category            VARCHAR NOT NULL,
    subcategory         VARCHAR NOT NULL,
    brand               VARCHAR NOT NULL,
    list_price_usd      DECIMAL(12, 2) NOT NULL,
    unit_cost_usd       DECIMAL(12, 2) NOT NULL,
    unit_margin_usd     DECIMAL(12, 2) NOT NULL,
    is_active           INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_date (
    date_key            INTEGER PRIMARY KEY,
    date_str            DATE NOT NULL,
    year                INTEGER NOT NULL,
    quarter             VARCHAR NOT NULL,
    month               INTEGER NOT NULL,
    month_name          VARCHAR NOT NULL,
    year_month          VARCHAR NOT NULL,
    week_of_year        INTEGER NOT NULL,
    day_name            VARCHAR NOT NULL,
    is_weekend          INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_channel (
    channel             VARCHAR PRIMARY KEY,
    channel_group       VARCHAR NOT NULL,
    is_paid             INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_orders (
    order_item_id       VARCHAR PRIMARY KEY,
    order_id            VARCHAR NOT NULL,
    date_key            INTEGER NOT NULL REFERENCES dim_date(date_key),
    order_date          DATE NOT NULL,
    customer_sk         VARCHAR NOT NULL REFERENCES dim_customer(customer_sk),
    customer_id         VARCHAR NOT NULL,
    product_id          VARCHAR NOT NULL REFERENCES dim_product(product_id),
    category            VARCHAR NOT NULL,
    channel             VARCHAR NOT NULL REFERENCES dim_channel(channel),
    shipping_country    VARCHAR NOT NULL,
    device_type         VARCHAR NOT NULL,
    status              VARCHAR NOT NULL,
    quantity            INTEGER NOT NULL,
    currency            VARCHAR NOT NULL,
    gross_amount_usd    DECIMAL(12, 2) NOT NULL,
    discount_usd        DECIMAL(12, 2) NOT NULL,
    net_revenue_usd     DECIMAL(12, 2) NOT NULL,
    cogs_usd            DECIMAL(12, 2) NOT NULL,
    gross_margin_usd    DECIMAL(12, 2) NOT NULL,
    is_late_arrival     INTEGER NOT NULL
);
