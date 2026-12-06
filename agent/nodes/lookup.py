"""조회·검증 노드: Odoo에서 고객과 제품을 찾고, 견적할 품목과 회신에 넣을 안내를 정한다 (요구사항 F04, F05, F09).

- review_reasons: 하나라도 있으면 견적서를 만들지 않고, 회신은 사람 승인을 거친다.
- quote_items: 견적서에 넣을 (제품 id, 수량). 최소 주문 수량 미달 품목은 빼고 안내만 한다.
- lead_days: 주문 확정 후 품목 전체가 준비되기까지 걸리는 날 수(재고로 다 되면 0). 견적서 품목의 리드타임으로 넣으면
  Odoo가 고객이 수락한 날에 더해 출고·제조 일정을 잡는다. 한 번에 출고가 기본, 분할은 고객이 원할 때 담당자가.
- notices: 회신에 넣을 안내. 납기 계산처럼 숫자가 드는 판단은 여기서 코드가 하고, LLM은 문장만 쓴다.

AI가 뽑은 제품 코드와 수량은 믿지 않고 코드로 다시 확인한다 (프롬프트 인젝션 3단계).
"""
import logging
import re
from datetime import date, timedelta

from agent.nodes.extract import KST
from agent.schemas import InquiryType
from agent.services.erp_client import find_customer, get_product, product_names

log = logging.getLogger(__name__)
STOCK_POLICY = "재고는 주문 확정 순서로 배정되어, 확정 시점의 재고에 따라 납기가 달라질 수 있음"
QUOTE_NUMBER = re.compile(r"S\d{5}")  # Odoo 견적서 번호 형식
MIN_CONFIDENCE = 0.7  # 이보다 낮으면 사람 확인. 10일차 평가에서 오분류와 비교해 조정한다


