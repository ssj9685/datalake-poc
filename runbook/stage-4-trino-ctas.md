# Stage 4 – Trino 증분 적재 및 Iceberg 테이블 운영

## 목적
Trino를 통해 Iceberg 스키마/테이블을 준비하고, `state` 카탈로그의 체크포인트를 참조한 증분 MERGE 작업을 실행한다.

## 절차
1. **Trino CLI 접속**
   ```bash
   docker exec -it trino trino
   # 또는 로컬 CLI 사용 시
   # trino --server localhost:8080
   ```
2. **Iceberg 스키마 생성**
   ```sql
   CREATE SCHEMA IF NOT EXISTS iceberg.analytics
   WITH (location = 's3a://warehouse/analytics/');
   ```
   - 확인: `SHOW SCHEMAS FROM iceberg LIKE 'analytics';`
3. **대상 테이블 생성** – 이벤트 테이블은 날짜 기준 파티셔닝으로 생성한다.
   ```sql
   CREATE TABLE IF NOT EXISTS iceberg.analytics.user_events (
     event_id UUID,
     user_id INTEGER,
     action VARCHAR,
     payload JSON,
     event_ts TIMESTAMP
   )
   WITH (
     format = 'PARQUET',
     partitioning = ARRAY['date(event_ts)']
   );
   ```
4. **증분 MERGE 실행** – `ingestion_state`의 `last_event_ts` 이후 데이터만 Iceberg에 반영한다.
   ```sql
   MERGE INTO iceberg.analytics.user_events t
   USING (
     SELECT e.*
     FROM src.public.user_events e
     WHERE e.event_ts > (
       SELECT last_event_ts FROM state.public.ingestion_state WHERE id = TRUE
     )
   ) s
   ON t.event_id = s.event_id
   WHEN MATCHED THEN UPDATE SET
     user_id = s.user_id,
     action = s.action,
     payload = s.payload,
     event_ts = s.event_ts
   WHEN NOT MATCHED THEN INSERT VALUES (s.event_id, s.user_id, s.action, s.payload, s.event_ts);
   ```
   - 결과 메시지의 `rows` 값을 기록해 증분 처리 건수를 파악한다.
5. **체크포인트 업데이트**
   ```sql
   WITH new_max AS (
     SELECT COALESCE(MAX(event_ts), (
       SELECT last_event_ts FROM state.public.ingestion_state WHERE id = TRUE
     )) AS max_ts
     FROM src.public.user_events
     WHERE event_ts > (
       SELECT last_event_ts FROM state.public.ingestion_state WHERE id = TRUE
     )
   )
   UPDATE state.public.ingestion_state
   SET last_event_ts = new_max.max_ts
   FROM new_max
   WHERE id = TRUE;
   ```
   - `SELECT * FROM state.public.ingestion_state;`로 값이 갱신되었는지 다시 확인한다.
6. **샘플 통계 쿼리** – Iceberg 테이블이 최신 데이터로 채워졌는지 Trino에서 바로 확인한다.
   ```sql
SELECT date_trunc('day', event_ts) AS d,
       action,
       count(*) AS action_cnt
FROM iceberg.analytics.user_events
WHERE date_trunc('day', event_ts) >= current_date - INTERVAL '7' DAY
GROUP BY 1, 2
ORDER BY 1, 2;
   ```

> 증분 적재와 체크포인트 업데이트가 정상 수행되면 Stage 5로 이동한다.
