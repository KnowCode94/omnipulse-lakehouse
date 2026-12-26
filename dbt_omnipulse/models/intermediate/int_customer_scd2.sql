WITH ordered AS (
    SELECT
        *,
        CONCAT(country, '|', segment, '|', loyalty_tier) AS _attr_sig,
        LAG(CONCAT(country, '|', segment, '|', loyalty_tier))
            OVER (PARTITION BY customer_id ORDER BY updated_at) AS _prev_sig
    FROM {{ ref('stg_customers') }}
),
changes_only AS (
    SELECT * FROM ordered WHERE _prev_sig IS NULL OR _attr_sig <> _prev_sig
),
versioned AS (
    SELECT
        *,
        updated_at AS valid_from,
        COALESCE(
            LEAD(updated_at) OVER (PARTITION BY customer_id ORDER BY updated_at) - INTERVAL 1 SECOND,
            TIMESTAMP '9999-12-31 23:59:59'
        ) AS valid_to,
        CASE WHEN LEAD(updated_at) OVER (PARTITION BY customer_id ORDER BY updated_at) IS NULL THEN 1 ELSE 0 END AS is_current,
        ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY updated_at) AS record_version
    FROM changes_only
)
SELECT
    CONCAT('CSK-', SUBSTR(MD5(CONCAT(customer_id, '_', CAST(record_version AS VARCHAR))), 1, 12)) AS customer_sk,
    customer_id,
    email_hash,
    email_masked,
    country,
    segment,
    loyalty_tier,
    acquisition_channel,
    signup_date,
    valid_from,
    valid_to,
    is_current,
    record_version
FROM versioned
