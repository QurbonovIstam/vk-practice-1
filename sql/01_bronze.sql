-- BRONZE: сырые таблицы TPC-H как есть (все колонки), без преобразований.
-- Формат/кодек задаются снаружи (python/run_pipeline.py --codec ...).
CREATE SCHEMA IF NOT EXISTS lakehouse.bronze;

DROP TABLE IF EXISTS lakehouse.bronze.customer;
DROP TABLE IF EXISTS lakehouse.bronze.orders;
DROP TABLE IF EXISTS lakehouse.bronze.lineitem;

CREATE TABLE lakehouse.bronze.customer WITH (format = 'PARQUET') AS
SELECT * FROM tpch.sf1.customer;

CREATE TABLE lakehouse.bronze.orders WITH (format = 'PARQUET') AS
SELECT * FROM tpch.sf1.orders;

CREATE TABLE lakehouse.bronze.lineitem WITH (format = 'PARQUET') AS
SELECT * FROM tpch.sf1.lineitem;
