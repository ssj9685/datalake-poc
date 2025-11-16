# Stage 2 – 컨테이너 기동 및 헬스 체크

## 목적
모든 서비스(웹 앱, Postgres 2종, MinIO, Trino)를 기동하고 정상 동작 상태를 확인한다.

## 절차
1. **서비스 기동**
   ```bash
   docker compose up -d
   ```
2. **상태 확인**
   ```bash
   docker compose ps
   ```
   - 각 컨테이너 상태가 `Up`인지 확인.
3. **웹 앱 헬스체크 및 이벤트 수집 테스트**
   ```bash
   curl http://localhost:8081/health
   curl -X POST http://localhost:8081/events \
     -H 'Content-Type: application/json' \
     -d '{"user_id":1,"action":"CLICK","payload":{"page":"/home"}}'
   docker exec -it postgres_src psql -U src -d src -c 'SELECT * FROM user_events ORDER BY event_ts DESC LIMIT 5;'
   ```
   - 응답이 200 OK이고 `user_events` 테이블에 신규 행이 생기면 성공.
4. **필요 시 로그 확인**
   ```bash
   docker logs -f webapp
   docker logs -f postgres_src
   docker logs -f postgres_iceberg
   docker logs -f minio
   docker logs -f trino
   ```
   - `postgres_src`: “database system is ready to accept connections”.
   - `minio`: “API: http://minio:9000  Console: http://minio:9001”.
   - `trino`: “======== SERVER STARTED ========”.

> 이상이 없다면 Stage 3로 진행한다.
