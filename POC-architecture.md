# Trino + Iceberg PoC 구조도

```mermaid
flowchart LR
  subgraph Clients
    U[사용자/테스트 러너]
  end

  subgraph "Application Layer"
    W[FastAPI webapp<br/>:8081]
  end

  subgraph "Source DB"
    PS[(postgres_src<br/>users / user_events)]
  end

  subgraph "Catalog DB"
    PI[(postgres_iceberg<br/>ingestion_state + Iceberg metadata)]
  end

  subgraph "Object Store"
    M[(MinIO<br/>s3a://warehouse)]
  end

  subgraph "Query Engine"
    T[Trino]
  end

  U -->|REST 호출 /events| W
  W -->|INSERT user_events| PS
  T -->|src catalog| PS
  T -->|state catalog| PI
  T -->|Iceberg catalog| M
  T -->|Iceberg metadata| PI
  T -->|MERGE & 통계 쿼리| M
  U -->|통계 요청 시 Trino| T
```

> 사용자 행동이 웹앱을 통해 `postgres_src`에 적재되고, Trino가 `state` 카탈로그의 체크포인트를 참조해 Iceberg/MinIO에 MERGE한 뒤 통계를 다시 제공하는 흐름을 표현한다.
