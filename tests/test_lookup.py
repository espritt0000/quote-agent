"""조회·검증 노드. Odoo는 seed 데이터(odoo/seed.py)를 흉내 낸 가짜로 바꾼다 (Odoo·Gemini 0회).

가짜 값이 seed와 달라지면 이 검사는 통과해도 실제와 어긋난다. seed를 고치면 PRODUCTS도 고친다.
실제 Odoo가 seed와 맞는지는 python -m agent.services.erp_client 가 확인한다.
"""
from datetime import date, datetime, timezone

import pytest

from agent.nodes import lookup as node
from agent.nodes.extract import KST
from agent.nodes.lookup import (STOCK_POLICY, _parse_date, delivery_notice, lookup, match_name, normalize_code,
                                production_days, same_company)
from agent.schemas import Extraction, InquiryType, Item

KNOWN = "buyer+daehan@example.com"  # seed의 기존 고객 대한물산
# seed: (코드, 이름, 단가, 재고, 생산 기간, 최소 주문 수량)
SEED = [("TS-100", "일반형 온도센서", 8000, 1200, 5, 50), ("TS-200", "산업용 온도센서", 12000, 320, 7, 100),
        ("TS-300", "고온용 온도센서", 25000, 80, 14, 20), ("PS-100", "저압 압력센서", 18000, 450, 7, 50),
        ("PS-200", "고압 방폭 압력센서", 45000, 0, 21, 10), ("HS-100", "온습도 센서", 15000, 600, 7, 50),
        ("GW-10", "IoT 게이트웨이", 120000, 35, 10, 1), ("CB-05", "전용 케이블 5m", 3000, 5000, 3, 100)]
PRODUCTS = {code: {"id": i, "code": code, "name": name, "price": price, "on_hand": qty, "available": qty,
                   "min_order_qty": min_qty, "lead_days": lead, "sellable": True}
            for i, (code, name, price, qty, lead, min_qty) in enumerate(SEED, 1)}
PRODUCTS["TS-150"] = {"id": 99, "code": "TS-150", "name": "구형 온도센서 (단종)", "price": 0, "on_hand": 0,
                      "available": 0, "min_order_qty": 0, "lead_days": None, "sellable": False}
DAEHAN = {"id": 1, "name": "대한물산", "email": KNOWN, "lang": "ko_KR", "pricelist": "Gold (KRW)", "payment_term": "월말 정산"}

QUOTE, TECH, DELIVERY = [InquiryType.QUOTE], [InquiryType.TECH], [InquiryType.DELIVERY]
CLAIM, ORDER_ISSUE, DISCOUNT = InquiryType.CLAIM, InquiryType.ORDER_ISSUE, InquiryType.DISCOUNT


@pytest.fixture(autouse=True)
def fake_odoo(monkeypatch):
    monkeypatch.setattr(node, "find_customer", lambda email: DAEHAN if email == KNOWN else None)
    monkeypatch.setattr(node, "get_product", PRODUCTS.get)
    monkeypatch.setattr(node, "product_names", lambda: {c: p["name"] for c, p in PRODUCTS.items() if p["sellable"]})


def run(types, items, discount=None, confidence=1.0, sender=KNOWN, desired=None,
        at=datetime(2026, 12, 1, 9, tzinfo=KST), company=None, split=False):
    extraction = Extraction(types=types, company=company, split_delivery=split, contact_name=None, items=items,
                            desired_date=desired, questions=[], discount_request=discount, language="ko",
                            confidence=confidence)
    return lookup({"mail": {"from": sender, "date": at}, "extraction": extraction})


def reasons_for(*args, **kwargs):
    return run(*args, **kwargs)["review_reasons"]


def ts200(q):
    return [Item(code="TS-200", text="TS-200", quantity=q)]


def ps100(q):
    return Item(code="PS-100", text="PS-100", quantity=q)


