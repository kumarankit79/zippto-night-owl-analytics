# Zippto Night Owl — Data Quality & Cleaning Audit Report

## 1. Executive Summary

The raw `orders.csv` file contains **340,249** rows (336,547 unique `order_id` values) spanning **2026-08-03** to **2026-11-22** (16 full weeks; Night Owl launched on **2026-09-28 00:00 IST**, Week 9).

Every single row in the raw file is reconciled cleanly with zero conflicting duplicates and zero unmapped references:

| Stage | Row Count | Delta | Explanation |
|---|---:|---:|---|
| Raw `orders.csv` | 340,249 | — | Full extract across 16 weeks (Weeks 1–16) |
| Remove duplicate order rows | 336,547 | -3,702 | 1,133 exact raw duplicates + 2,569 cross-system (`app` vs `legacy_pos`) / city-spelling duplicates |
| Exclude QA test orders (`is_test = True`) | 335,647 | -900 | Synthetic `C_TEST_QA` orders with GMV = ₹1.00 |
| Exclude `CANCELLED` orders | 326,986 | -8,661 | Cancelled orders retained in `orders_cancelled.parquet` for audit only |
| Link `REFUNDED` rows to parent orders | 316,981 | -10,005 | Negative-GMV `-R` rows linked via `base_order_id` (not deleted!) |
| **Final Delivered Orders (All 16 Weeks)** | **316,981** | — | 143,255 pre-launch + 144,383 day post-launch + 29,343 night post-launch |

## 2. Detailed Data-Quality Findings

### 2.1 Mixed Timezones (UTC vs IST)
- **UTC rows (`source_system = 'legacy_pos'`, ISO-8601 ending in `Z`):** 102,224 rows (30.04%)
- **IST rows (`source_system = 'app'`, naive local time):** 238,025 rows (69.96%)
- **Invalid/unparseable timestamps:** 0
- **Rule applied:** Convert `legacy_pos` UTC timestamps to `Asia/Kolkata` (+5:30). Localize `app` timestamps directly to `Asia/Kolkata` without shifting.

### 2.2 City Name Standardization
- **Rows standardized:** 102,359 rows across 9 non-canonical spellings (including trailing whitespace in `'bengaluru '` and `'hyderabad '`).
- **Unmapped values after cleaning:** 0
- **City mismatch vs `stores.csv` / `riders.csv` / `customers.csv` (non-test):** 0 / 0 / 0

| Raw City String | Canonical City | Rows Standardized |
|---|---|---:|
| `'Bombay'` | Mumbai | 15,687 |
| `'mumbai'` | Mumbai | 15,577 |
| `'bengaluru '` | Bengaluru | 11,624 |
| `'Bangalore'` | Bengaluru | 11,578 |
| `'BLR'` | Bengaluru | 11,501 |
| `'Gurgaon'` | Gurugram | 9,228 |
| `'gurugram'` | Gurugram | 9,088 |
| `'hyderabad '` | Hyderabad | 9,041 |
| `'Hyd'` | Hyderabad | 9,035 |

### 2.3 Duplicate Order Records
- **Total duplicate rows removed:** **3,702**
  - Exact duplicates (identical across all raw columns): **1,133**
  - Cross-system / city-spelling duplicates (identical after IST + city normalization): **2,569**
- **Conflicting duplicate `order_id`s after normalization:** 0 (0 — every duplicate pair is 100% consistent after cleaning).
- **Breakdown by status:** `{'DELIVERED': 3477, 'REFUNDED': 123, 'CANCELLED': 102}`
- **Breakdown by `is_test`:** `{'False': 3685, 'True': 17}`

### 2.4 Refund Transactions & Timing Trap
- **Deduplicated refund rows identified:** 10,005 (all with `order_id` ending in `-R` and negative `gmv`).
- **Unmatched refunds:** 0 (100% linked to a delivered parent order).
- **Refund delay:** Every refund occurs exactly **360 minutes (6.0 hours)** after its parent order.
- **Refunds crossing Night/Day boundary:** **4,303** (e.g., a 01:00 IST night order refunded at 07:00 IST).
- **Refunds crossing Launch boundary (28 Sep 2026 00:00 IST):** **33**.
- **Rule applied:** Refunds are attributed to their parent order's city, timestamp, night/day flag, and since-launch flag to prevent misattributing night refunds to day or pre-launch refunds to post-launch.

### 2.5 Test Orders & Referential Integrity
- **Raw `is_test = True` rows:** 917 (all have `customer_id = 'C_TEST_QA'`, `order_id` prefix `T`, `gmv = ₹1.00`).
- **After deduplication:** 900 test rows excluded (`{'DELIVERED': 870, 'CANCELLED': 30}`).
- **Missing `customer_id` in non-test orders:** 0 (all 917 raw missing customer refs are `is_test = True`).
- **Missing `store_id` / `rider_id`:** 0 / 0.

### 2.6 Missing Values (Before vs After Cleaning)
| Column | Missing (Raw `orders.csv`) | Missing (Cleaned `orders_delivered`) | Notes |
|---|---:|---:|---|
| `order_id` | 0 | 0 |  |
| `customer_id` | 0 | 0 |  |
| `store_id` | 0 | 0 |  |
| `rider_id` | 0 | 0 |  |
| `city` | 0 | 0 |  |
| `created_at` | 0 | 0 |  |
| `source_system` | 0 | 0 |  |
| `status` | 0 | 0 |  |
| `gmv` | 0 | 0 |  |
| `discount` | 0 | 0 |  |
| `delivery_fee` | 0 | 0 |  |
| `promo_code` | 280,899 | 259,991 | Expected when no promo code was applied |
| `promised_minutes` | 0 | 0 |  |
| `delivered_minutes` | 18,921 | 0 | Null only on CANCELLED and REFUNDED rows in raw data |
| `is_test` | 0 | 0 |  |

### 2.7 Store-Night Cost Coverage
- **Night-enabled stores:** 16 (4 per city: Bengaluru, Mumbai, Gurugram, Hyderabad).
- **Nights since launch (2026-09-28 to 2026-11-22):** 56 nights.
- **Total applicable store-nights:** 896 (zero-order store-nights: 0).
- **Total night store operating cost:** ₹2,060,800.00 (₹2,300 × 896 store-nights).
