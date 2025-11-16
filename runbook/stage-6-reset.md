# Stage 6 – 종료 및 재실행 가이드

## 목적
PoC 수행 후 리소스를 정리하고 재실행이 필요할 때의 주의사항을 명시한다.

## 절차
1. **컨테이너 종료**
   ```bash
   docker compose down -v
   ```
   - 데이터/버킷을 유지하려면 `-v` 옵션을 제거한다.
2. **환경 초기화 (선택)**
   ```bash
   rm -rf minio-data/*
   docker volume prune
   ```
3. **체크포인트 초기화 (선택)**
   - 증분 테스트를 재현하려면 `ingestion_state` 값을 과거로 되돌린다.
   ```bash
   docker exec -it postgres_iceberg psql -U iceberg -d iceberg \
     -c "UPDATE ingestion_state SET last_event_ts = '1970-01-01 00:00:00' WHERE id = TRUE;"
   ```
   - 필요하면 `src.public.user_events`를 비우거나 샘플 이벤트를 다시 삽입한다.
4. **재실행 시 유의사항**
   - 버킷 또는 DB를 삭제한 경우 Stage 3부터 다시 수행.
   - 설정을 변경했다면 `docker compose up -d --build`로 재기동.
   - 동일 포트를 사용하는 다른 서비스가 없는지 재차 확인.

> 정리가 끝나면 필요한 Stage만 선택적으로 반복하여 추가 실험을 진행한다.