def test_basic_review_reasons():
    assert reasons_for(QUOTE, ts200(500)) == []
    assert "Odoo에 없는 제품" in reasons_for(QUOTE, [Item(code="XX-999", text="XX-999", quantity=10)])[0]
    assert "수량" in reasons_for(QUOTE, ts200(0))[0]
    assert reasons_for(QUOTE, []) == ["견적 품목이 없음"]
    assert reasons_for(TECH, [Item(code=None, text="온도센서", quantity=None)]) == []  # 기술 문의는 통과
    assert reasons_for(QUOTE, ts200(500), discount="5%") == []  # 할인 승인은 견적 노드가
    assert reasons_for(QUOTE, [Item(code="TS-150", text="TS-150", quantity=100)]) == ["단종품: TS-150"]
    assert reasons_for(QUOTE, ts200(500), sender="nobody@example.com") == []  # 신규 고객은 register가 등록
    assert "확신" in reasons_for(QUOTE, ts200(500), confidence=0.5)[0]


def test_customer_notices():
    # 낯선 메일 시험(11-26): 사람 확인 이유에는 고객 안내도 붙인다
    assert "확인되는 제품이 없음" in run(QUOTE, [Item(code="TS-500", text="TS-500", quantity=100)])["notices"][0]
    assert "주문 수량을 하나로" in run(QUOTE, ts200(None))["notices"][0]  # 재고 없음으로 읽히지 않게, 범위에도 맞게
    assert "가격 조정" in run(QUOTE, ts200(500), discount="15%")["notices"][-1]


def test_normalize_code():
    assert [normalize_code(c) for c in ("ts200", "TS 200", "ts-200", "GW-10")] == ["TS-200"] * 3 + ["GW-10"]
    assert len(run(QUOTE, [Item(code="ts200", text="ts200", quantity=150)])["quote_items"]) == 1


def test_claim_mixed_with_quote():
    mixed = run([CLAIM, InquiryType.QUOTE], [ps100(5), ps100(100)])
    assert mixed["quote_items"] == [] and "다른 문의(견적)" in mixed["review_reasons"][0]
    assert "함께 보내 주신 견적 건" in mixed["notices"][-1]
    assert not any("최소 주문" in n for n in mixed["notices"])  # 불량 5개를 주문 수량으로 보지 않는다
    mixed_discount = run([CLAIM, DISCOUNT], [ps100(5)], discount="10%")
    assert not any("할인" in n for n in mixed_discount["notices"])  # 금지어를 안내에 넣지 않는다
    assert any("가격 조정" in n for n in mixed_discount["notices"])
    assert run([CLAIM], [ps100(5)])["review_reasons"] == []  # 클레임만이면 자동 회신 그대로


def test_quote_number():
    assert run([CLAIM], [Item(code="S00012", text="S00012", quantity=5)])["review_reasons"] == []  # 클레임엔 번호 안내 안 함
    assert "S00012" in run(QUOTE, [Item(code="S-00012", text="S-00012", quantity=None)])["review_reasons"][0]
    ref = run(QUOTE, [Item(code="S00012", text="S00012", quantity=None)])
    assert "견적서 번호" in ref["review_reasons"][0] and "고객 포털" in ref["notices"][0]
    assert not any("제품" in r for r in ref["review_reasons"])  # 제품 코드로 찾지 않는다


def test_order_issue():
    # 12-04: 이미 주문한 건은 재고로 답하지 않고 사람에게. 견적이 섞여도 견적서를 자동으로 보내지 않는다
    late = run([ORDER_ISSUE, InquiryType.DELIVERY], ts200(50))
    assert late["review_reasons"] and not any("출고" in n for n in late["notices"])
    late_quote = run([ORDER_ISSUE, InquiryType.QUOTE], [ps100(100)])
    assert late_quote["quote_items"] == [] and "함께 보내 주신 견적 건" in late_quote["notices"][-1]
    assert reasons_for([], [], sender="nobody@example.com") == ["견적·문의와 관계없는 메일"]


def test_company_mismatch():
    # 11-27: 보낸 주소는 대한물산인데 메일에는 다른 회사 → 견적서 없이 사람에게
    assert "다름" in run(QUOTE, ts200(500), company="미래에너지")["review_reasons"][0]
    assert reasons_for(QUOTE, ts200(500), company="(주) 대한물산") == []  # 표기만 다르면 같은 회사
    assert same_company("Global Tech", "Global Tech Co.") and not same_company("대한물산", "미래에너지")


