"""Odoo 호출은 이 파일에서만 한다 (AGENTS.md 코딩 규칙).

Odoo 19의 JSON-2 API(POST /json/2/<모델>/<메서드>)를 API 키로 호출한다.
XML-RPC/JSON-RPC는 Odoo 19에서 deprecated(Odoo 22에서 제거 예정)라 쓰지 않는다.
"""
import os
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

load_dotenv()


class OdooError(Exception):
    """Odoo가 오류를 돌려줬을 때. 메시지에 Odoo의 설명이 들어 있다."""


def call(model, method, **params):
    """Odoo 모델의 메서드 하나를 호출하고 결과를 그대로 돌려준다."""
    # 주소·키는 임포트할 때가 아니라 부를 때 읽는다: .env 없이도 이 파일을 임포트해 검사할 수 있게
    response = requests.post(
        f"{os.environ['ODOO_URL']}/json/2/{model}/{method}",
        json=params,
        headers={"Authorization": f"bearer {os.environ['ODOO_API_KEY']}", "X-Odoo-Database": os.environ["ODOO_DB"]},
        timeout=30,
    )
    if not response.ok:
        raise OdooError(f"{model}.{method} 실패 ({response.status_code}): {_error_message(response)}")
    return response.json()


def _error_message(response):
    """Odoo는 오류 이유를 JSON의 message에 담아 보낸다. 꺼지는 중이거나 프록시가 HTML 오류 페이지(502 등)를 주면
    JSON 읽기부터 실패해 "Odoo 502" 대신 엉뚱한 파싱 오류가 보였다 → JSON이 아니면 응답 글자 앞부분을 그대로"""
    try:
        return response.json().get("message")
    except ValueError:  # requests의 JSONDecodeError는 ValueError의 하위 클래스
        return response.text[:200].strip() or "(빈 응답)"


def find_customer(email):
    """메일 보낸 사람 주소로 고객사를 찾는다. 없으면 None(신규 고객)."""
    # =ilike는 대소문자를 무시하지만 SQL LIKE라 _·%가 와일드카드다(kim_a@가 kimxa@ 고객으로 잡힌다). 글자로 바꾼다
    pattern = email.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    found = call("res.partner", "search_read",
                 domain=[("email", "=ilike", pattern), ("is_company", "=", True)],
                 fields=["name", "email", "lang", "property_product_pricelist", "property_payment_term_id"],
                 limit=2, context={"lang": "ko_KR"})  # 결제 조건 이름은 번역 필드라 한국어로 읽는다 ("선결제")
    if len(found) > 1:  # 누구인지 확정할 수 없다. 신규로 보고 또 만들면 중복만 늘어난다 → 사람이 정리
        raise OdooError(f"같은 메일 주소의 고객사가 {len(found)}곳이다: {email}")
    if not found:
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
                         "x_min_order_qty", "sale_ok", "bom_ids"])
    if not found:
        return None
    p = found[0]
    lead_days = None
    if p["bom_ids"]:  # 생산 기간은 BoM에 있다. 단종품은 BoM이 없다.
        lead_days = call("mrp.bom", "read", ids=p["bom_ids"][:1], fields=["produce_delay"])[0]["produce_delay"]
    return {
        "id": p["id"],
        "code": code,
        "name": p["name"],
        "price": p["list_price"],
        "on_hand": p["qty_available"],          # 창고에 실제로 있는 수량
        "available": p["virtual_available"],    # 다른 고객에게 약속한 수량을 뺀 예상 재고 (납기 판단 기준)
        "min_order_qty": p["x_min_order_qty"],
        "lead_days": lead_days,
        "sellable": p["sale_ok"],               # 단종품은 False
    }


def product_names():
    """판매 중인 제품의 {코드: 이름}. 고객이 코드 대신 이름("온습도센서")을 쓸 때 lookup이 맞춰 본다."""
    # shortcut: 판매 중인 제품만(단종품 TS-150은 이름으로 못 찾고 코드로만). 이름은 한국어뿐이라 영어 이름도 못 찾는다
    found = call("product.product", "search_read", domain=[("default_code", "!=", False), ("sale_ok", "=", True)],
                 fields=["default_code", "name"], context={"lang": "ko_KR"})
    return {p["default_code"]: p["name"] for p in found}


