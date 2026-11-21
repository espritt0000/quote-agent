"""조회·검증 노드: Odoo에서 고객과 제품을 찾고, 사람 확인이 필요한 이유를 모은다 (요구사항 F04, F05).

사람 확인 이유가 하나라도 있으면 견적서를 만들지 않는다. 할인 요청처럼 견적은 만들고
승인만 받으면 되는 이유는 여기가 아니라 견적 노드(quote.py)가 판단한다.

AI가 뽑은 제품 코드와 수량은 믿지 않고 코드로 다시 확인한다 (프롬프트 인젝션 3단계).
"""
import logging

from agent.schemas import InquiryType
from agent.services.erp_client import find_customer, get_product

log = logging.getLogger(__name__)
MIN_CONFIDENCE = 0.7  # 이보다 낮으면 사람 확인. 10일차 평가에서 오분류와 비교해 조정한다


def lookup(state):
    mail, extraction = state["mail"], state["extraction"]
    customer = find_customer(mail["from"])  # None이면 신규 고객
    products, reasons = {}, []
    is_quote = InquiryType.QUOTE in extraction.types

    for item in extraction.items:
        product = get_product(item.code) if item.code else None
        if product is None:
            if is_quote:  # 기술 문의만 있으면 답변 단계가 판단한다. 견적일 때만 필수 정보 누락
                reasons.append(f"Odoo에 없는 제품: {item.code or item.text}")
            continue
        products[item.code] = product
        if is_quote and (item.quantity is None or item.quantity <= 0):
            reasons.append(f"수량 누락 또는 잘못됨: {item.code} {item.quantity}")
        if is_quote and not product["sellable"]:
            reasons.append(f"단종품: {item.code}")
        # 임시: 미달 품목을 빼고 안내하는 처리는 8일차. 그 전까지는 잘못된 견적서가 자동 발송되지 않게 멈춘다
        if is_quote and item.quantity and item.quantity < product["min_order_qty"]:
            reasons.append(f"최소 주문 수량 미달: {item.code} {item.quantity}개 (최소 {product['min_order_qty']}개)")
    if is_quote and not extraction.items:
        reasons.append("견적 품목이 없음")
    if is_quote and customer is None:  # 견적서에는 Odoo 고객이 필요하다. 리드 등록은 8일차
        reasons.append("신규 고객: Odoo에 없음")
    if extraction.confidence < MIN_CONFIDENCE:
        reasons.append(f"분류 확신 낮음: {extraction.confidence}")

    log.info("조회·검증 → 고객 %s, 제품 %s, 사람 확인 이유 %s",
             customer and customer["name"], list(products), reasons)
    return {"customer": customer, "products": products, "review_reasons": reasons}


if __name__ == "__main__":
    # 검증 규칙 확인 (Odoo만 부르고 Gemini는 부르지 않는다). 실행: python -m agent.nodes.lookup
    import os

    from agent.schemas import Extraction, Item

    user, domain = os.environ["GMAIL_ADDRESS"].split("@")
    KNOWN = f"{user}+daehan@{domain}"  # seed의 기존 고객

    def reasons_for(types, items, discount=None, confidence=1.0, sender=KNOWN):
        extraction = Extraction(types=types, company=None, contact_name=None, items=items, desired_date=None,
                                questions=[], discount_request=discount, language="ko", confidence=confidence)
        return lookup({"mail": {"from": sender}, "extraction": extraction})["review_reasons"]

    quote, tech = [InquiryType.QUOTE], [InquiryType.TECH]
    assert reasons_for(quote, [Item(code="TS-200", text="TS-200", quantity=500)]) == []
    assert "Odoo에 없는 제품" in reasons_for(quote, [Item(code="XX-999", text="XX-999", quantity=10)])[0]
    assert "수량" in reasons_for(quote, [Item(code="TS-200", text="TS-200", quantity=0)])[0]
    assert "수량" in reasons_for(quote, [Item(code="TS-200", text="TS-200", quantity=None)])[0]
    assert reasons_for(quote, []) == ["견적 품목이 없음"]
    assert reasons_for(tech, [Item(code=None, text="온도센서", quantity=None)]) == []  # 기술 문의는 통과
    assert reasons_for(quote, [Item(code="TS-200", text="TS-200", quantity=500)], discount="5%") == []  # 승인은 견적 노드가
    assert reasons_for(quote, [Item(code="TS-150", text="TS-150", quantity=100)]) == ["단종품: TS-150"]
    assert reasons_for(quote, [Item(code="TS-200", text="TS-200", quantity=50)]) == \
        ["최소 주문 수량 미달: TS-200 50개 (최소 100개)"]
    assert reasons_for(quote, [Item(code="TS-200", text="TS-200", quantity=500)],
                       sender="nobody@example.com") == ["신규 고객: Odoo에 없음"]
    assert reasons_for(tech, [Item(code="TS-150", text="TS-150", quantity=None)],
                       sender="nobody@example.com") == []  # 기술 문의만이면 단종품·신규 고객도 통과
    assert "확신" in reasons_for(quote, [Item(code="TS-200", text="TS-200", quantity=500)], confidence=0.5)[0]
    print("lookup 확인 통과")
