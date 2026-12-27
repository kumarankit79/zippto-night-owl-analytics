-- Zippto Night Owl Analytics: All 12 Business Questions (DuckDB SQL)
-- Definitions: Night = 00:00-04:00 IST | Since launch = >= 2026-09-28 00:00 IST

-- Q01: How many delivered orders are there after cleaning (all 16 weeks)?
SELECT COUNT(*) AS delivered_orders_all_16_weeks
FROM orders_delivered;

-- Q02: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
SELECT
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank,
    city,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv_inr,
    ROUND(SUM(refund_gmv_abs), 2) AS refunded_gmv_inr,
    ROUND(SUM(net_gmv), 2) AS net_gmv_inr
FROM orders_delivered
WHERE since_launch = TRUE
GROUP BY city
ORDER BY net_gmv_inr DESC;

-- Q03: What share of orders since launch are night orders (%)?
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_orders_since_launch,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_order_share_pct
FROM orders_delivered
WHERE since_launch = TRUE;

-- Q04: What is the average order value (GMV) of night orders and of day orders since launch?
SELECT
    day_part,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS avg_order_value_gmv_inr,
    ROUND(MEDIAN(gmv), 2) AS median_order_value_gmv_inr,
    ROUND(AVG(net_gmv), 2) AS avg_net_gmv_inr
FROM orders_delivered
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;

-- Q05: What is the on-time % (delivered within promised minutes) for night and day orders since launch?
SELECT
    day_part,
    COUNT(*) AS orders,
    SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min,
    ROUND(AVG(promised_minutes), 2) AS avg_promised_min
FROM orders_delivered
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;

-- Q06: What is the contribution margin per order for night and day orders since launch (incl. all night store-nights)?
WITH order_econ AS (
    SELECT
        day_part,
        COUNT(*) AS orders,
        SUM(net_revenue) AS total_net_revenue,
        SUM(rider_cost) AS total_rider_cost,
        SUM(packaging_cost) AS total_packaging_cost,
        SUM(allocated_night_store_cost) AS allocated_store_cost
    FROM orders_delivered
    WHERE since_launch = TRUE
    GROUP BY day_part
),
store_fixed AS (
    SELECT SUM(store_night_cost) AS total_store_night_cost
    FROM store_nights
)
SELECT
    o.day_part,
    o.orders,
    ROUND(o.total_net_revenue / o.orders, 2) AS net_revenue_per_order,
    ROUND(o.total_rider_cost / o.orders, 2) AS rider_cost_per_order,
    ROUND(o.total_packaging_cost / o.orders, 2) AS packaging_cost_per_order,
    ROUND(CASE WHEN o.day_part = 'Night' THEN s.total_store_night_cost / o.orders ELSE 0.0 END, 2) AS store_cost_per_order,
    ROUND((o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost
        - CASE WHEN o.day_part = 'Night' THEN s.total_store_night_cost ELSE 0.0 END), 2) AS total_contribution_inr,
    ROUND((o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost
        - CASE WHEN o.day_part = 'Night' THEN s.total_store_night_cost ELSE 0.0 END) / o.orders, 2) AS contribution_margin_per_order_inr
FROM order_econ o
CROSS JOIN store_fixed s
ORDER BY o.day_part DESC;

