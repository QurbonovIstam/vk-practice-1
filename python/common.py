"""Общие функции: подключение к Trino, выполнение SQL, замеры."""
import os
import time
from pathlib import Path

import trino

HOST = os.getenv("TRINO_HOST", "localhost")
PORT = int(os.getenv("TRINO_PORT", "8080"))
CATALOG = "lakehouse"

ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = ROOT / "sql"
RESULTS = ROOT / "results"
RESULTS.mkdir(exist_ok=True)


def connect(schema=None, codec=None):
    """Подключение к Trino. codec — кодек сжатия для записи (сессионное свойство Iceberg)."""
    props = {}
    if codec:
        props[f"{CATALOG}.compression_codec"] = codec
    return trino.dbapi.connect(
        host=HOST, port=PORT, user="student", catalog=CATALOG,
        schema=schema, session_properties=props,
    )


def execute(cur, sql):
    cur.execute(sql)
    return cur.fetchall()


def timed(cur, sql):
    t = time.perf_counter()
    rows = execute(cur, sql)
    return rows, time.perf_counter() - t


def wait_for_trino(timeout=300):
    start = time.time()
    last = None
    while time.time() - start < timeout:
        try:
            cur = connect().cursor()
            execute(cur, "SELECT count(*) FROM tpch.tiny.nation")
            execute(cur, f"SHOW SCHEMAS FROM {CATALOG}")
            return
        except Exception as e:  # Trino ещё стартует / каталог не готов
            last = e
            time.sleep(5)
    raise RuntimeError(f"Trino или Lakekeeper не отвечает за {timeout} с. Последняя ошибка: {last}")


def split_sql(text):
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def run_sql_file(cur, path, scale="sf1"):
    """Выполняет все выражения файла по очереди, возвращает список (описание, секунды)."""
    out = []
    text = Path(path).read_text(encoding="utf-8").replace("tpch.sf1", f"tpch.{scale}")
    for stmt in split_sql(text):
        head = " ".join(stmt.split())[:90]
        _, sec = timed(cur, stmt)
        print(f"  [{sec:7.2f} c] {head}")
        out.append((head, sec))
    return out


def table_stats(cur, schema, table):
    """Строк, размер файлов (байт) и число файлов таблицы."""
    rows = execute(cur, f"SELECT count(*) FROM {CATALOG}.{schema}.{table}")[0][0]
    size, files = execute(
        cur,
        f'SELECT coalesce(sum(file_size_in_bytes), 0), count(*) FROM {CATALOG}.{schema}."{table}$files"',
    )[0]
    return {"rows": rows, "size_bytes": int(size), "files": int(files)}


def table_columns(cur, schema, table):
    rows = execute(
        cur,
        f"SELECT column_name FROM {CATALOG}.information_schema.columns "
        f"WHERE table_schema = '{schema}' AND table_name = '{table}' ORDER BY ordinal_position",
    )
    return [r[0] for r in rows]