def test_match_name():
    # 12-07: 코드 대신 이름
    fake = {"TS-100": "일반형 온도센서", "TS-300": "고온용 온도센서", "HS-100": "온습도 센서", "GW-10": "IoT 게이트웨이"}
    assert match_name("고온용온도센서 10개", fake) == ["TS-300"]
    assert match_name("온도 센서", fake) == ["TS-100", "TS-300"]  # 여러 개 → 묻는다
    assert match_name("온습도센서", fake) == ["HS-100"]  # "온도센서"와 헷갈리지 않는다
    assert match_name("게이트웨이 3대", fake) == ["GW-10"] and match_name("온습도 센서 120 EA", fake) == ["HS-100"]
    assert match_name("iot gateway", fake) == [] and match_name("센", fake) == []


def test_lookup_by_name():
    by_name = run(QUOTE, [Item(code=None, text="산업용 온도센서", quantity=300)])
    assert by_name["review_reasons"] == [] and list(by_name["products"]) == ["TS-200"]
    many = run(QUOTE, [Item(code=None, text="압력센서", quantity=50)])
    assert "여러 제품" in many["review_reasons"][0] and "PS-100" in many["notices"][0] and "PS-200" in many["notices"][0]


def test_min_order_and_types():
    under = run(QUOTE, ts200(50) + [Item(code="PS-100", text="PS-100", quantity=100)])
    assert len(under["quote_items"]) == 1 and "최소 주문 수량 100개" in under["notices"][0]  # 미달 품목만 뺀다
    assert run(TECH, ts200(500))["notices"] == []  # 기술 문의만이면 납기 안내 없음
    assert run(DELIVERY, ts200(10))["quote_items"] == []  # 납기만 물으면 견적서 없이 안내만


P = {"code": "TS-200", "available": 320, "lead_days": 7}
D1 = date(2026, 12, 1)


def test_delivery_notice():
    assert delivery_notice(P, 300, D1, None) == "TS-200 300개: 재고가 있어 주문 확정 후 바로 출고 가능"
    assert delivery_notice(P, 500, D1, date(2026, 12, 7)) == (
        "TS-200 500개: 재고 320개는 바로 출고 가능, 나머지 180개는 생산이 필요해 주문 확정 후 7일 뒤 출고 가능"
        "(2026-12-01 확정 시 2026-12-08). 희망 납기 2026-12-07에 맞추기 어려움")
    assert delivery_notice({**P, "available": -50}, 10, D1, date(2026, 12, 8)).endswith(
        "재고가 없어 생산이 필요해 주문 확정 후 7일 뒤 출고 가능(2026-12-01 확정 시 2026-12-08). "
        "희망 납기 2026-12-08에 맞출 수 있음")  # 마이너스 재고는 0
    assert delivery_notice(P, 300, D1, date(2026, 11, 30)).endswith(
        "이미 지난 날짜라 맞출 수 없음. 필요한 날짜를 다시 알려 주시면 확인해 드림")
    assert "맞출 수 있음" not in delivery_notice({**P, "available": 0}, 10, D1, date(2026, 11, 30))  # 생산이 필요해도 지난 날짜
    assert production_days({**P, "available": -50}, 10) == 7
    assert _parse_date("다음 주") is None


def test_lead_days_and_split():
    # 리드타임: 전체가 준비되기까지 날 수. 분할 안내는 먼저 보낼 재고가 있을 때만
    assert run(QUOTE, ts200(300))["lead_days"] == 0  # 재고로 다 됨 → 바로 출고
    assert run(QUOTE, ts200(300))["notices"][-1] == STOCK_POLICY  # 납기를 안내하면 재고 배정 원칙도
    part = run(QUOTE, ts200(500))
    assert part["lead_days"] == 7 and "분할 납품" in part["notices"][-1]
    assert "분할 납품" in run(DELIVERY, ts200(500))["notices"][-1]  # 납기만 물어도 분할을 제안한다 (F05)
    assert "요청하신 대로 재고분은 먼저" in run(QUOTE, ts200(500), split=True)["notices"][-1]  # 이미 요청했으면 되묻지 않는다


def test_received_date_in_kst():
    # UiPath는 UTC로 넘긴다: 11-30 23:00 UTC = 한국 12-01 08:00 → 기준일은 12-01
    dawn = run(QUOTE, ts200(500), at=datetime(2026, 11, 30, 23, tzinfo=timezone.utc))
    assert "(2026-12-01 확정 시 2026-12-08)" in dawn["notices"][0]
