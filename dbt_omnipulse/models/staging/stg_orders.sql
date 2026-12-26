WITH deduped AS (
    SELECT
        *,
        ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY updated_at DESC) AS _rn
    FROM {{ source('bronze', 'orders') }}
    WHERE customer_id IS NOT NULL
      AND status IN ('completed', 'cancelled', 'returned', 'pending')
      AND discount_pct BETWEEN 0 AND 60
)
SELECT
    order_id,
    customer_id,
    CAST(order_timestamp AS TIMESTAMP) AS order_timestamp,
    CAST(order_timestamp AS DATE) AS order_date,
    CAST(updated_at AS TIMESTAMP) AS updated_at,
    status,
    channel,
    currency,
    shipping_country,
    device_type,
    promo_code,
    discount_pct,
    CASE WHEN DATEDIFF('day', CAST(order_timestamp AS DATE), CAST(updated_at AS DATE)) > 2 THEN 1 ELSE 0 END AS is_late_arrival
FROM deduped
WHERE _rn = 1
