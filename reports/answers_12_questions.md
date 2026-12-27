# Zippto Night Owl — Answers to All 12 Business Questions

All results are generated directly by executing DuckDB SQL queries on the cleaned `zippto_analytics.duckdb` database.

## Summary Table

| # | Question | Answer | SQL File |
|---|---|---|---|
| **Q01** | How many delivered orders are there after cleaning (all 16 weeks)? | 316,981 delivered orders | `sql/q01_delivered_orders.sql` |
| **Q02** | What is the net GMV (GMV minus refunds) by city since launch? Rank the cities. | #1 Bengaluru: ₹32,123,771.74 | #2 Mumbai: ₹29,164,027.49 | #3 Gurugram: ₹17,017,372.66 | #4 Hyderabad: ₹16,815,852.52 | `sql/q02_net_gmv_by_city.sql` |
| **Q03** | What share of orders since launch are night orders (%)? | 16.89% (29,343 / 173,726) | `sql/q03_night_order_share.sql` |
| **Q04** | What is the average order value (GMV) of night orders and of day orders since launch? | Night: ₹475.08 | Day: ₹575.30 | `sql/q04_aov_night_day.sql` |
| **Q05** | What is the on-time % (delivered within promised minutes) for night and day orders since launch? | Night: 80.31% | Day: 66.58% | `sql/q05_ontime_pct.sql` |
| **Q06** | What is the contribution margin per order for night and day orders since launch (incl. all night store-nights)? | Night: ₹-21.52/order | Day: ₹97.17/order | `sql/q06_contribution_margin.sql` |
| **Q07** | Which city has the most negative contribution margin per night order? | Hyderabad (₹-52.14 per night order) | `sql/q07_worst_city_night_cm.sql` |
| **Q08** | What is the night repeat rate (% of night customers with 2+ night orders since launch)? | 85.72% (7,687 / 8,968) | `sql/q08_night_repeat_rate.sql` |
| **Q09** | What is the refund rate (refunded GMV as % of GMV) for night and day orders since launch? | Night: 2.72% of GMV | Day: 1.81% of GMV | `sql/q09_refund_rate.sql` |
| **Q10** | How many duplicate order rows did you remove? | 3,702 (1,133 exact + 2,569 cross-system/spelling) | `sql/q10_duplicates_removed.sql` |
| **Q11** | How many raw rows have timestamps stamped in UTC? | 102,224 rows (30.04% of raw) | `sql/q11_utc_timestamps.sql` |
| **Q12** | Experiment: night orders per assigned user in free_delivery vs control since launch, and % lift. | free_delivery: 0.7467 | control: 0.6501 | lift: +14.85% | `sql/q12_experiment_lift.sql` |

## Detailed Results & SQL Queries

### Q01: How many delivered orders are there after cleaning (all 16 weeks)?
```sql
SELECT COUNT(*) AS delivered_orders_all_16_weeks
FROM orders_delivered;
```

|   delivered_orders_all_16_weeks |
|--------------------------------:|
|                          316981 |

### Q02: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
```sql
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
```

|   city_rank | city      |   delivered_orders |   gross_gmv_inr |   refunded_gmv_inr |   net_gmv_inr |
|------------:|:----------|-------------------:|----------------:|-------------------:|--------------:|
|           1 | Bengaluru |              58749 |     3.27689e+07 |             645157 |   3.21238e+07 |
|           2 | Mumbai    |              53326 |     2.97502e+07 |             586163 |   2.9164e+07  |
|           3 | Gurugram  |              31009 |     1.73517e+07 |             334294 |   1.70174e+07 |
|           4 | Hyderabad |              30642 |     1.7133e+07  |             317167 |   1.68159e+07 |

### Q03: What share of orders since launch are night orders (%)?
```sql
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_orders_since_launch,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_order_share_pct
FROM orders_delivered
WHERE since_launch = TRUE;
```

|   night_orders |   total_orders_since_launch |   night_order_share_pct |
|---------------:|----------------------------:|------------------------:|
|          29343 |                      173726 |                   16.89 |

### Q04: What is the average order value (GMV) of night orders and of day orders since launch?
```sql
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
```

| day_part   |   orders |   avg_order_value_gmv_inr |   median_order_value_gmv_inr |   avg_net_gmv_inr |
|:-----------|---------:|--------------------------:|-----------------------------:|------------------:|
| Night      |    29343 |                    475.08 |                       429.37 |            462.16 |
| Day        |   144383 |                    575.3  |                       519.79 |            564.89 |

### Q05: What is the on-time % (delivered within promised minutes) for night and day orders since launch?
```sql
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
```

| day_part   |   orders |   on_time_orders |   on_time_pct |   avg_delivered_min |   avg_promised_min |
|:-----------|---------:|-----------------:|--------------:|--------------------:|-------------------:|
| Night      |    29343 |            23566 |         80.31 |               12.51 |                 15 |
| Day        |   144383 |            96136 |         66.58 |                9.12 |                 10 |

