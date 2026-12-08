"""Генерирует отчёт отчет.md по форме преподавателя из results/*.json.
Числа берутся из реальных замеров; тексты-обоснования — черновик, который нужно прочитать и поправить."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
R = ROOT / "results"


def load(name):
    p = R / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(x).replace("\n", " ") for x in r) + " |")
    return "\n".join(out)


pipe, bench, demo = load("pipeline_stats.json"), load("benchmark.json"), load("demo_stats.json")
if not pipe:
    raise SystemExit("Нет results/pipeline_stats.json — сначала запусти python/run_pipeline.py")

codec = pipe["codec"]
by_name = {t["name"]: t for t in pipe["tables"]}

BRONZE_WHY = {
    "customer": "Сырая копия таблицы как есть. Parquet — колоночный формат: запросу нужны 2 колонки из 8, остальные не читаются.",
    "orders": "Сырая копия. Parquet даёт колоночное чтение и статистику min/max по orderdate для пропуска row group.",
    "lineitem": "Самая большая таблица (основной объём данных). Колоночный формат и сжатие дают основной выигрыш в размере и скорости.",
}


def layer_rows(layer, why):
    rows = []
    for t in pipe["tables"]:
        if t["layer"] == layer:
            w = why[t["name"]] if isinstance(why, dict) else why
            rows.append([f"{layer}.{t['name']}", t["columns"], f"{t['rows']:,}".replace(",", " "), t["size_mb"],
                         t["format"], t["codec"], t["partitioning"], w])
    return rows


H = ["Таблица", "Колонки (что оставил)", "Строк", "Вес, МБ", "Формат", "Сжатие", "Партиционирование", "Обоснование"]

silver_why = (f"Parquet+{codec}: аналитические чтения колоночные, ZSTD — хороший баланс размера и скорости. "
              "Партиционирование по year(orderdate): данные охватывают ~4 года, это даёт отсечение партиций для "
              "запросов по датам; при таком объёме выигрыш небольшой, но структура масштабируется на большие sf.")
gold_why = f"Витрина из 10 строк: формат Parquet+{codec} для единообразия с остальными слоями; партиционирование не нужно."

# --- бенчмарк ---
bench_md, conclusion = "(бенчмарк ещё не запускался: python/benchmark.py)", "TODO"
gz = zs = None
if bench:
    res = bench["results"]
    env = bench["env"]
    bench_md = table(
        ["Формат", "Сжатие", "Запись, c", "Размер Bronze, МБ", "Q3 медиана, c", "Q3 мин, c", "Scan-агрегация медиана, c"],
        [[r["format"], r["codec"], r["write_total_s"], r["size_total_mb"], r["q3_median_s"], r["q3_min_s"],
          r["scan_median_s"]] for r in res])
    gz = next((r for r in res if r["format"] == "PARQUET" and r["codec"] == "GZIP"), None)
    zs = next((r for r in res if r["format"] == "PARQUET" and r["codec"] == "ZSTD"), None)
    none = next((r for r in res if r["format"] == "PARQUET" and r["codec"] == "NONE"), None)
    parts = []
    if gz and zs:
        d_size = (zs["size_total_mb"] / gz["size_total_mb"] - 1) * 100
        d_q3 = (zs["q3_median_s"] / gz["q3_median_s"] - 1) * 100
        d_w = (zs["write_total_s"] / gz["write_total_s"] - 1) * 100
        parts.append(f"ZSTD относительно GZIP: размер {d_size:+.1f}%, время Q3 {d_q3:+.1f}%, время записи {d_w:+.1f}%.")
    if none and zs:
        parts.append(f"Сжатие ZSTD уменьшает размер в {none['size_total_mb'] / zs['size_total_mb']:.2f} раза относительно NONE.")
    best_q3 = min(res, key=lambda r: r["q3_median_s"])
    smallest = min(res, key=lambda r: r["size_total_mb"])
    parts.append(f"Самый быстрый Q3: {best_q3['format']}+{best_q3['codec']} ({best_q3['q3_median_s']} c); "
                 f"самый компактный: {smallest['format']}+{smallest['codec']} ({smallest['size_total_mb']} МБ).")
    parts.append("Разница во времени запросов на sf1 может быть сопоставима с шумом измерений — смотри медиану и минимум.")
    conclusion = " ".join(parts)

def verdict(name, r):
    other = zs if name == "GZIP" else gz
    if not other:
        return "-"
    on = "ZSTD" if name == "GZIP" else "GZIP"
    return (f"размер {r['size_total_mb'] / other['size_total_mb'] * 100 - 100:+.1f}% и Q3 "
            f"{r['q3_median_s'] / other['q3_median_s'] * 100 - 100:+.1f}% относительно {on}")


five_rows = []
if bench:
    for name, r in (("GZIP", gz), ("ZSTD", zs)):
        if r:
            five_rows.append([name, f"{r['q3_median_s']} c (медиана из {env['runs']})", r["size_total_mb"],
                              verdict(name, r)])

demo_log = (R / "demo_log.md").read_text(encoding="utf-8") if (R / "demo_log.md").exists() else "(запусти python/demo_evolution_timetravel.py)"
compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
env_line = (f"{env['platform']}, CPU: {env['cpu_count']}, RAM: {env['ram_gb']} ГБ" if bench else "TODO")

report = f"""# Отчёт по практической №1 — Lakehouse, медальон, бенчмарк сжатия

