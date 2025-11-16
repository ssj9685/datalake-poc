# Trino + Iceberg PoC 실행 런북 (Index)

세부 단계는 Stage 단위로 분리되어 `runbook/` 디렉터리에 저장되어 있다. 각 문서는 독립적으로 읽고 실행할 수 있으며, 아래 순서대로 따라가면 전체 PoC 흐름을 그대로 재현할 수 있다.

| Stage   | 설명                                   | 파일                               |
| ------- | -------------------------------------- | ---------------------------------- |
| Stage 0 | 실행 환경 및 선행 조건 점검            | `runbook/stage-0-preflight.md`     |
| Stage 1 | 웹앱·DB·Trino 구성 파일 생성           | `runbook/stage-1-structure.md`     |
| Stage 2 | 컨테이너 기동, 웹앱 헬스 체크/이벤트 적재 | `runbook/stage-2-containers.md`    |
| Stage 3 | MinIO 버킷 & Iceberg Catalog/체크포인트 준비 | `runbook/stage-3-minio-iceberg.md` |
| Stage 4 | Trino 증분 MERGE 및 Iceberg 통계 조회   | `runbook/stage-4-trino-ctas.md`    |
| Stage 5 | 결과 검증 및 관측 포인트               | `runbook/stage-5-validation.md`    |
| Stage 6 | 종료 및 재실행 가이드                  | `runbook/stage-6-reset.md`         |

> 필요에 따라 특정 Stage만 반복하거나, Stage 0부터 6까지 연속 실행하면 “PostgreSQL → Trino CTAS → Iceberg → Trino” 전체 데모가 완성된다.
