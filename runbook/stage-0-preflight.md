# Stage 0 – 실행 환경 점검

## 목적
Docker 기반 PoC를 실행하기 전에 필수 선행 조건을 확인해 이후 단계를 한 번에 진행할 수 있도록 한다.

## 체크리스트
1. **Docker/Compose 버전**
   ```bash
   docker version
   docker compose version
   ```
   - Docker Engine 20.x 이상, Docker Compose v2 이상 권장.
2. **포트 사용 여부**
   - 로컬 5433, 5434, 8080, 8081, 9000, 9001 포트가 비어 있는지 확인.
3. **리소스**
   - 최소 4 CPU, 4 GiB RAM, 디스크 5 GiB 여유.
4. **네트워크/DNS**
   - 컨테이너 간 `postgres_src`, `minio`, `trino` 등의 호스트명이 서로 해석되는 환경인지 확인.
5. **보조 도구 (선택)**
   - Trino CLI, `psql`, MinIO Client(`mc`)가 로컬에 있다면 이후 단계 점검이 빨라짐.

> 모든 항목이 충족되면 Stage 1로 진행한다.
