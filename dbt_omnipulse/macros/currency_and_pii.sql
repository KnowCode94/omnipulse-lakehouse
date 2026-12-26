{% macro mask_email(col) %}
    CONCAT(SUBSTR({{ col }}, 1, 2), '***@', SPLIT_PART({{ col }}, '@', 2))
{% endmacro %}

{% macro to_usd(amount_col, fx_rate_col) %}
    ROUND({{ amount_col }} * COALESCE({{ fx_rate_col }}, 1.0), 2)
{% endmacro %}