-- Q07: Which city has the most negative contribution margin per night order?
WITH city_orders AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(net_revenue) AS total_net_revenue,
        SUM(rider_cost) AS total_rider_cost,
        SUM(packaging_cost) AS total_packaging_cost,
        SUM(gmv) AS total_gmv,
        SUM(delivery_fee) AS total_delivery_fee
    FROM orders_delivered
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY city
),
city_store_costs AS (
    SELECT
        city,
        COUNT(*) AS store_nights,
        SUM(store_night_cost) AS total_store_night_cost
    FROM store_nights
    GROUP BY city
)
SELECT
    c.city,
    c.night_orders,
    s.store_nights,
    ROUND(c.total_net_revenue / c.night_orders, 2) AS net_revenue_per_order,
    ROUND(c.total_rider_cost / c.night_orders, 2) AS rider_cost_per_order,
    ROUND(c.total_packaging_cost / c.night_orders, 2) AS packaging_cost_per_order,
    ROUND(s.total_store_night_cost / c.night_orders, 2) AS store_cost_per_order,
    ROUND(c.total_net_revenue - c.total_rider_cost - c.total_packaging_cost - s.total_store_night_cost, 2) AS total_night_cm_inr,
    ROUND((c.total_net_revenue - c.total_rider_cost - c.total_packaging_cost - s.total_store_night_cost) / c.night_orders, 2) AS cm_per_night_order_inr
FROM city_orders c
JOIN city_store_costs s ON c.city = s.city
ORDER BY cm_per_night_order_inr ASC;

-- Q08: What is the night repeat rate (% of night customers with 2+ night orders since launch)?
WITH cust_night AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM orders_delivered
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_repeat_rate_pct,
    ROUND(AVG(night_orders), 2) AS avg_night_orders_per_night_customer
FROM cust_night;

-- Q09: What is the refund rate (refunded GMV as % of GMV) for night and day orders since launch?
SELECT
    day_part,
    COUNT(*) AS orders,
    SUM(CASE WHEN has_refund THEN 1 ELSE 0 END) AS refunded_orders,
    ROUND(100.0 * AVG(CASE WHEN has_refund THEN 1.0 ELSE 0.0 END), 2) AS order_refund_incidence_pct,
    ROUND(SUM(gmv), 2) AS gross_gmv_inr,
    ROUND(SUM(refund_gmv_abs), 2) AS refunded_gmv_inr,
    ROUND(100.0 * SUM(refund_gmv_abs) / SUM(gmv), 2) AS refund_rate_gmv_pct
FROM orders_delivered
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;

-- Q10: How many duplicate order rows did you remove?
SELECT
    CAST(MAX(CASE WHEN metric = 'duplicates_removed_total' THEN value END) AS BIGINT) AS duplicates_removed_total,
    CAST(MAX(CASE WHEN metric = 'raw_exact_duplicate_rows' THEN value END) AS BIGINT) AS exact_raw_duplicates,
    CAST(MAX(CASE WHEN metric = 'cross_system_or_spelling_dupes_removed' THEN value END) AS BIGINT) AS cross_system_or_spelling_dupes,
    (SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM orders_raw) AS sql_raw_duplicate_order_id_excess
FROM data_quality_metrics;

-- Q11: How many raw rows have timestamps stamped in UTC?
SELECT
    COUNT(*) AS utc_timestamp_rows_raw,
    (SELECT COUNT(*) FROM orders_raw) AS total_raw_rows,
    ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM orders_raw), 2) AS utc_share_pct
FROM orders_raw
WHERE source_system = 'legacy_pos'
   OR CAST(created_at AS VARCHAR) LIKE '%Z';

-- Q12: Experiment: night orders per assigned user in free_delivery vs control since launch, and % lift.
WITH grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(CAST(night_orders AS DOUBLE)) AS night_orders_per_user,
        SUM(CASE WHEN is_night_user THEN 1 ELSE 0 END) AS converted_users,
        100.0 * AVG(CASE WHEN is_night_user THEN 1.0 ELSE 0.0 END) AS conversion_rate_pct
    FROM customers_enriched
    GROUP BY experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    ROUND(night_orders_per_user, 4) AS night_orders_per_assigned_user,
    converted_users,
    ROUND(conversion_rate_pct, 2) AS conversion_rate_pct,
    ROUND(
        100.0 * (
            night_orders_per_user
            / MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_user END) OVER ()
            - 1.0
        ),
        2
    ) AS pct_lift_vs_control
FROM grp
ORDER BY experiment_group DESC;
