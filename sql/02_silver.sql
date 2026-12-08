-- SILVER: очистка, нормализация, обогащение, джойн в факт «строки заказов».
-- Очистка: отбрасываем строки с NULL в ключах/датах, некорректные цены и скидки.
-- Нормализация: trim + upper для сегмента.
-- Фильтр запроса Q3: сегмент BUILDING, orderdate < 1995-03-15, shipdate > 1995-03-15.
-- Обогащение: line_revenue (выручка по строке), days_to_ship (дней от заказа до отгрузки).
CREATE SCHEMA IF NOT EXISTS lakehouse.silver;

DROP TABLE IF EXISTS lakehouse.silver.order_lines;

CREATE TABLE lakehouse.silver.order_lines
WITH (format = 'PARQUET', partitioning = ARRAY['year(orderdate)']) AS
SELECT
  l.orderkey,
  l.linenumber,
  c.custkey,
  upper(trim(c.mktsegment))                       AS mktsegment,
  o.orderdate,
  o.shippriority,
  l.shipdate,
  l.extendedprice,
  l.discount,
  l.extendedprice * (1 - l.discount)              AS line_revenue,
  date_diff('day', o.orderdate, l.shipdate)       AS days_to_ship
FROM lakehouse.bronze.customer c
JOIN lakehouse.bronze.orders   o ON c.custkey  = o.custkey
JOIN lakehouse.bronze.lineitem l ON l.orderkey = o.orderkey
WHERE upper(trim(c.mktsegment)) = 'BUILDING'
  AND o.orderdate < DATE '1995-03-15'
  AND l.shipdate  > DATE '1995-03-15'
  AND l.orderkey IS NOT NULL
  AND l.extendedprice > 0
  AND l.discount BETWEEN 0 AND 1;
