"""조회·검증 노드: Odoo에서 고객과 제품을 찾고, 견적할 품목과 회신에 넣을 안내를 정한다 (요구사항 F04, F05, F09).

- review_reasons: 하나라도 있으면 견적서를 만들지 않고, 회신은 사람 승인을 거친다.
- quote_items: 견적서에 넣을 (제품 id, 수량). 최소 주문 수량 미달 품목은 빼고 안내만 한다.
- lead_days: 주문 확정 후 품목 전체가 준비되기까지 걸리는 날 수(재고로 다 되면 0). 견적서 품목의 리드타임으로 넣으면
  Odoo가 고객이 수락한 날에 더해 출고·제조 일정을 잡는다. 한 번에 출고가 기본, 분할은 고객이 원할 때 담당자가.
- notices: 회신에 넣을 안내. 납기 계산처럼 숫자가 드는 판단은 여기서 코드가 하고, LLM은 문장만 쓴다.

AI가 뽑은 제품 코드와 수량은 믿지 않고 코드로 다시 확인한다 (프롬프트 인젝션 3단계).
"""
import logging
from datetime import date, timedelta

from agent.nodes.extract import KST
from agent.schemas import InquiryType
from agent.services.erp_client import find_customer, get_product

log = logging.getLogger(__name__)
STOCK_POLICY = "재고는 주문 확정 순서로 배정되어, 확정 시점의 재고에 따라 납기가 달라질 수 있음"
MIN_CONFIDENCE = 0.7  # 이보다 낮으면 사람 확인. 10일차 평가에서 오분류와 비교해 조정한다


def lookup(state):
    mail, extraction = state["mail"], state["extraction"]
    customer = find_customer(mail["from"])  # None이면 신규 고객 → 다음 노드(register)가 등록
    is_quote = InquiryType.QUOTE in extraction.types
    tells_delivery = is_quote or InquiryType.DELIVERY in extraction.types
    desired = _parse_date(extraction.desired_date)
    # extract와 같은 기준(한국 수신일). UiPath 입구는 UTC로 넘겨서, 한국 새벽 메일이 하루 전 날짜가 되던 것
    received = mail["date"].astimezone(KST).date()
    products, reasons, quote_items, notices, lead_days = {}, [], [], [], 0
    told_delivery = False
    some_in_stock = False  # 먼저 보낼 재고가 있어야 분할 납품을 안내한다

    for item in extraction.items:
        product = get_product(item.code) if item.code else None
        if product is None:
            if is_quote:  # 기술 문의만 있으면 답변 단계가 판단한다. 견적일 때만 필수 정보 누락
                reasons.append(f"Odoo에 없는 제품: {item.code or item.text}")
            continue
        products[item.code] = product
        if not product["sellable"]:
            if is_quote:
                reasons.append(f"단종품: {item.code}")  # 대체품 안내는 답변 노드가 문서에서 찾는다
        elif is_quote and (item.quantity is None or item.quantity <= 0):
            reasons.append(f"수량 누락 또는 잘못됨: {item.code} {item.quantity}")
            notices.append(f"{item.code}: 수량이 없어 견적서를 만들지 못함. 필요한 수량을 알려 주시면 견적서를 보내 드림")
        elif is_quote and item.quantity < product["min_order_qty"]:
            notices.append(f"{item.code} {item.quantity}개: 최소 주문 수량 {product['min_order_qty']}개보다 적어 "
                           f"이번 견적에서 제외. {product['min_order_qty']}개부터 주문 가능")
        else:
            if is_quote:
                quote_items.append((product["id"], item.quantity))
            if tells_delivery and item.quantity:
                notices.append(delivery_notice(product, item.quantity, received, desired))
                told_delivery = True
                lead_days = max(lead_days, production_days(product, item.quantity))
                some_in_stock |= product["available"] > 0
    if told_delivery:  # 견적은 재고를 잡아 두지 않는다. 다른 고객이 먼저 확정하면 납기가 늦어질 수 있음을 미리 알린다
        notices.append(STOCK_POLICY)
    if lead_days and some_in_stock:
        notices.append("전체 수량이 준비되면 한 번에 출고 (재고분을 먼저 받으시려면 말씀해 주시면 분할 납품 가능)")
    if is_quote and not extraction.items:
        reasons.append("견적 품목이 없음")
    if extraction.confidence < MIN_CONFIDENCE:
        reasons.append(f"분류 확신 낮음: {extraction.confidence}")

    log.info("조회·검증 → 고객 %s, 견적 품목 %s, 사람 확인 이유 %s, 안내 %s",
             customer and customer["name"], quote_items, reasons, notices)
    return {"customer": customer, "products": products, "review_reasons": reasons, "quote_items": quote_items,
            "lead_days": lead_days, "notices": notices}


def production_days(product, quantity):
    """생산이 필요하면 생산 기간(주말 포함 달력 날짜), 예상 재고로 다 되면 0."""
    # 예상 재고: 다른 고객에게 약속한 수량은 빠져 있다. 마이너스는 0
    # 견적 시점 재고 기준이다. 수락 전에 다른 주문이 재고를 가져가면 agent/recheck.py가 이 함수로 다시 계산해 담당자에게 알린다
    return 0 if max(product["available"], 0) >= quantity else product["lead_days"]


