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
