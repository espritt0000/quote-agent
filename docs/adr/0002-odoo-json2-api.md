# 0002. Odoo는 JSON-2 API로 부른다

- 상태: 확정 (2일차)

## 배경
Odoo 19의 외부 API는 XML-RPC, JSON-RPC, JSON-2 API(`POST /json/2/<모델>/<메서드>`)가 있습니다. 설치한 버전의 공식 문서를 확인하고 정했습니다.

## 결정
API 키를 쓰는 JSON-2 API만 씁니다. Odoo 호출은 `agent/services/erp_client.py` 한 파일에서만 합니다.

## 버린 대안
- XML-RPC·JSON-RPC: Odoo 19에서 deprecated이고 Odoo 22에서 제거 예정이라 버림.

## 결과
- 주소는 `127.0.0.1`로 씁니다. `localhost`는 IPv6부터 시도해 호출마다 2초씩 늦었습니다(11일차 측정, 건당 처리 25.8초 → 6.4초).
- `odoo/reset.sh`가 DB를 다시 만들 때마다 API 키가 바뀌므로, 켜 둔 API 서버·대시보드를 다시 켜야 합니다.
