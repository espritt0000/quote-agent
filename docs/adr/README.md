# 결정 기록 (ADR)

"왜 이렇게 정했나"를 결정마다 한 파일로 남깁니다. 형식은 배경, 결정, 버린 대안, 결과입니다. 요약표는 루트 [AGENTS.md](../../AGENTS.md)의 "확정된 결정"에 있고, 여기는 그 이유를 풀어 쓴 곳입니다.

| 번호 | 결정 | 시기 |
|---|---|---|
| [0001](0001-odoo-calculates-prices.md) | 금액·할인·세금은 Odoo 가격표가 계산한다 | 1일차 |
| [0002](0002-odoo-json2-api.md) | Odoo는 JSON-2 API로 부른다 | 2일차 |
| [0003](0003-gmail-read-odoo-send.md) | 메일은 Gmail에서 읽기만, 회신은 Odoo가 보낸다 | 2일차 |
| [0004](0004-plus-alias-test-mail.md) | 고객 주소는 내 Gmail의 `+` 별칭, 테스트 메일은 IMAP으로 넣는다 | 2~3일차 |
| [0005](0005-human-approval-checkpointer.md) | 사람 승인은 `interrupt` + SQLite 체크포인터, 승인 노드는 따로 | 6일차 |
| [0006](0006-no-order-confirm.md) | 에이전트는 판매주문을 확정하지 않는다 | 6일차 |
| [0007](0007-no-reapproval.md) | 반려한 메일은 다시 승인하지 않는다 | 9일차 |
| [0008](0008-uipath-trigger-entry.md) | 메일 입구는 UiPath 이벤트 트리거 | 13일차 |
| [0009](0009-recheck-alert-only.md) | 납기 재확인은 알림까지만, 자동 취소 안 함 | 14일차 |

새 결정을 남길 때는 다음 번호로 파일을 만들고 이 표와 AGENTS.md 표에 한 줄씩 넣습니다.