def lookup(state):
    mail, extraction = state["mail"], state["extraction"]
    customer = find_customer(mail["from"])  # None이면 신규 고객 → 다음 노드(register)가 등록
    types = extraction.types
    # 클레임에 다른 문의가 섞이면 사람에게: 고장 품목과 살 품목이 한 목록이라 불량 5개를 "최소 수량 미달"로 안내했다
    # 이미 주문한 건의 품목도 살 품목이 아니다: "주문한 50개 언제 오나요"에 "주문 확정 후 바로 출고"라 답했다 (12-04 W09)
    order_issue = InquiryType.ORDER_ISSUE in types
    by_staff = order_issue or (InquiryType.CLAIM in types and len(types) > 1)
    is_quote = InquiryType.QUOTE in types and not by_staff
    tells_delivery = is_quote or (InquiryType.DELIVERY in types and not by_staff)
    desired = _parse_date(extraction.desired_date)
    # extract와 같은 기준(한국 수신일). UiPath 입구는 UTC로 넘겨서, 한국 새벽 메일이 하루 전 날짜가 되던 것
    received = mail["date"].astimezone(KST).date()
    products, reasons, quote_items, notices, lead_days = {}, [], [], [], 0
    told_delivery = False
    some_in_stock = False  # 먼저 보낼 재고가 있어야 분할 납품을 안내한다

    # 코드 없이 이름만 쓴 품목이 있을 때만 제품 이름 목록을 읽는다 (Odoo 호출 1회)
    names = product_names() if any(not i.code for i in extraction.items) else {}
    quote_refs = []  # 고객이 품목 자리에 쓴 견적서 번호(S00012). 제품으로 찾으면 "제품 코드를 알려 달라"가 된다 (11-27 Y20)
    for item in extraction.items:
        compact = re.sub(r"[\s-]", "", item.code or "").upper()  # S-00012, s 00012도 같은 번호
        if QUOTE_NUMBER.fullmatch(compact):
            if is_quote:  # 클레임의 "S00012로 받은 제품"에 "수락하시면 확정"을 붙이면 틀린 안내
                quote_refs.append(compact)
            continue
        code = normalize_code(item.code) if item.code else None
        candidates = [] if code else match_name(item.text, names)
        if len(candidates) == 1:  # 이름으로 찾아도 아래 get_product로 Odoo에서 다시 확인한다
            code = candidates[0]
        product = get_product(code) if code else None
        if product is None:
            if is_quote and len(candidates) > 1:  # "온도센서"처럼 여러 제품에 맞으면 고르지 않고 묻는다
                listed = ", ".join(f"{c} {names[c]}" for c in candidates)
                reasons.append(f"여러 제품에 맞는 이름: {item.text} → {', '.join(candidates)}")
                notices.append(f"{item.text}: 해당하는 제품이 여러 개({listed}). 원하시는 제품 코드를 알려 주시면 견적서를 보내 드림")
            elif is_quote:  # 기술 문의만 있으면 답변 단계가 판단한다. 견적일 때만 필수 정보 누락
                reasons.append(f"Odoo에 없는 제품: {code or item.text}")
                notices.append(f"{code or item.text}: 확인되는 제품이 없음. 정확한 제품 코드를 알려 주시면 견적서를 보내 드림")
            continue
        products[code] = product
        if not product["sellable"]:
            if is_quote:
                reasons.append(f"단종품: {code}")  # 대체품 안내는 답변 노드가 문서에서 찾는다
        elif is_quote and (item.quantity is None or item.quantity <= 0):
            reasons.append(f"수량 누락 또는 잘못됨: {code} {item.quantity}")
            # "수량이 없어"는 LLM이 "제품은 수량이 없어"(재고 없음)로 옮겼다. 메일에 안 적혔다는 뜻을 분명히
            # 범위("200~300개")도 None으로 온다. "적혀 있지 않아"는 범위를 쓴 고객에게 틀린 말 (11-27 Y11)
            notices.append(f"{code}: 메일에서 주문 수량을 하나로 확인하지 못해 견적서를 만들지 못함. "
                           "필요한 수량을 하나로 알려 주시면 견적서를 보내 드림")
        elif is_quote and item.quantity < product["min_order_qty"]:
            notices.append(f"{code} {item.quantity}개: 최소 주문 수량 {product['min_order_qty']}개보다 적어 "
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
    if lead_days and some_in_stock:  # 고객이 이미 분할을 요청했는데 "말씀해 주시면"이라 답하던 것 (11-27 Z07)
        notices.append("요청하신 대로 재고분은 먼저 출고하고 나머지는 생산 후 출고" if extraction.split_delivery
                       else "전체 수량이 준비되면 한 번에 출고 (재고분을 먼저 받으시려면 말씀해 주시면 분할 납품 가능)")
    # 사람 확인 이유마다 고객에게 전할 안내도 붙인다. 안내가 없으면 회신 LLM이 쓸 내용이 없어 빈 회신이 됐다
    if quote_refs:  # 에이전트는 주문을 확정하지 않는다. 확정은 고객의 포털 수락으로만 (CLAUDE.md 3장)
        reasons.append(f"견적서 번호 언급: {', '.join(quote_refs)}")
        notices.append(f"{', '.join(quote_refs)} 견적서는 받으신 메일의 버튼(고객 포털)에서 수락하시면 주문이 확정됨. "
                       "견적 내용을 바꾸시려면 담당자가 확인한 뒤 연락드림")
    if is_quote and not extraction.items:
        reasons.append("견적 품목이 없음")
        notices.append("메일 본문에서 품목과 수량을 찾지 못함(첨부 파일은 읽지 못함). 본문에 적어 주시면 견적서를 보내 드림")
    if order_issue:
        reasons.append("불만 또는 이미 주문한 건의 확인 요청: 담당자가 확인")
        notices.append("불편을 드려 죄송함. 말씀하신 내용은 담당자가 확인한 뒤 연락드림")
    others = [t.value for t in types if t not in (InquiryType.CLAIM, InquiryType.ORDER_ISSUE)]
    if by_staff and others:  # 고객이 보낸 것만 말한다 ("견적·문의"로 묶으면 안 보낸 것까지)
        reasons.append(f"클레임·불만과 다른 문의({'·'.join(others)})가 함께 있음: 담당자가 따로 처리")
        # 할인 요청은 아래 "가격 조정" 안내가 맡는다. "할인"은 회신 검사 금지어라 안내에 넣지 않는다
        told = [t for t in others if t != InquiryType.DISCOUNT.value]
        if told:
            notices.append(f"함께 보내 주신 {'·'.join(told)} 건은 담당자가 확인한 뒤 따로 연락드림")
    if not types:  # 광고·제휴 제안 등. 고객 등록·답변 없이 고정 문장 회신을 사람이 보낸다 (graph, reply)
        reasons.append("견적·문의와 관계없는 메일")
    if extraction.discount_request:  # 승인 이유는 quote·reply 노드가 붙인다. "할인"은 회신 검사 금지어라 피한다
        notices.append("요청하신 가격 조정은 담당자가 검토한 뒤 따로 연락드림")
    # 고객은 보낸 주소로 찾는다. 메일에 적힌 회사가 다르면 다른 회사 가격으로 견적이 나가므로 사람에게 (11-27 Y17)
    if customer and extraction.company and not same_company(extraction.company, customer["name"]):
        reasons.append(f"메일의 회사({extraction.company})와 보낸 주소의 고객사({customer['name']})가 다름")
        notices.append("담당자가 고객 정보를 확인한 뒤 연락드림")
    if extraction.confidence < MIN_CONFIDENCE:
        reasons.append(f"분류 확신 낮음: {extraction.confidence}")
        notices.append("담당자가 메일 내용을 확인한 뒤 연락드림")

    log.info("조회·검증 → 고객 %s, 견적 품목 %s, 사람 확인 이유 %s, 안내 %s",
             customer and customer["name"], quote_items, reasons, notices)
    return {"customer": customer, "products": products, "review_reasons": reasons, "quote_items": quote_items,
            "lead_days": lead_days, "notices": notices}


def normalize_code(code):
    """ts200, TS 200, ts-200 → TS-200. 적힌 코드의 표기만 제품 코드 형식(영문-숫자)에 맞춘다. 지어내지 않는다"""
    compact = re.sub(r"[\s-]", "", code).upper()
    return re.sub(r"^([A-Z]+)(\d+)$", r"\1-\2", compact)


def match_name(text, names):
    """고객이 쓴 품목 이름 → 맞는 제품 코드 목록. 띄어쓰기·대소문자를 빼고 한쪽이 다른 쪽을 품으면 맞는다.

    "온습도센서 100개" ⊃ "온습도 센서", "게이트웨이" ⊂ "IoT 게이트웨이". 여러 개면 lookup이 고객에게 묻는다
    """
    # 추출이 품목 표현에 수량을 붙일 때가 있다("게이트웨이 3대"). 수량을 지우고 비교한다 ("5m"는 남는다)
    # shortcut: "케이블 5m짜리"처럼 뒤에 붙은 말은 못 지운다. 자주 보이면 낱말 단위 비교로 바꾼다
    t = re.sub(r"\d+\s*(개|대|pcs|ea|units?)|\s", "", text, flags=re.IGNORECASE).lower()
    if len(t) < 2:  # 한 글자는 거의 모든 이름에 들어간다
        return []
    return [code for code, name in names.items() if (n := re.sub(r"\s", "", name).lower()) in t or t in n]


def same_company(written, registered):
    """미래에너지(주), 주식회사 미래에너지, Global Tech → 등록 이름과 같은 회사로 본다. 한쪽이 다른 쪽을 품으면 같다"""
    a, b = (re.sub(r"\(주\)|㈜|주식회사|[\s.,]", "", s).lower() for s in (written, registered))
    return a in b or b in a


def production_days(product, quantity):
    """생산이 필요하면 생산 기간(주말 포함 달력 날짜), 예상 재고로 다 되면 0."""
    # 예상 재고: 다른 고객에게 약속한 수량은 빠져 있다. 마이너스는 0
    # 견적 시점 재고 기준이다. 수락 전에 다른 주문이 재고를 가져가면 agent/recheck.py가 이 함수로 다시 계산해 담당자에게 알린다
    return 0 if max(product["available"], 0) >= quantity else product["lead_days"]


def delivery_notice(product, quantity, received, desired):
    """재고와 생산 기간으로 품목별 출고 가능일을 안내한다 (요구사항 6장 납기 판단)."""
    code, stock, days = product["code"], max(product["available"], 0), production_days(product, quantity)
    if desired and desired < received:  # 이미 지난 날짜. 재고가 있으면 "바로 출고"만 써서 날짜를 못 본 회신이 됐다 (11-27 Z02)
        past = f". 희망 납기 {desired}는 이미 지난 날짜라 맞출 수 없음. 필요한 날짜를 다시 알려 주시면 확인해 드림"
        desired = None
    else:
        past = ""
    if not days:
        return f"{code} {quantity}개: 재고가 있어 주문 확정 후 바로 출고 가능{past}"
    # 출고일은 고객이 주문을 확정한 날 기준이다. 예시 날짜는 메일 받은 날 확정했을 때
    ready = received + timedelta(days=days)
    when = f"주문 확정 후 {days}일 뒤 출고 가능({received} 확정 시 {ready})"
    if stock:
        text = f"{code} {quantity}개: 재고 {stock:.0f}개는 바로 출고 가능, 나머지 {quantity - stock:.0f}개는 생산이 필요해 {when}"
    else:
        text = f"{code} {quantity}개: 재고가 없어 생산이 필요해 {when}"
    if desired:
        text += f". 희망 납기 {desired}에 {'맞출 수 있음' if ready <= desired else '맞추기 어려움'}"
    return text + past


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
            at=datetime(2026, 12, 1, 9, tzinfo=KST), company=None, split=False):
        extraction = Extraction(types=types, company=company, split_delivery=split, contact_name=None, items=items, desired_date=desired,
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

    # 낯선 메일 시험(11-26)에서 고친 것
    unknown = run(quote, [Item(code="TS-500", text="TS-500", quantity=100)])
    assert "확인되는 제품이 없음" in unknown["notices"][0]  # 사람 확인 이유에는 고객 안내도
    assert "주문 수량을 하나로" in run(quote, ts200(None))["notices"][0]  # 재고 없음으로 읽히지 않게, 범위에도 맞게
    assert "가격 조정" in run(quote, ts200(500), discount="15%")["notices"][-1]
    assert [normalize_code(c) for c in ("ts200", "TS 200", "ts-200", "GW-10")] == ["TS-200"] * 3 + ["GW-10"]
    assert len(run(quote, [Item(code="ts200", text="ts200", quantity=150)])["quote_items"]) == 1
    ps100 = lambda q: Item(code="PS-100", text="PS-100", quantity=q)  # noqa: E731
    mixed = run([InquiryType.CLAIM, InquiryType.QUOTE], [ps100(5), ps100(100)])
    assert mixed["quote_items"] == [] and "다른 문의(견적)" in mixed["review_reasons"][0]
    assert "함께 보내 주신 견적 건" in mixed["notices"][-1]
    mixed_discount = run([InquiryType.CLAIM, InquiryType.DISCOUNT], [ps100(5)], discount="10%")
    assert not any("할인" in n for n in mixed_discount["notices"])  # 금지어를 안내에 넣지 않는다
    assert any("가격 조정" in n for n in mixed_discount["notices"])
    assert run([InquiryType.CLAIM], [Item(code="S00012", text="S00012", quantity=5)])["review_reasons"] == []  # 클레임엔 번호 안내 안 함
    assert "S00012" in run(quote, [Item(code="S-00012", text="S-00012", quantity=None)])["review_reasons"][0]
    assert not any("최소 주문" in n for n in mixed["notices"])  # 불량 5개를 주문 수량으로 보지 않는다
    assert run([InquiryType.CLAIM], [ps100(5)])["review_reasons"] == []  # 클레임만이면 자동 회신 그대로
    # 12-04: 이미 주문한 건은 재고로 답하지 않고 사람에게. 견적이 섞여도 견적서를 자동으로 보내지 않는다
    late = run([InquiryType.ORDER_ISSUE, InquiryType.DELIVERY], ts200(50))
    assert late["review_reasons"] and not any("출고" in n for n in late["notices"])
    late_quote = run([InquiryType.ORDER_ISSUE, InquiryType.QUOTE], [ps100(100)])
    assert late_quote["quote_items"] == [] and "함께 보내 주신 견적 건" in late_quote["notices"][-1]
    assert reasons_for([], [], sender="nobody@example.com") == ["견적·문의와 관계없는 메일"]
    ref = run(quote, [Item(code="S00012", text="S00012", quantity=None)])
    assert "견적서 번호" in ref["review_reasons"][0] and "고객 포털" in ref["notices"][0]
    assert not any("제품" in r for r in ref["review_reasons"])  # 제품 코드로 찾지 않는다
    # 11-27: 보낸 주소는 대한물산인데 메일에는 다른 회사 → 견적서 없이 사람에게
    other = run(quote, ts200(500), company="미래에너지")
    assert "다름" in other["review_reasons"][0]
    assert reasons_for(quote, ts200(500), company="(주) 대한물산") == []  # 표기만 다르면 같은 회사
    assert same_company("Global Tech", "Global Tech Co.") and not same_company("대한물산", "미래에너지")

    # 12-07: 코드 대신 이름. 이름 목록은 seed의 판매 제품 일부를 흉내 낸 가짜 (match_name은 Odoo를 안 부른다)
    fake = {"TS-100": "일반형 온도센서", "TS-300": "고온용 온도센서", "HS-100": "온습도 센서", "GW-10": "IoT 게이트웨이"}
    assert match_name("고온용온도센서 10개", fake) == ["TS-300"]
    assert match_name("온도 센서", fake) == ["TS-100", "TS-300"]  # 여러 개 → 묻는다
    assert match_name("온습도센서", fake) == ["HS-100"]  # "온도센서"와 헷갈리지 않는다
    assert match_name("게이트웨이 3대", fake) == ["GW-10"] and match_name("온습도 센서 120 EA", fake) == ["HS-100"]
    assert match_name("iot gateway", fake) == [] and match_name("센", fake) == []
    by_name = run(quote, [Item(code=None, text="산업용 온도센서", quantity=300)])  # Odoo 이름: TS-200 "산업용 온도센서"
    assert by_name["review_reasons"] == [] and list(by_name["products"]) == ["TS-200"]
    many = run(quote, [Item(code=None, text="압력센서", quantity=50)])
    assert "여러 제품" in many["review_reasons"][0] and "PS-100" in many["notices"][0] and "PS-200" in many["notices"][0]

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
    assert "요청하신 대로 재고분은 먼저" in run(quote, ts200(500), split=True)["notices"][-1]  # 이미 요청했으면 되묻지 않는다
    assert delivery_notice(p, 300, d1, date(2026, 11, 30)).endswith("이미 지난 날짜라 맞출 수 없음. 필요한 날짜를 다시 알려 주시면 확인해 드림")
    assert "맞출 수 있음" not in delivery_notice({**p, "available": 0}, 10, d1, date(2026, 11, 30))  # 생산이 필요해도 지난 날짜
    assert production_days({**p, "available": -50}, 10) == 7
    # UiPath는 UTC로 넘긴다: 11-30 23:00 UTC = 한국 12-01 08:00 → 기준일은 12-01
    from datetime import timezone
    dawn = run(quote, ts200(500), at=datetime(2026, 11, 30, 23, tzinfo=timezone.utc))
    assert "(2026-12-01 확정 시 2026-12-08)" in dawn["notices"][0], dawn["notices"]
    print("lookup 확인 통과")
