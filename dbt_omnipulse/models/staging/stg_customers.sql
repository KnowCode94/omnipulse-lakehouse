WITH base AS (
    SELECT
        customer_id,
        {{ mask_email('email') }} AS email_masked,
        SHA256(CONCAT('{{ env_var("OMNIPULSE_PII_SALT", "dev-salt") }}:', LOWER(email))) AS email_hash,
        country,
        segment,
        loyalty_tier,
        acquisition_channel,
        CAST(signup_date AS DATE) AS signup_date,
        CAST(updated_at AS TIMESTAMP) AS updated_at
    FROM {{ source('bronze', 'customers') }}
    WHERE email LIKE '%@%.%'
      AND loyalty_tier IN ('Bronze', 'Silver', 'Gold', 'Platinum')
)
SELECT * FROM base
