#!/usr/bin/env bash
# Odoo를 처음 상태로 되돌린다: DB 삭제·재생성 → 모듈 설치 → seed.py로 샘플 데이터 입력
# 사용법: odoo/ 폴더에서 `bash reset.sh` (평가 전에는 항상 실행)
set -euo pipefail
cd "$(dirname "$0")"

# docker-compose.yml의 ${...}를 프로젝트 루트의 .env로 채운다 (컨테이너에는 필요한 변수만 넘긴다)
compose() { docker compose --env-file ../.env "$@"; }

# 컨테이너는 이 폴더를 못 보므로 로고 이미지를 글자(base64)로 바꿔 seed 맨 앞에 변수로 붙여 넘긴다.
# 맨 앞에서 바꿔 두면 logo.png가 없을 때 set -e로 DB를 지우기 전에 멈춘다 (아래 <( ) 안의 실패는 못 잡는다)
logo_b64=$(base64 -w0 logo.png)

# 실행 중인 서버가 옛 DB 정보를 들고 있지 않게 잠시 멈춘다
compose stop odoo
trap 'compose start odoo' EXIT  # 중간에 실패해도 끝날 때 항상 다시 켠다

key_file=$(mktemp)
# 값은 컨테이너 환경변수(docker-compose.yml의 environment)에서 읽는다. 작은따옴표라 내 PC 셸은 값을 보지 않는다.
# seed가 출력하는 ODOO_API_KEY 줄은 화면에 보이지 않게 key_file로만 보낸다.
compose run --rm -T --entrypoint sh odoo -c '
  set -e
  printf "[options]\ndb_host = db\ndb_user = %s\ndb_password = %s\ndata_dir = /var/lib/odoo\n" \
    "$POSTGRES_USER" "$POSTGRES_PASSWORD" > /tmp/odoo.conf
  odoo db -c /tmp/odoo.conf init --force --country KR --language ko_KR \
    --password "$ODOO_PASSWORD" "$ODOO_DB"
  odoo module install -c /tmp/odoo.conf -d "$ODOO_DB" crm sale_management stock mrp
  odoo shell -c /tmp/odoo.conf -d "$ODOO_DB" --no-http
' < <(printf 'LOGO_B64 = "%s"\n' "$logo_b64"; cat seed.py) | awk -v f="$key_file" '/^ODOO_API_KEY=/ {print > f; next} {print}'

# 새 API 키로 .env의 ODOO_API_KEY 줄을 바꾼다
if [ -s "$key_file" ]; then
  sed -i '/^ODOO_API_KEY=/d' ../.env
  [ -z "$(tail -c1 ../.env)" ] || echo >> ../.env  # 마지막 줄에 줄바꿈이 없으면 붙여 준다
  cat "$key_file" >> ../.env
  echo "[reset] .env의 ODOO_API_KEY를 새 키로 바꿨다"
  rm -f "$key_file"
else
  rm -f "$key_file"
  echo "[reset] API 키를 받지 못했다. .env에는 옛 DB의 키가 남아 있다" >&2
  exit 1
fi