### Q06: What is the contribution margin per order for night and day orders since launch (incl. all night store-nights)?
```sql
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
```

| day_part   |   orders |   net_revenue_per_order |   rider_cost_per_order |   packaging_cost_per_order |   store_cost_per_order |   total_contribution_inr |   contribution_margin_per_order_inr |
|:-----------|---------:|------------------------:|-----------------------:|---------------------------:|-----------------------:|-------------------------:|------------------------------------:|
| Night      |    29343 |                  113.71 |                  58    |                          7 |                  70.23 |        -631513           |                              -21.52 |
| Day        |   144383 |                  138.99 |                  34.81 |                          7 |                   0    |              1.40303e+07 |                               97.17 |

### Q07: Which city has the most negative contribution margin per night order?
```sql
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
```

| city      |   night_orders |   store_nights |   net_revenue_per_order |   rider_cost_per_order |   packaging_cost_per_order |   store_cost_per_order |   total_night_cm_inr |   cm_per_night_order_inr |
|:----------|---------------:|---------------:|------------------------:|-----------------------:|---------------------------:|-----------------------:|---------------------:|-------------------------:|
| Hyderabad |           5061 |            224 |                  114.65 |                     58 |                          7 |                 101.8  |            -263896   |                   -52.14 |
| Gurugram  |           5239 |            224 |                  112.68 |                     58 |                          7 |                  98.34 |            -265380   |                   -50.65 |
| Mumbai    |           8973 |            224 |                  113.01 |                     58 |                          7 |                  57.42 |             -84421.6 |                    -9.41 |
| Bengaluru |          10070 |            224 |                  114.39 |                     58 |                          7 |                  51.16 |             -17815.7 |                    -1.77 |

### Q08: What is the night repeat rate (% of night customers with 2+ night orders since launch)?
```sql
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
```

|   night_customers |   repeat_night_customers |   night_repeat_rate_pct |   avg_night_orders_per_night_customer |
|------------------:|-------------------------:|------------------------:|--------------------------------------:|
|              8968 |                     7687 |                   85.72 |                                  3.27 |

### Q09: What is the refund rate (refunded GMV as % of GMV) for night and day orders since launch?
```sql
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
```

| day_part   |   orders |   refunded_orders |   order_refund_incidence_pct |   gross_gmv_inr |   refunded_gmv_inr |   refund_rate_gmv_pct |
|:-----------|---------:|------------------:|-----------------------------:|----------------:|-------------------:|----------------------:|
| Night      |    29343 |              1357 |                         4.62 |     1.39402e+07 |   378998           |                  2.72 |
| Day        |   144383 |              4320 |                         2.99 |     8.30637e+07 |        1.50378e+06 |                  1.81 |

### Q10: How many duplicate order rows did you remove?
```sql
SELECT
    CAST(MAX(CASE WHEN metric = 'duplicates_removed_total' THEN value END) AS BIGINT) AS duplicates_removed_total,
    CAST(MAX(CASE WHEN metric = 'raw_exact_duplicate_rows' THEN value END) AS BIGINT) AS exact_raw_duplicates,
    CAST(MAX(CASE WHEN metric = 'cross_system_or_spelling_dupes_removed' THEN value END) AS BIGINT) AS cross_system_or_spelling_dupes,
    (SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM orders_raw) AS sql_raw_duplicate_order_id_excess
FROM data_quality_metrics;
```

|   duplicates_removed_total |   exact_raw_duplicates |   cross_system_or_spelling_dupes |   sql_raw_duplicate_order_id_excess |
|---------------------------:|-----------------------:|---------------------------------:|------------------------------------:|
|                       3702 |                   1133 |                             2569 |                                3702 |

### Q11: How many raw rows have timestamps stamped in UTC?
```sql
SELECT
    COUNT(*) AS utc_timestamp_rows_raw,
    (SELECT COUNT(*) FROM orders_raw) AS total_raw_rows,
    ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM orders_raw), 2) AS utc_share_pct
FROM orders_raw
WHERE source_system = 'legacy_pos'
   OR CAST(created_at AS VARCHAR) LIKE '%Z';
```

|   utc_timestamp_rows_raw |   total_raw_rows |   utc_share_pct |
|-------------------------:|-----------------:|----------------:|
|                   102224 |           340249 |           30.04 |

### Q12: Experiment: night orders per assigned user in free_delivery vs control since launch, and % lift.
```sql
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
```

| experiment_group   |   assigned_users |   total_night_orders |   night_orders_per_assigned_user |   converted_users |   conversion_rate_pct |   pct_lift_vs_control |
|:-------------------|-----------------:|---------------------:|---------------------------------:|------------------:|----------------------:|----------------------:|
| free_delivery      |            21098 |                15754 |                           0.7467 |              4542 |                 21.53 |                 14.85 |
| control            |            20902 |                13589 |                           0.6501 |              4426 |                 21.18 |                  0    |