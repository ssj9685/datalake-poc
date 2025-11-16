# Stage 3 – MinIO 버킷 및 Iceberg Catalog 준비

## 목적
Iceberg 테이블이 저장될 S3 호환 버킷을 만들고 Iceberg JDBC Catalog(Postgres)가 정상 응답하는지, 증분 적재 기준이 될 `ingestion_state` 테이블이 준비됐는지 확인한다.

## 절차
1. **MinIO 콘솔 로그인**
   - 브라우저에서 `http://localhost:9001` 접속.
   - ID/Password: `minio` / `minio123`.
2. **버킷 생성**
   - "Buckets" → "Create Bucket" → 이름 `warehouse` 입력 후 생성.
   - Iceberg warehouse 경로 `s3a://warehouse/` 와 동일해야 한다.
3. **CLI로 대체 (선택)**
   ```bash
   docker run --rm --network host \
     minio/mc mc alias set local http://127.0.0.1:9000 minio minio123
   docker run --rm --network host \
     minio/mc mc mb local/warehouse
   ```
4. **Iceberg Catalog DB 확인**
   ```bash
   docker exec -it postgres_iceberg pg_isready
   ```
   - `accepting connections` 메시지를 확인.
5. **증분 기준 테이블 생성 (`ingestion_state`)**
   ```bash
   docker exec -it postgres_iceberg psql -U iceberg -d iceberg <<'SQL'
CREATE TABLE IF NOT EXISTS ingestion_state (
  id BOOLEAN PRIMARY KEY DEFAULT TRUE,
  last_event_ts TIMESTAMP NOT NULL DEFAULT '1970-01-01 00:00:00'
);

INSERT INTO ingestion_state (id, last_event_ts)
VALUES (TRUE, '1970-01-01 00:00:00')
ON CONFLICT (id) DO NOTHING;
SQL
   ```
   - Trino에서는 `state.public.ingestion_state`로 조회하여 마지막 적재 시점을 확인/업데이트한다.

> 버킷과 Catalog가 준비되면 Stage 4로 이동한다.
