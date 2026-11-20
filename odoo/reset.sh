#!/usr/bin/env bash
# Odoo를 처음 상태로 되돌린다: DB 삭제·재생성 → 모듈 설치 → seed.py로 샘플 데이터 입력
# 사용법: odoo/ 폴더에서 `bash reset.sh` (평가 전에는 항상 실행)
set -euo pipefail
cd "$(dirname "$0")"

# 실행 중인 서버가 옛 DB 정보를 들고 있지 않게 잠시 멈춘다
docker compose stop odoo
trap 'docker compose start odoo' EXIT  # 중간에 실패해도 끝날 때 항상 다시 켠다

# 값은 컨테이너 안의 .env(env_file)에서 읽는다. 작은따옴표라 내 PC 셸은 값을 보지 않는다.
docker compose run --rm -T --entrypoint sh odoo -c '
  set -e
  printf "[options]\ndb_host = db\ndb_user = %s\ndb_password = %s\ndata_dir = /var/lib/odoo\n" \
    "$POSTGRES_USER" "$POSTGRES_PASSWORD" > /tmp/odoo.conf
  odoo db -c /tmp/odoo.conf init --force --country KR --language ko_KR \
    --password "$ODOO_PASSWORD" "$ODOO_DB"
  odoo module install -c /tmp/odoo.conf -d "$ODOO_DB" crm sale_management stock mrp
  odoo shell -c /tmp/odoo.conf -d "$ODOO_DB" --no-http
' < seed.py