def open_quotes():
    """고객이 아직 수락·거절하지 않은 견적(초안·보냄, 유효기간 안). 납기 재확인(agent/recheck.py)이 쓴다.

    초안도 넣는다: 승인 대기 중에 재고가 줄면 담당자가 승인 전에 알아야 한다.
    만료된 견적은 뺀다: 포털에서 수락할 수 없다 (sale_order.py _has_to_be_signed).
    """
    # Odoo와 같은 날짜로 만료를 본다: Odoo는 시작할 때 TZ를 UTC로 고정하고(_monkeypatches/__init__.py)
    # fields.Date.today()로 만료를 판단한다. 한국 날짜를 쓰면 마지막 날 9시간 동안 수락 가능한 견적을 뺀다
    today = datetime.now(timezone.utc).date().isoformat()
    orders = call("sale.order", "search_read", fields=["name", "state", "partner_id", "order_line"],
                  domain=[("state", "in", ["draft", "sent"]), "|", ("validity_date", "=", False),
                          ("validity_date", ">=", today)])
    line_ids = [i for o in orders for i in o["order_line"]]
    lines = call("sale.order.line", "read", ids=line_ids, fields=["product_id", "product_uom_qty", "customer_lead"])
    product_ids = list({l["product_id"][0] for l in lines if l["product_id"]})
    codes = {p["id"]: p["default_code"] for p in call("product.product", "read", ids=product_ids, fields=["default_code"])}
    by_id = {l["id"]: l for l in lines}
    # 담당자가 알림에서 바로 여는 견적 화면 주소. 브라우저 로그인 주소(web.base.url, localhost)를 쓴다:
    # .env의 127.0.0.1로 열면 로그인이 다시 필요하다. "sales"는 견적 화면의 주소 이름(sale_order_views.xml)
    base_url = call("ir.config_parameter", "get_param", key="web.base.url")
    return [{"id": o["id"], "name": o["name"], "state": o["state"], "customer": o["partner_id"][1], "url": f"{base_url}/odoo/sales/{o['id']}",
             "lines": [{"code": codes[l["product_id"][0]], "qty": l["product_uom_qty"], "lead": l["customer_lead"]}
                       for l in map(by_id.get, o["order_line"]) if l["product_id"] and codes[l["product_id"][0]]]}
            for o in orders]


def register_customer(name, email, lang):
    """신규 고객사를 만들고 CRM 리드를 남긴다 (요구사항 F04). 가격표는 Odoo가 "일반"을 자동으로 준다.

    결제 조건은 선결제(Odoo 기본 "즉시 결제"의 이름을 seed가 바꾼 것)로 정한다.
    """
    prepay_id = call("ir.model.data", "search_read", fields=["res_id"],
                     domain=[("module", "=", "account"), ("name", "=", "account_payment_term_immediate")])[0]["res_id"]
    partner_id = call("res.partner", "create", vals_list=[{
        "name": name, "email": email, "is_company": True, "lang": lang, "property_payment_term_id": prepay_id,
    }])[0]
    call("crm.lead", "create", vals_list=[{"name": f"{name} 신규 문의", "type": "lead", "partner_id": partner_id}])
    return partner_id


def create_quote(customer_id, lines, lead_days=0, split=False):
    """견적서 초안(sale.order, 상태 draft)을 만든다. lines는 [(제품 id, 수량)].

    단가·할인·세금은 넣지 않는다. Odoo가 고객의 가격표로 계산한다 (AGENTS.md 확정된 결정).
    lead_days는 모든 품목의 리드타임(customer_lead). Odoo는 출고 마감을 "주문일 + 리드타임"으로 잡고, 주문일은
    고객이 수락할 때 수락 시각으로 바뀐다 (sale_order_line.py의 _expected_date, sale_order.py의
    _prepare_confirmation_values). 0이면 수락 순간이 마감이 되어 제조 주문이 지난 날짜에 시작된다.
    배송 정책: 한 번에 출고("one", 모두 준비되면)가 기본. 고객이 분할을 요청하면 "direct"(준비되는 대로) —
    sale_stock/models/sale_order.py의 picking_policy 선택지.
    """
    quote_id = call("sale.order", "create", vals_list=[{
        "partner_id": customer_id,
        "picking_policy": "direct" if split else "one",
        "order_line": [(0, 0, {"product_id": pid, "product_uom_qty": qty, "customer_lead": lead_days})
                       for pid, qty in lines],
    }])[0]
    q = call("sale.order", "read", ids=[quote_id], fields=["name", "amount_untaxed", "amount_tax", "amount_total"])[0]
    return {"id": quote_id, "name": q["name"], "untaxed": q["amount_untaxed"],
            "tax": q["amount_tax"], "total": q["amount_total"]}


