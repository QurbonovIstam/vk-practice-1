#!/bin/sh
# Инициализация Lakekeeper: bootstrap + создание warehouse "lakehouse" поверх MinIO.
# Скрипт идемпотентный: повторный запуск не ломает уже созданное.
set -eu
LK="http://lakekeeper:8181"

echo "[init] bootstrap Lakekeeper"
code=$(curl -s -o /tmp/bootstrap.out -w "%{http_code}" -X POST "$LK/management/v1/bootstrap" \
  -H "Content-Type: application/json" -d '{"accept-terms-of-use": true}' || true)
echo "[init] bootstrap -> HTTP $code (400/409 при повторном запуске — это нормально)"

echo "[init] create warehouse lakehouse"
code=$(curl -s -o /tmp/wh.out -w "%{http_code}" -X POST "$LK/management/v1/warehouse" \
  -H "Content-Type: application/json" -d '{
    "warehouse-name": "lakehouse",
    "project-id": "00000000-0000-0000-0000-000000000000",
    "storage-profile": {
      "type": "s3",
      "bucket": "warehouse",
      "key-prefix": "lakehouse",
      "endpoint": "http://minio:9000",
      "region": "local-01",
      "path-style-access": true,
      "flavor": "s3-compat",
      "sts-enabled": false
    },
    "storage-credential": {
      "type": "s3",
      "credential-type": "access-key",
      "aws-access-key-id": "minio-root-user",
      "aws-secret-access-key": "minio-root-password"
    }
  }' || true)
echo "[init] warehouse -> HTTP $code"
case "$code" in
  2*) echo "[init] warehouse created" ;;
  409) echo "[init] warehouse already exists" ;;
  *) echo "[init] ОШИБКА, ответ Lakekeeper:"; cat /tmp/wh.out; echo; exit 1 ;;
esac
