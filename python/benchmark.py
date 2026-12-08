"""Бенчмарк форматов и кодеков: размер, время записи, скорость запросов (Q3 и скан-агрегация)."""
import argparse
import csv
import json
import platform
import statistics
import os

from common import RESULTS, connect, execute, table_stats, timed, wait_for_trino

TABLES = ["customer", "orders", "lineitem"]
VARIANTS = [
    ("PARQUET", "NONE"), ("PARQUET", "SNAPPY"), ("PARQUET", "GZIP"), ("PARQUET", "ZSTD"),
    ("ORC", "SNAPPY"), ("ORC", "ZSTD"),
]

Q3 = """
SELECT l.orderkey, sum(l.extendedprice * (1 - l.discount)) AS revenue, o.orderdate, o.shippriority
FROM lakehouse.{s}.customer c
JOIN lakehouse.{s}.orders   o ON c.custkey = o.custkey
JOIN lakehouse.{s}.lineitem l ON l.orderkey = o.orderkey
WHERE c.mktsegment = 'BUILDING' AND o.orderdate < DATE '1995-03-15' AND l.shipdate > DATE '1995-03-15'
GROUP BY l.orderkey, o.orderdate, o.shippriority
ORDER BY revenue DESC
LIMIT 10
"""

SCAN = """
SELECT returnflag, linestatus, sum(quantity) AS sum_qty, sum(extendedprice) AS sum_price,
       sum(extendedprice * (1 - discount)) AS sum_disc_price, avg(discount) AS avg_disc, count(*) AS cnt
FROM lakehouse.{s}.lineitem
WHERE shipdate <= DATE '1998-09-02'
GROUP BY returnflag, linestatus
ORDER BY returnflag, linestatus
"""


def measure(cur, sql, runs):
    execute(cur, sql)  # прогрев, не учитываем
    times = [timed(cur, sql)[1] for _ in range(runs)]
    return round(statistics.median(times), 3), round(min(times), 3)


def bench_variant(fmt, codec, scale, runs, keep):
    schema = f"bench_{fmt.lower()}_{codec.lower()}"
    cur = connect(codec=codec).cursor()
    for t in TABLES:
        execute(cur, f"DROP TABLE IF EXISTS lakehouse.{schema}.{t}")
    execute(cur, f"DROP SCHEMA IF EXISTS lakehouse.{schema}")
    execute(cur, f"CREATE SCHEMA lakehouse.{schema}")

    write, size = {}, {}
    for t in TABLES:
        _, sec = timed(cur, f"CREATE TABLE lakehouse.{schema}.{t} WITH (format = '{fmt}') "
                            f"AS SELECT * FROM tpch.{scale}.{t}")
        write[t] = round(sec, 2)
    for t in TABLES:
        size[t] = round(table_stats(cur, schema, t)["size_bytes"] / 1024 / 1024, 2)

    q3_med, q3_min = measure(cur, Q3.format(s=schema), runs)
    sc_med, sc_min = measure(cur, SCAN.format(s=schema), runs)

    if not keep:
        for t in TABLES:
            execute(cur, f"DROP TABLE lakehouse.{schema}.{t}")
        execute(cur, f"DROP SCHEMA lakehouse.{schema}")

    return {
        "format": fmt, "codec": codec, "scale": scale,
        "write_total_s": round(sum(write.values()), 2), "write_s": write,
        "size_total_mb": round(sum(size.values()), 2), "size_mb": size,
        "q3_median_s": q3_med, "q3_min_s": q3_min,
        "scan_median_s": sc_med, "scan_min_s": sc_min,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", default="sf1")
    ap.add_argument("--runs", type=int, default=5, help="число измеряемых прогонов запроса (+1 прогрев)")
    ap.add_argument("--keep", action="store_true", help="не удалять bench-таблицы после замеров")
    args = ap.parse_args()

    wait_for_trino()
    results = []
    for fmt, codec in VARIANTS:
        print(f"\n=== {fmt} + {codec} (scale={args.scale}) ===")
        r = bench_variant(fmt, codec, args.scale, args.runs, args.keep)
        print(f"  запись {r['write_total_s']} c | размер {r['size_total_mb']} МБ | "
              f"Q3 {r['q3_median_s']} c | scan {r['scan_median_s']} c")
        results.append(r)

    try:
        import psutil
        ram = round(psutil.virtual_memory().total / 1024 ** 3, 1)
    except Exception:
        ram = None
    env = {"platform": platform.platform(), "cpu_count": os.cpu_count(), "ram_gb": ram, "runs": args.runs}

    (RESULTS / "benchmark.json").write_text(
        json.dumps({"env": env, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(RESULTS / "benchmark.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["format", "codec", "scale", "write_total_s", "size_total_mb",
                    "q3_median_s", "q3_min_s", "scan_median_s", "scan_min_s"])
        for r in results:
            w.writerow([r["format"], r["codec"], r["scale"], r["write_total_s"], r["size_total_mb"],
                        r["q3_median_s"], r["q3_min_s"], r["scan_median_s"], r["scan_min_s"]])
    print("\nСохранено: results/benchmark.json, results/benchmark.csv")


if __name__ == "__main__":
    main()
