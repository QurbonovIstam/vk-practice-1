"""Часть 2: schema evolution на Silver и time travel / восстановление из снапшота."""
import json

from common import RESULTS, connect, execute, table_stats, wait_for_trino

LOG = []


def log(msg=""):
    print(msg)
    LOG.append(msg)


def show(cur, title, sql):
    rows = execute(cur, sql)
    log(f"-- {title}\n{sql}")
    for r in rows:
        log("   " + " | ".join(str(v) for v in r))
    log()
    return rows


def main():
    wait_for_trino()
    cur = connect().cursor()
    S = "lakehouse.silver.order_lines"
    snaps = lambda t: f'SELECT snapshot_id, committed_at, operation FROM lakehouse.silver."{t}$snapshots" ORDER BY committed_at'

    log("# 1. Schema evolution на Silver (lakehouse.silver.order_lines)\n")
    before = table_stats(cur, "silver", "order_lines")
    n_snap_before = len(execute(cur, snaps("order_lines")))
    show(cur, "схема до", f"DESCRIBE {S}")
    execute(cur, f"ALTER TABLE {S} ADD COLUMN priority_label varchar")
    log(f"ALTER TABLE {S} ADD COLUMN priority_label varchar\n")
    show(cur, "старые строки видят новую колонку как NULL",
         f"SELECT orderkey, shippriority, priority_label FROM {S} LIMIT 3")
    execute(cur, f"ALTER TABLE {S} RENAME COLUMN priority_label TO shipping_label")
    log(f"ALTER TABLE {S} RENAME COLUMN priority_label TO shipping_label\n")
    show(cur, "схема после", f"DESCRIBE {S}")
    after = table_stats(cur, "silver", "order_lines")
    n_snap_after = len(execute(cur, snaps("order_lines")))
    log(f"Файлов данных до/после: {before['files']} / {after['files']}; "
        f"строк до/после: {before['rows']} / {after['rows']}; "
        f"снапшотов до/после: {n_snap_before} / {n_snap_after}")
    log("Вывод: данные не переписывались — изменилась только метаданная схема (id колонок в Iceberg стабильны).\n")
    execute(cur, f"ALTER TABLE {S} DROP COLUMN shipping_label")
    log(f"ALTER TABLE {S} DROP COLUMN shipping_label  -- вернули исходную схему\n")

    log("# 2. Time travel и восстановление из снапшота\n")
    D = "lakehouse.silver.order_lines_demo"
    execute(cur, f"DROP TABLE IF EXISTS {D}")
    execute(cur, f"CREATE TABLE {D} AS SELECT * FROM {S}")
    good_rows = execute(cur, snaps("order_lines_demo"))
    good = good_rows[-1][0]
    n_good = execute(cur, f"SELECT count(*) FROM {D}")[0][0]
    show(cur, "снапшоты после создания копии", snaps("order_lines_demo"))
    log(f"Хороший снапшот: {good}, строк: {n_good}\n")

    execute(cur, f"DELETE FROM {D} WHERE orderdate >= DATE '1994-01-01'")
    n_bad = execute(cur, f"SELECT count(*) FROM {D}")[0][0]
    log(f"DELETE FROM {D} WHERE orderdate >= DATE '1994-01-01'  -- имитация ошибки\nСтрок после удаления: {n_bad}\n")
    show(cur, "снапшоты после удаления", snaps("order_lines_demo"))

    n_tt = execute(cur, f"SELECT count(*) FROM {D} FOR VERSION AS OF {good}")[0][0]
    log(f"SELECT count(*) FROM {D} FOR VERSION AS OF {good}  -> {n_tt} (старая версия читается)\n")

    execute(cur, f"CALL lakehouse.system.rollback_to_snapshot('silver', 'order_lines_demo', {good})")
    n_rb = execute(cur, f"SELECT count(*) FROM {D}")[0][0]
    log(f"CALL lakehouse.system.rollback_to_snapshot('silver', 'order_lines_demo', {good})\n"
        f"Строк после отката: {n_rb}  (ожидали {n_good}) -> {'OK' if n_rb == n_good else 'НЕ СОВПАЛО'}\n")
    execute(cur, f"DROP TABLE {D}")

    (RESULTS / "demo_log.md").write_text("\n".join(LOG), encoding="utf-8")
    (RESULTS / "demo_stats.json").write_text(json.dumps({
        "files_before": before["files"], "files_after": after["files"],
        "snapshots_before": n_snap_before, "snapshots_after": n_snap_after,
        "rows_good": n_good, "rows_after_delete": n_bad, "rows_after_rollback": n_rb,
    }, indent=2), encoding="utf-8")
    print("Сохранено: results/demo_log.md")
    if n_rb != n_good:
        raise SystemExit("Откат не восстановил данные!")


if __name__ == "__main__":
    main()
