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
