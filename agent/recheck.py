"""열린 견적의 납기 약속을 지금 재고로 다시 계산해, 못 지키게 되면 영업 채널에 알린다 (14일차 확장 과제).

견적은 재고를 잡아 두지 않는다. A에게 "바로 출고"로 견적을 보낸 뒤 B가 먼저 수락해 재고를 가져가면
A의 약속을 지킬 수 없다. A가 수락하기 전에 담당자가 알도록 API 서버가 5분마다 이 확인을 돌린다.
에이전트는 알림까지만 한다: 견적 취소·수정 견적·고객 연락은 담당자가 (고객이 늦은 납기로 살지는 물어봐야 안다).

실행(한 번, 실제 Odoo 견적 확인): python -m agent.recheck. 규칙 검사: python -m pytest tests/test_recheck.py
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
    # 실제 Odoo의 열린 견적을 한 번 확인한다 (못 지키는 견적이 있으면 영업 채널에 알림). 규칙 검사는 tests/test_recheck.py
    logging.basicConfig(level=logging.INFO, format="  %(name)s: %(message)s")
    check_quotes(set())
