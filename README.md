# Локальный Lakehouse: ELT, медальон и бенчмарк форматов/сжатия (вариант 1, Q3 «Shipping Priority»)

Стек: **MinIO** (S3) → **PostgreSQL** → **Lakekeeper** (Iceberg REST Catalog) → **Trino**. Данные — генератор TPC-H (`tpch.sf1`).
Запрос Q3: выручка по заказам сегмента BUILDING, которые надо отгрузить после 15.03.1995, топ-10.

## Архитектура

```
tpch.sf1 (генератор Trino)
     │  CTAS
     ▼
 Bronze  customer, orders, lineitem — сырые, все колонки
     │  очистка + нормализация + обогащение + join + фильтр Q3
     ▼
 Silver  order_lines — факт «строки заказов» (partition: year(orderdate))
     │  агрегат + топ-10
     ▼
 Gold    shipping_priority_top10 — 10 строк

Trino ──REST──► Lakekeeper (метаданные, хранятся в PostgreSQL)
Trino ──S3────► MinIO, бакет warehouse (parquet-файлы)
```

## Требования

- Docker Desktop (или Docker Engine + Compose v2), свободно ~6 ГБ RAM и ~10 ГБ диска
- Python 3.10+

## Запуск

```bash
# 1. поднять стек (первый раз скачает образы)
docker compose up -d
docker compose ps -a        # lakekeeper-init и minio-init должны быть Exited (0), trino — Up

# 2. зависимости Python
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r python/requirements.txt

# 3. быстрая проверка стека на маленьких данных (рекомендуется сделать первым)
python python/run_pipeline.py --scale tiny

# 4. основной прогон на sf1
python python/run_pipeline.py --scale sf1 --codec ZSTD
python python/demo_evolution_timetravel.py
python python/benchmark.py --scale sf1

# 5. собрать отчет.md из результатов
python python/make_report.py
```

Или всё сразу (пайплайн, демо, бенчмарк, отчёт): `python python/run_all.py sf1` (для проверки: `python python/run_all.py tiny`).

Веб-интерфейсы: MinIO http://localhost:9001 (`minio-root-user` / `minio-root-password`), Lakekeeper http://localhost:8181/ui, Trino http://localhost:8080 (пользователь любой).
BI (п. 6.2): `docker compose --profile bi up -d`, Metabase http://localhost:3000.

Консоль Trino: `docker exec -it lakehouse-trino trino --catalog lakehouse`.

## Методология

**Медальон.**
- Bronze — таблицы TPC-H без изменений (CTAS `SELECT *`).
- Silver — очистка (NULL в ключах, цена ≤ 0, скидка вне [0,1]), нормализация (`upper(trim(mktsegment))`), обогащение (`line_revenue`, `days_to_ship`), джойн customer ⋈ orders ⋈ lineitem и фильтры Q3. Партиционирование по `year(orderdate)`.
- Gold — `sum(line_revenue)` по `orderkey, orderdate, shippriority`, топ-10.
- `run_pipeline.py` в конце сравнивает Gold с запросом Q3, выполненным напрямую по `tpch.sf1` (допуск 1e-6 на сумму double).

**Бенчмарк** (`python/benchmark.py`). Для каждой пары формат+кодек (Parquet: NONE, SNAPPY, GZIP, ZSTD; ORC: SNAPPY, ZSTD) в отдельной схеме пересоздаются Bronze-таблицы из tpch. Меряются:
1. время записи (CTAS по каждой таблице, суммарно);
2. размер файлов (сумма `file_size_in_bytes` из `"таблица$files"`);
3. время Q3 и скан-агрегации по lineitem (Q1-подобной): 1 прогрев + 5 прогонов, медиана и минимум, wall-clock на клиенте.

Результаты: `results/benchmark.csv`, `results/benchmark.json`. Таблицы для отчёта: `results/pipeline_stats.json`. Лог schema evolution / time travel: `results/demo_log.md`.

Ограничения: замеры на одной машине, один узел Trino, sf1 — разница между кодеками во времени запросов может быть в пределах шума, размеры при этом детерминированы.

## Структура репозитория

```
docker-compose.yml          стек
scripts/init_lakekeeper.sh  bootstrap Lakekeeper + создание warehouse
trino/catalog/              каталоги Trino (lakehouse = Iceberg REST, tpch)
sql/                        Bronze / Silver / Gold + эталонный Q3
python/                     run_pipeline, benchmark, demo, make_report
results/                    результаты замеров (создаются скриптами)
отчет.md                    итоговый отчёт (генерируется make_report.py)
```

## Если что-то не запускается

- `docker compose logs lakekeeper-init` — ответ Lakekeeper на создание warehouse. Формат JSON warehouse зависит от версии Lakekeeper; если ошибка в схеме — создайте warehouse `lakehouse` через UI (http://localhost:8181/ui): S3, бакет `warehouse`, key-prefix `lakehouse`, endpoint `http://minio:9000`, region `local-01`, path-style, STS выключен, ключи как у MinIO.
- Образы заданы переменными `MINIO_IMAGE`, `MC_IMAGE`, `LAKEKEEPER_IMAGE`, `TRINO_IMAGE` — можно подставить другие теги.
- Если в вашей версии Trino другое имя сессионного свойства кодека, проверьте: `SHOW SESSION LIKE 'lakehouse.%'`.
- Полный сброс: `docker compose down -v`.
- После `DROP TABLE` файлы в MinIO могут какое-то время оставаться (политика удаления Lakekeeper).
