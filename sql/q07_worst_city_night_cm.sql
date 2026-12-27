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
