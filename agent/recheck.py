"""열린 견적의 납기 약속을 지금 재고로 다시 계산해, 못 지키게 되면 영업 채널에 알린다 (14일차 확장 과제).

견적은 재고를 잡아 두지 않는다. A에게 "바로 출고"로 견적을 보낸 뒤 B가 먼저 수락해 재고를 가져가면
A의 약속을 지킬 수 없다. A가 수락하기 전에 담당자가 알도록 API 서버가 5분마다 이 확인을 돌린다.
에이전트는 알림까지만 한다: 견적 취소·수정 견적·고객 연락은 담당자가 (고객이 늦은 납기로 살지는 물어봐야 안다).

실행(한 번, 자체 검사 후 실제 Odoo 견적 확인): python -m agent.recheck
"""
import logging
import time

from agent.nodes.lookup import production_days
from agent.services import discord_client
from agent.services.erp_client import get_product, open_quotes

log = logging.getLogger("recheck")
INTERVAL = 300  # 초. 납기 변경은 몇 분을 다투지 않는다. 열린 견적 수십 개 × Odoo 읽기라 부담도 적다


def late_text(quote, products):
    """지금 재고로 약속한 리드타임을 못 지키면 알림 문장, 지키면 None. products는 제품 코드 → get_product 결과."""
    promised = max(line["lead"] for line in quote["lines"])
    # 생산 기간이 없는 제품(BoM 없음, 단종품)은 건너뛴다. None과 비교하면 오류가 나 이번 회차 다른 견적까지 멈춘다
    known = [(line, products[line["code"]]) for line in quote["lines"]
             if products.get(line["code"]) and products[line["code"]]["lead_days"] is not None]
    late = [(line, product) for line, product in known if production_days(product, line["qty"]) > promised]
    if not late:
        return None
    days = max(production_days(product, line["qty"]) for line, product in late)
    detail = ", ".join(f"{line['code']} {line['qty']:.0f}개 중 재고 {max(product['available'], 0):.0f}개"
                       for line, product in late)
    before = "바로 출고" if not promised else f"{promised:.0f}일 뒤 출고"
    # 초안은 고객이 아직 못 봤다. 대시보드 승인 대기일 수도, 반려 뒤 담당자가 고쳐 보낼 것(F10)·실패·직접 만든 견적일 수도 있다.
    # 재확인은 Odoo만 보고 대시보드 기록(체크포인터)은 모르니 조건을 붙여 안내한다. Odoo에서 취소하라고 하면 승인이 남아 발송될 수 있다
    if quote["state"] == "draft":
        when, todo = "보내기 전", "아직 고객에게 보내지 않은 견적입니다. 대시보드 승인 대기에 있으면 반려하고, 고객에게 보낼 때는 리드타임을 고치세요"
    else:
        when, todo = "수락 전", "이전 견적을 먼저 취소하고, 고객에게 새 납기로 진행할지 확인하세요"
    return (f"📅 납기 변경 ({when}): {quote['customer']} | {quote['name']}\n"
            f"약속: {before} → 지금 재고로는 {days:.0f}일 뒤 출고 ({detail})\n"
            f"→ {todo}: {quote['url']}")


def check_quotes(alerted):
    """열린 견적을 모두 확인한다. alerted에 (견적 id, 약속)을 기억해 같은 문제를 다시 알리지 않는다.
    약속을 열쇠에 넣는 이유: 담당자가 리드타임을 고쳐 다시 보냈는데 또 못 지키게 되면 새 문제로 알린다."""
    quotes = open_quotes()
    products = {}  # 이번 회차에 읽은 제품. 열린 견적은 수백 개까지 쌓이지만 제품은 10종 안팎이라 한 번씩만 Odoo에 묻는다
    for quote in quotes:
        key = (quote["id"], max((line["lead"] for line in quote["lines"]), default=0))
        if not quote["lines"] or key in alerted:
            continue
        for line in quote["lines"]:
            if line["code"] not in products:
                products[line["code"]] = get_product(line["code"])
        text = late_text(quote, products)
        if text and discord_client.notify(text, "SALES"):  # 보내지 못했으면 기억하지 않는다 → 다음 회차에 다시
            alerted.add(key)
    log.info("견적 납기 재확인: 열린 견적 %d개, 알린 견적 누적 %d개", len(quotes), len(alerted))


