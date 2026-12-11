"""납기 재확인 (Odoo·Discord 0회, 가짜 함수)."""
from unittest.mock import patch

from agent import recheck
from agent.recheck import check_quotes, late_text

TS200 = {"code": "TS-200", "available": 220, "lead_days": 7}
QUOTE = {"id": 1, "name": "S00001", "customer": "대한물산", "state": "sent", "url": "http://localhost:8069/odoo/sales/1",
         "lines": [{"code": "TS-200", "qty": 300.0, "lead": 0.0}]}


def test_late_text():
    text = late_text(QUOTE, {"TS-200": TS200})
    assert text.startswith("📅 납기 변경 (수락 전): 대한물산 | S00001")
    assert "약속: 바로 출고 → 지금 재고로는 7일 뒤 출고 (TS-200 300개 중 재고 220개)" in text
    assert text.endswith("확인하세요: http://localhost:8069/odoo/sales/1")
    assert late_text(QUOTE, {"TS-200": {**TS200, "available": 300}}) is None  # 재고로 다 됨
    seven = {**QUOTE, "lines": [{**QUOTE["lines"][0], "lead": 7.0}]}
    assert late_text(seven, {"TS-200": TS200}) is None  # 이미 생산 기간으로 약속함
    assert "재고 0개" in late_text(QUOTE, {"TS-200": {**TS200, "available": -50}})  # 마이너스 재고는 0
    assert late_text(QUOTE, {"TS-200": None}) is None  # Odoo에서 사라진 제품
    assert late_text(QUOTE, {"TS-200": {**TS200, "lead_days": None}}) is None  # BoM 없는 제품 (단종품)
    draft = late_text({**QUOTE, "state": "draft"}, {"TS-200": TS200})
    assert draft.startswith("📅 납기 변경 (보내기 전)") and "승인 대기에 있으면 반려" in draft and "취소" not in draft


def run(quotes, alerted, sent=True):
    with patch.object(recheck, "open_quotes", return_value=quotes), \
            patch.object(recheck, "get_product", return_value=TS200) as get, \
            patch.object(recheck.discord_client, "notify", return_value=sent) as notify:
        check_quotes(alerted)
    return get, notify


def test_alert_once():
    alerted = set()
    run([QUOTE], alerted)
    _, notify = run([QUOTE], alerted)
    assert notify.call_count == 0 and len(alerted) == 1  # 같은 견적은 한 번만


def test_product_read_once_per_round():
    get, notify = run([QUOTE, {**QUOTE, "id": 2, "name": "S00002"}], set())
    assert notify.call_count == 2 and get.call_count == 1  # 같은 제품은 회차당 한 번만 읽는다
    assert notify.call_args.args[1] == "SALES"


def test_retry_when_not_sent():
    failed = set()
    run([QUOTE], failed, sent=False)
    assert failed == set()  # 못 보냈으면 다음에 다시
