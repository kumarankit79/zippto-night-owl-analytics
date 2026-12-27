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
