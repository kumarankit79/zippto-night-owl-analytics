-- Q11: How many raw rows have timestamps stamped in UTC?
SELECT
    COUNT(*) AS utc_timestamp_rows_raw,
    (SELECT COUNT(*) FROM orders_raw) AS total_raw_rows,
    ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM orders_raw), 2) AS utc_share_pct
FROM orders_raw
WHERE source_system = 'legacy_pos'
   OR CAST(created_at AS VARCHAR) LIKE '%Z';