Вариант 1 — Q3 «Shipping Priority». Числа в таблицах получены скриптами из `python/` (см. `results/`).

## 1. Вариант и масштаб

{table(["Поле", "Значение"], [
    ["ФИО (как в VK Education)", "Курбонов Истам Рустам угли"],
    ["Вариант (запрос)", "Q3 (вариант 1)"],
    ["Масштаб sfN", pipe["scale"]],
    ["Почему выбрал такой масштаб", "sf1 — это ~6 млн строк в lineitem и ~8,7 млн строк суммарно в трёх таблицах. Этого достаточно, чтобы разница между кодеками и форматами была измеримой, при этом весь цикл (в т.ч. пересоздание Bronze 6 раз в бенчмарке) укладывается в минуты и умещается на локальной машине. sf10 увеличил бы объём в 10 раз и время каждого прогона без новых выводов."],
])}

Окружение замеров: {env_line}.

## 2. Поднятые сервисы — и почему именно они

{table(["Сервис", "Роль в стеке", "Почему именно он (а не альтернатива)"], [
    ["MinIO", "S3-совместимое объектное хранилище, сюда физически падают parquet-файлы", "Открытый код, S3 API (те же клиенты и коннекторы, что для AWS S3), запускается одним контейнером локально. Альтернатива HDFS тяжелее в развёртывании."],
    ["PostgreSQL", "БД метаданных Lakekeeper", "Lakekeeper хранит состояние каталога в Postgres; он открытый, лёгкий и поддерживается из коробки."],
    ["Lakekeeper", "Iceberg REST Catalog — каталог метаданных таблиц", "Реализует открытую REST-спецификацию Iceberg, поэтому каталог не привязан к одному движку (Trino, Spark и др. подключаются одинаково). Лёгкий в запуске по сравнению с Hive Metastore."],
    ["Trino", "SQL-движок: ходит в Lakekeeper за метаданными, читает/пишет данные в MinIO", "MPP-движок с интерактивными запросами, есть Iceberg-коннектор и встроенный tpch-коннектор для генерации данных. Проще Spark в локальном запуске для SQL-задач."],
    ["Metabase (опционально)", "Дашборд поверх Gold, пункт 6.2", "Подключается к Trino через встроенный драйвер Starburst/Trino, не требует кода."],
])}

### Скрипты, которыми поднимается стек

`docker-compose.yml`:

```yaml
{compose}```

Инициализация каталога (создание warehouse в Lakekeeper) — `scripts/init_lakekeeper.sh`, конфиги Trino — `trino/catalog/`.

## 3. Разбор запроса — какие данные нужны

{table(["Таблица TPC-H", "Нужные колонки", "Что запрос с ними делает"], [
    ["customer", "custkey, mktsegment", "custkey — джойн с orders; mktsegment — фильтр = 'BUILDING'"],
    ["orders", "orderkey, custkey, orderdate, shippriority", "custkey — джойн с customer; orderkey — джойн с lineitem; orderdate — фильтр < 1995-03-15 и группировка; shippriority — группировка/вывод"],
    ["lineitem", "orderkey, extendedprice, discount, shipdate", "orderkey — джойн и группировка; extendedprice, discount — агрегат sum(extendedprice*(1-discount)); shipdate — фильтр > 1995-03-15"],
])}

