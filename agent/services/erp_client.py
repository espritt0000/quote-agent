"""Odoo 호출은 이 파일에서만 한다 (CLAUDE.md 6장).

Odoo 19의 JSON-2 API(POST /json/2/<모델>/<메서드>)를 API 키로 호출한다.
XML-RPC/JSON-RPC는 Odoo 19에서 deprecated(Odoo 22에서 제거 예정)라 쓰지 않는다.
"""
import os

import requests
from dotenv import load_dotenv

load_dotenv()
ODOO_URL = os.environ["ODOO_URL"]
ODOO_DB = os.environ["ODOO_DB"]
ODOO_API_KEY = os.environ["ODOO_API_KEY"]


class OdooError(Exception):
    """Odoo가 오류를 돌려줬을 때. 메시지에 Odoo의 설명이 들어 있다."""


def call(model, method, **params):
    """Odoo 모델의 메서드 하나를 호출하고 결과를 그대로 돌려준다."""
    response = requests.post(
        f"{ODOO_URL}/json/2/{model}/{method}",
        json=params,
        headers={"Authorization": f"bearer {ODOO_API_KEY}", "X-Odoo-Database": ODOO_DB},
        timeout=30,
    )
    if not response.ok:  # Odoo는 오류 이유를 JSON의 message에 담아 보낸다
        raise OdooError(f"{model}.{method} 실패 ({response.status_code}): {response.json().get('message')}")
    return response.json()


def find_customer(email):
    """메일 보낸 사람 주소로 고객사를 찾는다. 없으면 None(신규 고객)."""
    found = call("res.partner", "search_read",
                 domain=[("email", "=ilike", email), ("is_company", "=", True)],
                 fields=["name", "email", "lang", "property_product_pricelist", "property_payment_term_id"],
                 limit=2)
    if len(found) != 1:  # 0명이면 신규 고객, 2명 이상이면 누구인지 확정할 수 없다
        return None
    c = found[0]
    return {
        "id": c["id"],
        "name": c["name"],
        "email": c["email"],
        "lang": c["lang"],
        "pricelist": c["property_product_pricelist"][1],         # [id, 표시 이름] 중 이름. 예: "Gold (KRW)"
        "payment_term": (c["property_payment_term_id"] or [0, None])[1],
    }


def get_product(code):
    """제품 코드(TS-200 등)로 단가, 재고, 최소 주문 수량, 생산 기간을 조회한다. 없으면 None."""
    found = call("product.product", "search_read",
                 domain=[("default_code", "=", code)],
                 fields=["name", "list_price", "qty_available", "virtual_available",
                         "x_min_order_qty", "sale_ok", "bom_ids"],
                 context={"active_test": False})  # 단종품도 찾는다
    if not found:
        return None
    p = found[0]
    lead_days = None
    if p["bom_ids"]:  # 생산 기간은 BoM에 있다. 단종품은 BoM이 없다.
        lead_days = call("mrp.bom", "read", ids=p["bom_ids"][:1], fields=["produce_delay"])[0]["produce_delay"]
    return {
        "code": code,
        "name": p["name"],
        "price": p["list_price"],
        "on_hand": p["qty_available"],          # 창고에 실제로 있는 수량
        "available": p["virtual_available"],    # 다른 고객에게 약속한 수량을 뺀 예상 재고 (납기 판단 기준)
        "min_order_qty": p["x_min_order_qty"],
        "lead_days": lead_days,
        "sellable": p["sale_ok"],               # 단종품은 False
    }


if __name__ == "__main__":
    # 연결 확인: seed 데이터(요구사항 7장)와 맞는지 본다. 실행: python -m agent.services.erp_client
    gmail_user, gmail_domain = os.environ["GMAIL_ADDRESS"].split("@")
    daehan = find_customer(f"{gmail_user}+daehan@{gmail_domain}")
    print("대한물산:", {k: v for k, v in daehan.items() if k != "email"})
    assert daehan["pricelist"] == "Gold (KRW)" and daehan["payment_term"] == "월말 정산"
    assert find_customer(f"{gmail_user}+greenfarm@{gmail_domain}") is None  # 그린팜은 신규 고객

    ts200 = get_product("TS-200")
    print("TS-200:", ts200)
    assert (ts200["price"], ts200["available"], ts200["lead_days"], ts200["min_order_qty"]) == (12000, 320, 7, 100)
    assert get_product("TS-150")["sellable"] is False  # 단종품
    assert get_product("XX-999") is None
    print("erp_client 확인 통과")
