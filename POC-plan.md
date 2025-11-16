# Trino + Iceberg PoC 계획

## 1. 목표 및 전체 흐름
- **목표**: 운영 PostgreSQL 데이터를 중간 덤프 없이 Trino 한 번으로 Iceberg(Parquet) 테이블로 적재한 뒤, 다시 Trino에서 Iceberg를 조회하는 최소 PoC 환경을 구축한다.
- **파이프라인**: PostgreSQL(원본) → Trino CTAS/INSERT → Iceberg 테이블(Parquet + 메타데이터) → Trino 쿼리.
- **실제 사용자 이벤트 흐름**: 웹 서버(REST API) → PostgreSQL `src` 데이터베이스(행위 로그 축적) → Trino 스케줄 작업(CTAS/INSERT 혹은 MERGE) → Iceberg/MinIO (Parquet) → Trino/BI 통계 뷰. Iceberg 메타데이터는 `postgres_iceberg`에 저장되어 분산 환경에서도 일관된 카탈로그를 제공한다.
- Iceberg 커넥터가 테이블 생성/CTAS 시 Parquet 파일과 Iceberg 메타데이터를 자동 관리하므로, 별도 ETL 스크립트 없이 SQL만으로 덤프/적재를 해결한다.

## 2. 서비스 구성
| 서비스 | 역할 |
| --- | --- |
| webapp | FastAPI/Flask 기반의 간단한 사용자 행동 수집 API. 각 호출을 `postgres_src`의 이벤트 테이블에 적재 |
| postgres_src | 운영 데이터 시뮬레이션. 초기 users 테이블과 샘플 데이터 제공 |
| minio | Iceberg 테이블 데이터 파일(Parquet) 저장소. S3 호환 API 제공 |
| postgres_iceberg | Iceberg JDBC catalog 메타데이터 저장 |
| trino | Postgres 소스에서 읽고 Iceberg에 쓰며, Iceberg 테이블을 다시 질의 |

Iceberg 측은 “Trino Iceberg 커넥터 + JDBC catalog(PostgreSQL) + MinIO” 조합으로 구성한다.

## 3. 웹 서버 및 이벤트 수집 흐름
- 사용자 행동이 웹 서버를 거쳐 데이터로 축적되고, 주기적 배치가 Iceberg/MinIO에 Parquet 파일을 만들며, Trino가 통계를 제공하는 흐름을 명시한다. 핵심은 **이벤트 적재 → 증분 이관 → Iceberg 통계 뷰** 세 단계를 명확히 분리해 운영 리스크를 줄이는 것이다.

### 3-1. 사용자 행동 수집(웹 서버)
- `webapp` 컨테이너는 FastAPI/Flask 등 가벼운 프레임워크로 작성하고, `postgres_src`에 직접 연결하여 이벤트를 적재한다.
- 테이블 예시 (`src.public.user_events`):
  ```sql
  CREATE TABLE user_events (
    event_id UUID PRIMARY KEY,
    user_id  INTEGER,
    action   TEXT,
    payload  JSONB,
    event_ts TIMESTAMP DEFAULT now()
  );
  ```
- 엔드포인트 예시:
  - `POST /events` → body에 `user_id`, `action`, `payload`를 받아 `user_events`에 INSERT.
  - `GET /health` → 헬스 체크. 컨테이너와 DB 연결 여부 확인.
- 샘플 호출:
  ```bash
  curl -X POST http://localhost:8081/events \
    -H 'Content-Type: application/json' \
    -d '{"user_id":1,"action":"CLICK","payload":{"page":"/home"}}'
  ```

