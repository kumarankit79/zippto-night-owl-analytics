-- Q10: How many duplicate order rows did you remove?
SELECT
    CAST(MAX(CASE WHEN metric = 'duplicates_removed_total' THEN value END) AS BIGINT) AS duplicates_removed_total,
    CAST(MAX(CASE WHEN metric = 'raw_exact_duplicate_rows' THEN value END) AS BIGINT) AS exact_raw_duplicates,
    CAST(MAX(CASE WHEN metric = 'cross_system_or_spelling_dupes_removed' THEN value END) AS BIGINT) AS cross_system_or_spelling_dupes,
    (SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM orders_raw) AS sql_raw_duplicate_order_id_excess
FROM data_quality_metrics;