def loop():
    """API 서버가 켜져 있는 동안 5분마다 돈다.
    shortcut: 알린 견적은 메모리에만 기억해 서버를 다시 켜면 아직 처리 안 된 견적을 한 번 더 알린다, 중복이 문제되면 Odoo 태그로.
    shortcut: 열린 견적만 본다. B와 A가 같은 5분 안에 모두 수락하면 A는 알리지 못한다, 놓친 일이 생기면 수락된 주문도 확인"""
    alerted = set()
    while True:
        try:
            check_quotes(alerted)
        except Exception:  # Odoo가 꺼져 있어도 서버는 계속 돈다. 다음 회차에 다시 확인
            log.exception("견적 납기 재확인 실패")
        time.sleep(INTERVAL)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="  %(name)s: %(message)s")
    ts200 = {"code": "TS-200", "available": 220, "lead_days": 7}
    quote = {"id": 1, "name": "S00001", "customer": "대한물산", "state": "sent", "url": "http://localhost:8069/odoo/sales/1", "lines": [{"code": "TS-200", "qty": 300.0, "lead": 0.0}]}
    text = late_text(quote, {"TS-200": ts200})
    assert text.startswith("📅 납기 변경 (수락 전): 대한물산 | S00001"), text
    assert "약속: 바로 출고 → 지금 재고로는 7일 뒤 출고 (TS-200 300개 중 재고 220개)" in text, text
    assert text.endswith("확인하세요: http://localhost:8069/odoo/sales/1"), text
    assert late_text(quote, {"TS-200": {**ts200, "available": 300}}) is None          # 재고로 다 됨
    seven = {**quote, "lines": [{**quote["lines"][0], "lead": 7.0}]}
    assert late_text(seven, {"TS-200": ts200}) is None                                 # 이미 생산 기간으로 약속함
    assert "재고 0개" in late_text(quote, {"TS-200": {**ts200, "available": -50}})     # 마이너스 재고는 0
    assert late_text(quote, {"TS-200": None}) is None                                  # Odoo에서 사라진 제품
    assert late_text(quote, {"TS-200": {**ts200, "lead_days": None}}) is None          # BoM 없는 제품 (단종품)
    draft = late_text({**quote, "state": "draft"}, {"TS-200": ts200})
    assert draft.startswith("📅 납기 변경 (보내기 전)") and "승인 대기에 있으면 반려" in draft and "취소" not in draft, draft

    from unittest.mock import patch
    alerted = set()
    with patch(f"{__name__}.open_quotes", return_value=[quote]), \
            patch(f"{__name__}.get_product", return_value=ts200), \
            patch.object(discord_client, "notify", return_value=True) as notify:
        check_quotes(alerted)
        check_quotes(alerted)
        assert notify.call_count == 1 and notify.call_args.args[1] == "SALES"         # 같은 견적은 한 번만
    other = {**quote, "id": 2, "name": "S00002"}
    with patch(f"{__name__}.open_quotes", return_value=[quote, other]), \
            patch(f"{__name__}.get_product", return_value=ts200) as get, \
            patch.object(discord_client, "notify", return_value=True) as notify:
        check_quotes(set())
        assert notify.call_count == 2 and get.call_count == 1                          # 같은 제품은 회차당 한 번만 읽는다
    with patch(f"{__name__}.open_quotes", return_value=[quote]), \
            patch(f"{__name__}.get_product", return_value=ts200), \
            patch.object(discord_client, "notify", return_value=False) as notify:
        failed = set()
        check_quotes(failed)
        assert failed == set()                                                         # 못 보냈으면 다음에 다시
    print("recheck 자체 검사 통과")
    check_quotes(set())  # 실제 Odoo 견적 (못 지키는 견적이 있으면 영업 채널에 알림)