### 3-2. Iceberg로의 주기적 이관 (Parquet 적재)
- Trino CLI 또는 REST API를 크론/워크플로 엔진(Airflow, Dagster 등)에서 호출해 증분 적재를 수행한다.
- 증분 로직의 허점을 막기 위해 **체크포인트 테이블**을 두고 `event_ts` 또는 `event_id` 기준으로 마지막 적재 지점을 저장한다. 예: `postgres_iceberg.ingestion_state(last_event_ts TIMESTAMP)`.
- 주기적 작업 예시:
  ```bash
  docker exec trino trino \
    --execute "MERGE INTO iceberg.analytics.user_events t
               USING (
                 SELECT e.*
                 FROM src.public.user_events e
                 WHERE e.event_ts > (SELECT last_event_ts FROM postgres_iceberg.ingestion_state)
               ) s
               ON t.event_id = s.event_id
               WHEN MATCHED THEN UPDATE SET action = s.action, payload = s.payload, event_ts = s.event_ts
               WHEN NOT MATCHED THEN INSERT VALUES (s.event_id, s.user_id, s.action, s.payload, s.event_ts)"
  ```
  - Iceberg 테이블은 `WITH (format='PARQUET', partitioning=ARRAY['date(event_ts)'])`로 생성해 날짜 단위 스캔 비용을 줄인다.
- 작업 종료 후 최신 `event_ts`를 `ingestion_state`에 업데이트하여 다음 주기의 기준점을 명확히 남긴다.

### 3-3. 통계/조회 단계
- 통계가 필요할 때는 Trino를 통해 Iceberg 테이블 또는 요약 뷰를 질의한다. 예:
  ```sql
  SELECT date_trunc('day', event_ts) AS d,
         action,
         count(*) AS action_cnt
  FROM iceberg.analytics.user_events
  WHERE d BETWEEN current_date - INTERVAL '7' DAY AND current_date
  GROUP BY 1, 2
  ORDER BY 1, 2;
  ```
- `webapp` 혹은 별도의 `stats-service`가 Trino REST API에 쿼리를 던져 JSON을 만들어 프론트엔드에 제공할 수 있다. 이때도 Iceberg 메타데이터는 `postgres_iceberg`가 관리하므로 분산된 Trino 노드나 추가 BI 툴이 동일한 구조를 공유한다.

### 3-4. 논리적 보완 포인트
- **이벤트 유실 방지**: 트랜잭션이 보장되는 PostgreSQL에 먼저 INSERT하고, 체크포인트 기반 증분 적재로 Iceberg 측의 Eventually Consistent 특성을 보완한다.
- **중복/시간대 불일치 해결**: `MERGE INTO` + `event_ts` 파티션 구조를 통해 동일 이벤트 재처리 시에도 최신 데이터만 남긴다.
- **통계 지연 관리**: 배치 주기를 짧게(예: 5분) 두고, 긴급시에는 수동으로 Trino 작업을 재실행해 갱신한다.
- **메타데이터 일관성**: Iceberg catalog(PostgreSQL)를 단일 정보원으로 사용해 MinIO와 Trino 사이의 메타 스키마를 일관되게 유지한다.

## 4. 디렉터리 구조
```
.
├─ docker-compose.yml
├─ postgres_src/
│  └─ init.sql
└─ trino/
   └─ etc/
      ├─ catalog/
      │  ├─ iceberg.properties
      │  └─ src.properties
      ├─ jvm.config
      ├─ log.properties
      ├─ node.properties
      └─ trino-config.properties
```

## 5. 설정 파일

### 5-1. docker-compose.yml
```yaml
version: "3.9"

services:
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
      - postgres_src
      - postgres_iceberg
      - minio
    ports:
      - "8080:8080"
    volumes:
      - ./trino/etc:/etc/trino
```

### 5-2. postgres_src/init.sql
```sql
CREATE TABLE users (
  id SERIAL PRIMARY KEY,
  email TEXT,
  created_at TIMESTAMP DEFAULT now()
);

INSERT INTO users (email) VALUES
  ('a@example.com'),
  ('b@example.com'),
  ('c@example.com');
```

### 5-3. Trino 기본 설정 (`trino/etc`)
`trino-config.properties`:
```
coordinator=true
node-scheduler.include-coordinator=true
http-server.http.port=8080
discovery-server.enabled=true
discovery.uri=http://trino:8080
```

`node.properties`:
```
node.environment=dev
node.id=trino-node-1
node.data-dir=/var/trino/data
```

