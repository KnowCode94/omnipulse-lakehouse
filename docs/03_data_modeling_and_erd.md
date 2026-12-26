# 03. Data Modeling & Kimball Star Schema ERD

```mermaid
erDiagram
    dim_customer ||--o{ fact_orders : "customer_sk (point-in-time SCD2)"
    dim_product ||--o{ fact_orders : "product_id"
    dim_date ||--o{ fact_orders : "date_key"
    dim_channel ||--o{ fact_orders : "channel"
    fact_orders }o--|| fact_payments : "order_id"
    dim_customer ||--o{ fact_clickstream_sessions : "customer_id (nullable)"

    dim_customer {
        string customer_sk PK "Deterministic SCD2 Surrogate Key"
        string customer_id "Natural Business Key"
        string email_hash "Salted SHA-256"
        string email_masked "Display-Safe Masked"
        string country
        string segment "Consumer | SMB | Enterprise"
        string loyalty_tier "Bronze | Silver | Gold | Platinum"
        timestamp valid_from
        timestamp valid_to
        int is_current
        int record_version
    }

    dim_product {
        string product_id PK
        string product_name
        string category
        string subcategory
        string brand
        float list_price_usd
        float unit_cost_usd
        float unit_margin_usd
        int is_active
    }

    dim_date {
        int date_key PK "YYYYMMDD"
        date date_str
        int year
        string quarter
        int month
        string year_month
        int is_weekend
    }

    dim_channel {
        string channel PK
        string channel_group "Organic | Owned CRM | Paid Media"
        int is_paid
    }

    fact_orders {
        string order_item_id PK "Grain: 1 row per order line-item"
        string order_id
        int date_key FK
        string customer_sk FK
        string product_id FK
        string channel FK
        int quantity
        float gross_amount_usd
        float discount_usd
        float net_revenue_usd
        float cogs_usd
        float gross_margin_usd
        int is_late_arrival
    }

    fact_payments {
        string payment_id PK "Grain: 1 row per payment event"
        string order_id
        int date_key FK
        string payment_type "charge | refund | chargeback"
        float amount_usd
        float processing_fee_usd
        float signed_amount_usd
    }

    fact_clickstream_sessions {
        string session_id PK "Grain: 1 row per user session"
        string customer_id
        string channel
        string device_type
        int reached_page_view
        int reached_product_view
        int reached_add_to_cart
        int reached_checkout
        int reached_purchase
        int session_duration_sec
    }
```

## Grain Declarations (Always Answer This First in Interviews!)
| Table | Declared Grain | Primary Key | Partition Strategy |
| :--- | :--- | :--- | :--- |
| `dim_customer` | One row per customer version (SCD2) | `customer_sk` | Unpartitioned (small dim) |
| `dim_product` | One row per SKU (SCD1 current) | `product_id` | Unpartitioned |
| `dim_date` | One row per calendar day | `date_key` | Unpartitioned |
| `fact_orders` | **One row per order line-item** | `order_item_id` | `order_date` (`dt=YYYY-MM-DD`) |
| `fact_payments` | **One row per charge/refund/chargeback event** | `payment_id` | `payment_date` (`dt=YYYY-MM-DD`) |
| `fact_clickstream_sessions` | **One row per browsing session** | `session_id` | `session_date` (`dt=YYYY-MM-DD`) |
| `mart_daily_executive_kpi` | One row per calendar day | `metric_date` | Unpartitioned (<1k rows/yr) |
| `mart_customer_360` | One row per active customer | `customer_id` | Unpartitioned |
| `mart_product_performance` | One row per SKU | `product_id` | Unpartitioned |
| `mart_cohort_retention` | One row per `(cohort_month, cohort_index)` | composite | Unpartitioned |
| `mart_funnel_conversion` | One row per `(channel, device_type)` | composite | Unpartitioned |
