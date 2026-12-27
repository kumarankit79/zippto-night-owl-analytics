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