`jvm.config`:
```
-server
-Xmx2G
-XX:+UseG1GC
```

`log.properties`:
```
io.trino=INFO
```

### 5-4. Trino 카탈로그
`catalog/src.properties` (Postgres 원본):
```
connector.name=postgresql
connection-url=jdbc:postgresql://postgres_src:5432/src
connection-user=src
connection-password=src
```

`catalog/iceberg.properties` (Iceberg + MinIO):
```
connector.name=iceberg

iceberg.catalog.type=jdbc
iceberg.jdbc-catalog.catalog-name=iceberg
iceberg.jdbc-catalog.driver-class=org.postgresql.Driver
iceberg.jdbc-catalog.connection-url=jdbc:postgresql://postgres_iceberg:5432/iceberg
iceberg.jdbc-catalog.connection-user=iceberg
iceberg.jdbc-catalog.connection-password=iceberg
iceberg.jdbc-catalog.default-warehouse-dir=s3a://warehouse/

hive.s3.endpoint=http://minio:9000
hive.s3.aws-access-key=minio
hive.s3.aws-secret-key=minio123
hive.s3.path-style-access=true
hive.s3.ssl.enabled=false
```

## 6. 실행 절차
1. **컨테이너 기동**  
   ```bash
   docker compose up -d
   ```  
   Trino UI는 `http://localhost:8080`에서 확인.

2. **Trino CLI 접속**  
   ```bash
   docker exec -it trino trino
   # 또는 로컬에 Trino CLI가 있으면
   trino --server localhost:8080
   ```

3. **Iceberg 스키마 생성**  
   ```sql
   CREATE SCHEMA IF NOT EXISTS iceberg.demo
   WITH (location = 's3a://warehouse/demo/');
   ```

4. **Postgres → Iceberg CTAS 실행**  
   ```sql
   CREATE TABLE iceberg.demo.users_iceberg
   WITH (format = 'PARQUET') AS
   SELECT id, email, created_at
   FROM src.public.users;
   ```
   - MinIO `warehouse/demo/users_iceberg/`에 Parquet + Iceberg metadata 생성.  
   - `postgres_iceberg` DB에 Iceberg catalog용 테이블 업데이트.  
   - Trino Iceberg 커넥터를 통해 즉시 쿼리 가능.

5. **검증 쿼리**  
   ```sql
   SELECT * FROM iceberg.demo.users_iceberg;
   ```
   결과가 나오면 PoC 성공 (Postgres → Parquet → Iceberg → Trino 조회).

## 7. 설득 포인트
- **도구 최소화**: 익숙한 Postgres, MinIO, Trino 조합만으로 Iceberg PoC 완성.
- **코드리스 ETL**: `CREATE TABLE ... AS SELECT` 한 줄로 덤프 + 적재 동시 처리.
- **확장/운영 용이**: Trino만 바라보면 되므로 기존 관리자 페이지나 BI 툴과 연동 간편.
- **Iceberg 베스트 프랙티스 준수**: Trino Iceberg 커넥터가 포맷·메타파일 생애주기를 관리하므로 안정적.

## 8. 다음 단계 아이디어
1. **API 레이어 추가**  
   - 관리자 페이지 배후 API에서 Trino 쿼리 실행 후 JSON 응답 제공.  
   - 인증/권한, 쿼리 템플릿화, 모니터링 포인트 설계.
2. **주기적 동기화 전략**  
   - CTAS/INSERT를 배치 스케줄러(Airflow, Dagster 등)로 자동 실행.  
   - 증분 모드(타임스탬프 필터) 및 검증 쿼리 템플릿 정의.
3. **Iceberg 활용 확대**  
   - 추가 테이블로 확장하며 파티셔닝/버저닝 기능 테스트.  
   - MinIO → 실제 S3 전환 시 필요한 IAM/네트워크 설정 정리.

이 계획을 기반으로 PoC를 진행하면, “Trino 한 방” Iceberg 적재 플로우를 재현하고 조직 내 설득 자료로도 활용할 수 있다.
