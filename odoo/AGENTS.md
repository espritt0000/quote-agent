# odoo/ 안내

Odoo 19 + PostgreSQL 17 Docker 설정과, DB를 처음 상태(샘플 데이터)로 되돌리는 스크립트입니다. 에이전트의 Odoo 호출 코드는 여기가 아니라 `agent/services/erp_client.py`에 있습니다.

## 맡은 일 (Purpose)

| 파일 | 하는 일 |
|---|---|
| `docker-compose.yml` | Odoo·PostgreSQL 컨테이너. 변수는 `--env-file ../.env`로 필요한 것만 넘긴다 |
| `reset.sh` | DB 삭제·재생성 → 모듈 설치 → `seed.py` 실행 → `.env`의 `ODOO_API_KEY`를 새 키로 바꿈 |
| `seed.py` | 회사·제품·재고·가격표·고객사 샘플 데이터 (`odoo shell` 안에서 실행, `env`가 미리 있음) |
| `check_seed.py` | seed 결과와 정답표 금액 대조 (만든 견적은 되돌린다) |
| `logo.png` | 회사 로고. `reset.sh`가 base64로 seed에 넘긴다 |

## 다른 폴더와의 연결 (Dependencies)

- 샘플 데이터의 원본은 [docs/requirements.md](../docs/requirements.md) 7장. 바꾸면 둘 다 고친다.
- 에이전트는 JSON-2 API(`127.0.0.1:8069`)로만 부른다. 이 폴더의 파일을 import하지 않는다.
- 테스트 메일 정답표(`data/emails/`)의 금액이 seed 가격에 기대고 있다.

## 자주 고치는 곳 (Common changes)

| 하고 싶은 것 | 고칠 곳 |
|---|---|
| 제품·재고·가격·할인율 | `seed.py` (+ 정의서 7장, 정답표 금액, `check_seed.py`) |
| 고객사 | `seed.py`의 고객 목록. 주소는 내 Gmail의 `+` 별칭만 |
| 컨테이너에 넘길 변수 | `docker-compose.yml`의 `${...}` |

## 확인 (Verify)

```bash
cd odoo && docker compose --env-file ../.env up -d
bash odoo/reset.sh          # Windows PowerShell은 Git Bash 경로로 실행
```

> **주의:** `reset.sh`는 DB를 지우고 API 키를 바꿉니다. 켜 둔 API 서버·대시보드는 다시 켜고, 승인 대기 thread는 예전 DB id를 들고 있으니 reset 전에 반려로 정리합니다. `docker compose down -v`는 DB 볼륨까지 지우므로 쓰지 않습니다.