def delivery_notice(product, quantity, received, desired):
    """재고와 생산 기간으로 품목별 출고 가능일을 안내한다 (요구사항 6장 납기 판단)."""
    code, stock, days = product["code"], max(product["available"], 0), production_days(product, quantity)
    if not days:
        return f"{code} {quantity}개: 재고가 있어 주문 확정 후 바로 출고 가능"
    # 출고일은 고객이 주문을 확정한 날 기준이다. 예시 날짜는 메일 받은 날 확정했을 때
    ready = received + timedelta(days=days)
    when = f"주문 확정 후 {days}일 뒤 출고 가능({received} 확정 시 {ready})"
    if stock:
        text = f"{code} {quantity}개: 재고 {stock:.0f}개는 바로 출고 가능, 나머지 {quantity - stock:.0f}개는 생산이 필요해 {when}"
    else:
        text = f"{code} {quantity}개: 재고가 없어 생산이 필요해 {when}"
    if desired:
        text += f". 희망 납기 {desired}에 {'맞출 수 있음' if ready <= desired else '맞추기 어려움'}"
    return text


def _parse_date(text):
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:  # LLM이 뽑은 값이라 형식이 틀릴 수 있다. 틀리면 희망 납기 없이 안내한다
        return None


if __name__ == "__main__":
    # 검증 규칙 확인 (Odoo만 부르고 Gemini는 부르지 않는다). 실행: python -m agent.nodes.lookup
    import os
    from datetime import datetime

    from agent.schemas import Extraction, Item

    user, domain = (os.environ.get("CUSTOMER_GMAIL") or os.environ["GMAIL_ADDRESS"]).split("@")
    KNOWN = f"{user}+daehan@{domain}"  # seed의 기존 고객

    def run(types, items, discount=None, confidence=1.0, sender=KNOWN, desired=None,
            at=datetime(2026, 12, 1, 9, tzinfo=KST)):
        extraction = Extraction(types=types, company=None, contact_name=None, items=items, desired_date=desired,
                                questions=[], discount_request=discount, language="ko", confidence=confidence)
        return lookup({"mail": {"from": sender, "date": at}, "extraction": extraction})

    def reasons_for(*args, **kwargs):
        return run(*args, **kwargs)["review_reasons"]

    quote, tech, delivery = [InquiryType.QUOTE], [InquiryType.TECH], [InquiryType.DELIVERY]
    ts200 = lambda q: [Item(code="TS-200", text="TS-200", quantity=q)]  # noqa: E731
    assert reasons_for(quote, ts200(500)) == []
    assert "Odoo에 없는 제품" in reasons_for(quote, [Item(code="XX-999", text="XX-999", quantity=10)])[0]
    assert "수량" in reasons_for(quote, ts200(0))[0]
    assert "수량" in run(quote, ts200(None))["notices"][0]  # 수량을 알려 달라는 안내
    assert reasons_for(quote, []) == ["견적 품목이 없음"]
    assert reasons_for(tech, [Item(code=None, text="온도센서", quantity=None)]) == []  # 기술 문의는 통과
    assert reasons_for(quote, ts200(500), discount="5%") == []  # 할인 승인은 견적 노드가
    assert reasons_for(quote, [Item(code="TS-150", text="TS-150", quantity=100)]) == ["단종품: TS-150"]
    assert reasons_for(quote, ts200(500), sender="nobody@example.com") == []  # 신규 고객은 register가 등록
    assert "확신" in reasons_for(quote, ts200(500), confidence=0.5)[0]

    under = run(quote, ts200(50) + [Item(code="PS-100", text="PS-100", quantity=100)])
    assert len(under["quote_items"]) == 1 and "최소 주문 수량 100개" in under["notices"][0]  # 미달 품목만 뺀다
    assert run(tech, ts200(500))["notices"] == []  # 기술 문의만이면 납기 안내 없음
    assert run(delivery, ts200(10))["quote_items"] == []  # 납기만 물으면 견적서 없이 안내만

    # 납기 계산 (seed: TS-200 예상 재고 320, 생산 7일). Odoo 없이 확인
    p = {"code": "TS-200", "available": 320, "lead_days": 7}
    d1 = date(2026, 12, 1)
    assert delivery_notice(p, 300, d1, None) == "TS-200 300개: 재고가 있어 주문 확정 후 바로 출고 가능"
    assert delivery_notice(p, 500, d1, date(2026, 12, 7)) == (
        "TS-200 500개: 재고 320개는 바로 출고 가능, 나머지 180개는 생산이 필요해 주문 확정 후 7일 뒤 출고 가능"
        "(2026-12-01 확정 시 2026-12-08). 희망 납기 2026-12-07에 맞추기 어려움")
    assert delivery_notice({**p, "available": -50}, 10, d1, date(2026, 12, 8)).endswith(
        "재고가 없어 생산이 필요해 주문 확정 후 7일 뒤 출고 가능(2026-12-01 확정 시 2026-12-08). "
        "희망 납기 2026-12-08에 맞출 수 있음")  # 마이너스 재고는 0
    assert _parse_date("다음 주") is None

    # 리드타임: 전체가 준비되기까지 날 수. 분할 안내는 먼저 보낼 재고가 있을 때만 (Odoo 재고는 seed 기준)
    assert run(quote, ts200(300))["lead_days"] == 0  # 재고로 다 됨 → 바로 출고
    assert run(quote, ts200(300))["notices"][-1] == STOCK_POLICY  # 납기를 안내하면 재고 배정 원칙도
    part = run(quote, ts200(500))
    assert part["lead_days"] == 7 and "분할 납품" in part["notices"][-1]
    assert "분할 납품" in run(delivery, ts200(500))["notices"][-1]  # 납기만 물어도 분할을 제안한다 (F05)
    assert production_days({**p, "available": -50}, 10) == 7
    # UiPath는 UTC로 넘긴다: 11-30 23:00 UTC = 한국 12-01 08:00 → 기준일은 12-01
    from datetime import timezone
    dawn = run(quote, ts200(500), at=datetime(2026, 11, 30, 23, tzinfo=timezone.utc))
    assert "(2026-12-01 확정 시 2026-12-08)" in dawn["notices"][0], dawn["notices"]
    print("lookup 확인 통과")