def send_quote(quote_id, subject, body_html):
    """견적서를 고객에게 메일로 보낸다. 화면의 '보내기' 버튼과 같은 경로(action_quotation_send)를 따른다.

    견적서 PDF와 포털 링크는 Odoo 견적 템플릿과 메일 레이아웃이 붙이고, 제목과 본문만 우리가 넣는다.
    mark_so_as_sent로 상태가 draft → sent(보냄)가 된다. Confirm(판매주문 전환)은 하지 않는다.
    """
    template_id = call("ir.model.data", "search_read", fields=["res_id"],
                       domain=[("module", "=", "sale"), ("name", "=", "email_template_edi_sale")])[0]["res_id"]
    _compose_and_send("sale.order", quote_id, {"subject": subject, "body": body_html}, {
        "default_email_layout_xmlid": "mail.mail_notification_layout_with_responsible_signature",
        "default_template_id": template_id, "mark_so_as_sent": True})


def send_mail(customer_id, subject, body_html):
    """견적서 없이 고객에게 메일만 보낸다 (기술 답변, 수량 확인 요청 등). 보낸 메일은 고객 연락처 기록에 남는다."""
    _compose_and_send("res.partner", customer_id, {"subject": subject, "body": body_html, "partner_ids": [customer_id]}, {})


def _compose_and_send(model, res_id, values, context):
    """Odoo 메일 작성 창을 만들고 보낸다. 화면에서 '보내기'를 누르는 것과 같다."""
    context = {"default_model": model, "default_res_ids": [res_id], "default_composition_mode": "comment",
               "force_email": True, **context}
    composer = call("mail.compose.message", "create", vals_list=[values], context=context)
    call("mail.compose.message", "action_send_mail", ids=composer, context=context)


def record_opportunity(quote, customer_id):
    """CRM에 영업 기회를 만들고 견적서에 연결한다. 예상 매출은 Odoo가 계산한 공급가.

    견적서에 이미 연결된 영업 기회가 있으면 새로 만들지 않고 그것을 돌려준다.
    send 노드는 CRM을 먼저 기록한 뒤 발송한다. 발송이 실패해 다시 시도하면 영업 기회가 하나 더 생기던 것을 막는다
    (여러 번 실행해도 결과가 같게. register 노드의 "먼저 찾고 없으면 만든다"와 같은 방식).
    """
    linked = call("sale.order", "read", ids=[quote["id"]], fields=["opportunity_id"])[0]["opportunity_id"]
    if linked:  # [id, 표시 이름]. 없으면 False
        return linked[0]
    lead_id = call("crm.lead", "create", vals_list=[{
        "name": f"{quote['name']} 견적", "type": "opportunity",
        "partner_id": customer_id, "expected_revenue": quote["untaxed"],
    }])[0]
    call("sale.order", "write", ids=[quote["id"]], vals={"opportunity_id": lead_id})
    return lead_id


if __name__ == "__main__":
    # 연결 확인: seed 데이터(요구사항 7장)와 맞는지 본다. 실행: python -m agent.services.erp_client
    gmail_user, gmail_domain = (os.environ.get("CUSTOMER_GMAIL") or os.environ["GMAIL_ADDRESS"]).split("@")
    daehan = find_customer(f"{gmail_user}+daehan@{gmail_domain}")
    print("대한물산:", {k: v for k, v in daehan.items() if k != "email"})
    assert daehan["pricelist"] == "Gold (KRW)" and daehan["payment_term"] == "월말 정산"
    assert find_customer(f"{gmail_user}+greenfarm@{gmail_domain}") is None  # 그린팜은 신규 고객
    assert find_customer(f"{gmail_user}+DAEHAN@{gmail_domain}")["id"] == daehan["id"]  # 대소문자는 무시
    assert find_customer(f"{gmail_user}+_aehan@{gmail_domain}") is None  # _·%는 와일드카드가 아니다
    assert find_customer(f"%+daehan@{gmail_domain}") is None

    ts200 = get_product("TS-200")
    print("TS-200:", ts200)
    assert (ts200["price"], ts200["available"], ts200["lead_days"], ts200["min_order_qty"]) == (12000, 320, 7, 100)
    assert get_product("TS-150")["sellable"] is False  # 단종품
    assert get_product("XX-999") is None
    names = product_names()
    assert names["HS-100"] == "온습도 센서" and "TS-150" not in names  # 단종품은 빠진다
    # 읽기만 확인한다. 쓰기(create_quote, record_opportunity, send_quote)는 DB에 기록이 남거나 메일이 나가서
    # 그래프 실행으로 확인하고, 가격표 계산은 odoo/check_seed.py가 확인한다(시험 견적은 되돌림)
    print("erp_client 확인 통과")
