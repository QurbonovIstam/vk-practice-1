"""ELT-пайплайн: Bronze -> Silver -> Gold + проверка Gold против эталонного Q3."""
import argparse
import json

from common import (RESULTS, SQL_DIR, connect, execute, run_sql_file, table_columns,
                    table_stats, timed, wait_for_trino)

PARTITIONING = {"silver.order_lines": "year(orderdate)"}
LAYERS = [
    ("bronze", ["customer", "orders", "lineitem"]),
    ("silver", ["order_lines"]),
    ("gold", ["shipping_priority_top10"]),
]
STEPS = [("bronze", "01_bronze.sql"), ("silver", "02_silver.sql"), ("gold", "03_gold.sql")]


def same(a, b):
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if x[0] != y[0] or x[2] != y[2] or x[3] != y[3]:
            return False
        if abs(x[1] - y[1]) > 1e-6 * max(1.0, abs(x[1])):
            return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", default="sf1", help="sf1 (по заданию) или tiny для быстрой проверки стека")
    ap.add_argument("--codec", default="ZSTD", help="NONE | SNAPPY | GZIP | ZSTD | LZ4")
    args = ap.parse_args()

    print("Жду Trino + Lakekeeper...")
    wait_for_trino()
    cur = connect(codec=args.codec).cursor()

    step_time = {}
    for layer, fname in STEPS:
        print(f"\n== {layer.upper()} ({fname}), scale={args.scale}, codec={args.codec} ==")
        res = run_sql_file(cur, SQL_DIR / fname, scale=args.scale)
        step_time[layer] = round(sum(s for _, s in res), 2)

    tables = []
    for layer, names in LAYERS:
        for t in names:
            st = table_stats(cur, layer, t)
            key = f"{layer}.{t}"
            tables.append({
                "layer": layer, "name": t,
                "columns": ", ".join(table_columns(cur, layer, t)),
                "rows": st["rows"], "files": st["files"],
                "size_mb": round(st["size_bytes"] / 1024 / 1024, 3),
                "format": "PARQUET", "codec": args.codec,
                "partitioning": PARTITIONING.get(key, "нет"),
            })

    print("\n== Сверка Gold с эталонным Q3 (tpch) ==")
    ref_sql = (SQL_DIR / "04_q3_reference.sql").read_text(encoding="utf-8").replace("tpch.sf1", f"tpch.{args.scale}")
    ref, ref_sec = timed(cur, ref_sql)
    gold = execute(cur, "SELECT orderkey, revenue, orderdate, shippriority "
                        "FROM lakehouse.gold.shipping_priority_top10 ORDER BY revenue DESC")
    ok = same(ref, gold)
    print(f"Эталон: {len(ref)} строк, Gold: {len(gold)} строк, совпадают: {ok}")
    for r in gold:
        print("  ", r)

    out = {
        "scale": args.scale, "codec": args.codec, "step_seconds": step_time,
        "tables": tables, "gold_matches_reference": ok, "reference_seconds": round(ref_sec, 2),
        "gold_rows": [[str(v) for v in r] for r in gold],
    }
    (RESULTS / "pipeline_stats.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nСохранено: results/pipeline_stats.json")
    if not ok:
        raise SystemExit("Gold не совпал с эталонным Q3!")


if __name__ == "__main__":
    main()
