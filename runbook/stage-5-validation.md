# Stage 5 – 결과 검증 및 관측

## 목적
Iceberg 적재 결과를 다양한 관점에서 검증하고 관측 포인트를 확보한다.

## 절차
1. **MinIO 객체 확인**
   - 콘솔에서 `warehouse/analytics/user_events/` 경로에 Parquet 및 metadata(manifest, snapshot) 파일이 생성되었는지 확인.
2. **Iceberg Catalog DB 점검**
   ```bash
   docker exec -it postgres_iceberg psql -U iceberg -d iceberg -c "\dt"
   ```
   - `iceberg_namespace`, `iceberg_table` 등 Iceberg 메타 테이블이 존재해야 한다.
3. **Trino Information Schema 조회 (선택)**
   ```sql
   SELECT table_name, record_count
   FROM iceberg.information_schema.tables
   WHERE table_schema = 'analytics';
   ```
4. **체크포인트 검증**
   ```bash
   docker exec -it trino trino --execute "SELECT * FROM state.public.ingestion_state";
   ```
   - `last_event_ts` 값이 방금 적재한 레코드 기준으로 갱신되어야 한다.
5. **로그/성능 캡처 (선택)**
   ```bash
   docker logs trino | tail -n 100
   -- 필요 시 Trino CLI에서
EXPLAIN ANALYZE SELECT * FROM iceberg.analytics.user_events;
   ```
   - Iceberg 테이블명이 `iceberg.analytics.user_events` 임을 잊지 않는다.

> 검증이 끝나면 Stage 6으로 넘어가 스택 정리 여부를 결정한다.