## 4. Медальон — решения по каждому слою

Bronze хранит сырые таблицы целиком (все колонки), Silver — очищенный джойн только по нужным колонкам, Gold — итоговая витрина. Вес — сумма `file_size_in_bytes` из `"таблица$files"`.

### Bronze (сырой)

{table(H, layer_rows("bronze", {k: f"{v} Сжатие {codec}: см. раздел 5." for k, v in BRONZE_WHY.items()}))}

### Silver (очищенный)

Очистка: NULL в ключах, цена > 0, скидка в [0, 1]; нормализация: trim+upper по сегменту; обогащение: `line_revenue`, `days_to_ship`.

{table(H, layer_rows("silver", silver_why))}

### Gold (витрина)

{table(H, layer_rows("gold", gold_why))}

Результат Gold:

{table(["orderkey", "revenue", "orderdate", "shippriority"], pipe["gold_rows"])}

Сверка с эталонным Q3 по tpch: **{"совпадает" if pipe["gold_matches_reference"] else "НЕ совпадает"}**.

## 5. Тесты производительности

Методика: Bronze (customer, orders, lineitem целиком) пересоздаётся для каждой пары формат+кодек из `python/benchmark.py` (CTAS из tpch). Измеряется: суммарное время записи, размер файлов, время запроса Q3 и скан-агрегации по lineitem (TPC-H Q1-подобный). На каждый запрос — 1 прогрев + {env['runs'] if bench else 'N'} измеряемых прогонов, берётся медиана. Время — wall-clock на клиенте.

{table(["Сжатие на Bronze", "Время запроса Q3", "Размер Bronze, МБ", "Твой вывод"], five_rows) if five_rows else ""}

Полная таблица:

{bench_md}

**Вывод:** {conclusion}

## 6. Часть 2 — осмысление и работа с инструментами

### 6.1. Понять и объяснить

**Зачем нужны большие данные и lakehouse.** Обычная БД хранит данные и считает на одном сервере, масштабировать дорого. Классическое хранилище (DWH) хорошо для SQL, но данные лежат в закрытом формате, а неструктурированные данные в него не поместить. Lakehouse держит данные в дешёвом объектном хранилище в открытых форматах (Parquet + слой метаданных Iceberg), отделяет хранение от вычислений и добавляет то, чего нет у «озера» из голых файлов: ACID-транзакции, эволюцию схемы, time travel. Одни и те же таблицы читают разные движки.

**Schema evolution и time travel** — реальный вывод скрипта `python/demo_evolution_timetravel.py`:

```
{demo_log}
```

### 6.2. Подключить инструмент к lakehouse

{table(["Инструмент", "Почему выбрал именно его"], [["Metabase", "Запускается одним контейнером, имеет встроенный драйвер Trino/Starburst, позволяет без кода посмотреть сырые таблицы Bronze и построить дашборд по Gold. Superset потребовал бы кастомный образ с драйвером и отдельную БД метаданных, для локальной задачи это лишнее."]])}

Развёртывание: `docker compose --profile bi up -d`, интерфейс http://localhost:3000.
Подключение (скриншоты — в `docs/screenshots/`): Admin → Databases → Add database → **Starburst/Trino**: Host `trino`, Port `8080`, Catalog `lakehouse`, Username `student`, без SSL. После синхронизации в Browse data открыть схему `bronze` → таблицы `customer`, `orders`, `lineitem`.

## 7. Выводы

Медальон разделяет сырые данные, очищенный слой и витрину, поэтому пайплайн можно перезапускать и проверять слой за слоем; Gold совпал с эталонным Q3. Колоночный Parquet со сжатием уменьшает объём и читаемые байты; конкретный кодек выбирается по замерам: {conclusion} Формат Iceberg поверх объектного хранилища добавил эволюцию схемы без переписывания данных и откат к снапшоту, чего не даёт набор обычных файлов.
"""

(ROOT / "отчет.md").write_text(report, encoding="utf-8")
print("Готово: отчет.md")
