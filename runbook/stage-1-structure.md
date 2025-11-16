# Stage 1 – 파일 및 디렉터리 구성

## 목적
웹 앱부터 Trino까지 모든 컴포넌트가 사용할 파일을 생성해 `docker compose up`으로 곧바로 실행 가능한 상태를 만든다.

## 절차
1. **기본 디렉터리 준비**
   ```bash
   mkdir -p postgres_src postgres_iceberg trino/etc/catalog minio-data webapp
   ```
2. **`docker-compose.yml` 작성**
   ```bash
   cat <<'YAML' > docker-compose.yml
version: "3.9"

services:
  webapp:
    build: ./webapp
    container_name: webapp
    environment:
      DATABASE_URL: postgresql://src:src@postgres_src:5432/src
    ports:
      - "8081:8080"
    depends_on:
      - postgres_src

  postgres_src:
    image: postgres:15
    container_name: postgres_src
    environment:
      POSTGRES_DB: src
      POSTGRES_USER: src
      POSTGRES_PASSWORD: src
    ports:
      - "5433:5432"
    volumes:
      - ./postgres_src/init.sql:/docker-entrypoint-initdb.d/init.sql

  postgres_iceberg:
    image: postgres:15
    container_name: postgres_iceberg
    environment:
      POSTGRES_DB: iceberg
      POSTGRES_USER: iceberg
      POSTGRES_PASSWORD: iceberg
    ports:
      - "5434:5432"
    volumes:
      - ./postgres_iceberg/init.sql:/docker-entrypoint-initdb.d/init.sql

  minio:
    image: minio/minio
    container_name: minio
    command: server /data --console-address ":9001"
    environment:
      MINIO_ROOT_USER: minio
      MINIO_ROOT_PASSWORD: minio123
    ports:
      - "9000:9000"
      - "9001:9001"
    volumes:
      - ./minio-data:/data

  trino:
    image: trinodb/trino:latest
    container_name: trino
    depends_on:
      - webapp
      - postgres_src
      - postgres_iceberg
      - minio
    ports:
      - "8080:8080"
    volumes:
      - ./trino/etc:/etc/trino
YAML
   ```
3. **`postgres_src/init.sql` 작성** – 사용자 및 이벤트 테이블 모두 생성한다.
   ```bash
   cat <<'SQL' > postgres_src/init.sql
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

CREATE TABLE IF NOT EXISTS users (
  id SERIAL PRIMARY KEY,
  email TEXT NOT NULL,
  created_at TIMESTAMP DEFAULT now()
);

CREATE TABLE IF NOT EXISTS user_events (
  event_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id  INTEGER REFERENCES users(id),
  action   TEXT NOT NULL,
  payload  JSONB,
  event_ts TIMESTAMP DEFAULT now()
);

INSERT INTO users (email) VALUES
  ('a@example.com'),
  ('b@example.com'),
  ('c@example.com')
ON CONFLICT DO NOTHING;

INSERT INTO user_events (user_id, action, payload)
VALUES
  (1, 'LOGIN', '{"channel":"web"}'),
  (2, 'CLICK', '{"page":"/home"}')
ON CONFLICT DO NOTHING;
SQL
   ```
4. **Iceberg Catalog 초기화 스크립트** – 체크포인트 테이블을 자동으로 만들기 위한 파일을 작성한다.
   ```bash
   cat <<'SQL' > postgres_iceberg/init.sql
CREATE TABLE IF NOT EXISTS ingestion_state (
  id BOOLEAN PRIMARY KEY DEFAULT TRUE,
  last_event_ts TIMESTAMP NOT NULL DEFAULT '1970-01-01 00:00:00'
);

INSERT INTO ingestion_state (id, last_event_ts)
VALUES (TRUE, '1970-01-01 00:00:00')
ON CONFLICT (id) DO NOTHING;
SQL
   ```
5. **웹 서버 코드** – FastAPI + psycopg 조합으로 사용자 이벤트 API를 제공한다.
   ```bash
   cat <<'TXT' > webapp/requirements.txt
fastapi==0.110.0
uvicorn[standard]==0.27.0
psycopg[binary]==3.1.18
TXT

   cat <<'PY' > webapp/app.py
import os
import uuid
from typing import Any, Dict, Optional

import psycopg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from psycopg_pool import ConnectionPool
from psycopg.types.json import Jsonb

DATABASE_URL = os.environ["DATABASE_URL"]

pool = ConnectionPool(conninfo=DATABASE_URL, min_size=1, max_size=10)
app = FastAPI(title="User Event Collector")


class EventIn(BaseModel):
  user_id: int = Field(..., ge=1)
  action: str
  payload: Optional[Dict[str, Any]] = None


@app.on_event("startup")
def startup() -> None:
  pool.open()
  with pool.connection() as conn:
    with conn.cursor() as cur:
      cur.execute("SELECT 1")


@app.on_event("shutdown")
def shutdown() -> None:
  pool.close()


@app.get("/health")
def health() -> Dict[str, str]:
  with pool.connection() as conn:
    with conn.cursor() as cur:
      cur.execute("SELECT 1")
  return {"status": "ok"}


@app.post("/events")
def create_event(event: EventIn) -> Dict[str, Any]:
  payload = event.payload or {}
  event_id = uuid.uuid4()
  try:
    with pool.connection() as conn:
      with conn.cursor() as cur:
        cur.execute(
          """
          INSERT INTO user_events (event_id, user_id, action, payload)
          VALUES (%s, %s, %s, %s)
          RETURNING event_ts
          """,
          (str(event_id), event.user_id, event.action, Jsonb(payload)),
        )
        (event_ts,) = cur.fetchone()
      conn.commit()
  except psycopg.Error as exc:
    raise HTTPException(status_code=500, detail=str(exc)) from exc

  return {"event_id": str(event_id), "event_ts": event_ts.isoformat()}


if __name__ == "__main__":
  import uvicorn

  uvicorn.run("app:app", host="0.0.0.0", port=8080, reload=False)
PY

   cat <<'DOCKER' > webapp/Dockerfile
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \\
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
DOCKER
   ```
6. **Trino 기본 설정** – Iceberg/MinIO 조합은 동일하게 유지하되, `postgres_iceberg`를 조회할 수 있는 `state` 카탈로그를 추가한다.
   ```bash
   cat <<'CFG' > trino/etc/config.properties
coordinator=true
node-scheduler.include-coordinator=true
http-server.http.port=8080
discovery.uri=http://trino:8080
s3.endpoint=http://minio:9000
s3.aws-access-key=minio
s3.aws-secret-key=minio123
s3.path-style-access=true
s3.ssl.enabled=false
CFG

   cat <<'CFG' > trino/etc/node.properties
node.environment=dev
node.id=trino-node-1
node.data-dir=/tmp/trino-data
CFG

   cat <<'CFG' > trino/etc/jvm.config
-server
-Xmx2G
-XX:+UseG1GC
CFG

   cat <<'CFG' > trino/etc/log.properties
io.trino=INFO
CFG

   cat <<'CFG' > trino/etc/catalog/src.properties
connector.name=postgresql
connection-url=jdbc:postgresql://postgres_src:5432/src
connection-user=src
connection-password=src
CFG

   cat <<'CFG' > trino/etc/catalog/state.properties
connector.name=postgresql
connection-url=jdbc:postgresql://postgres_iceberg:5432/iceberg
connection-user=iceberg
connection-password=iceberg
CFG

   cat <<'CFG' > trino/etc/catalog/iceberg.properties
connector.name=iceberg

iceberg.catalog.type=jdbc
iceberg.jdbc-catalog.catalog-name=iceberg
iceberg.jdbc-catalog.driver-class=org.postgresql.Driver
iceberg.jdbc-catalog.connection-url=jdbc:postgresql://postgres_iceberg:5432/iceberg
iceberg.jdbc-catalog.connection-user=iceberg
iceberg.jdbc-catalog.connection-password=iceberg
iceberg.jdbc-catalog.default-warehouse-dir=s3a://warehouse/
CFG
   ```
7. **구성 검증** – 작성한 파일이 의도한 구조와 일치하는지 확인한다.
   ```bash
   docker compose config --quiet
   tree -a -I '.git|minio-data|__pycache__'
   ```

> 오류가 없다면 Stage 2 문서로 이동한다.
