# Odoo 샘플 데이터 (docs/requirements.md 7장). reset.sh가 `odoo shell`에 넣어 실행한다.
# odoo shell 안에서는 `env`가 미리 준비돼 있어 Odoo 모델을 바로 쓸 수 있다.
import os

# 7.4 회사 설정: 국가(KR)와 한국어는 reset.sh의 db init에서 이미 정했다
company = env.company
company.name = "세움테크"
company.logo = LOGO_B64  # odoo/logo.png. reset.sh가 seed 앞에 붙여 넘긴다. 로그인 화면·견적서 PDF의 "Your logo" 자리
company.account_price_include = "tax_excluded"  # 한국 회계 설정 기본값은 부가세 포함. 7장 단가는 부가세 별도다.
env["res.lang"]._activate_lang("en_US")  # Global Tech Co.용 영어

env.cr.commit()
print(f"[seed] 회사: {company.name}, 국가 {company.country_id.code}, 통화 {company.currency_id.name}")

# 가격표 기능과 견적서 줄의 할인율 표시를 켠다
env["res.config.settings"].create({
    "group_product_pricelist": True,
    "group_discount_per_so_line": True,
}).execute()


# 6장 할인표: {수량 이상: 할인율%}. 할인은 견적서 한 줄의 수량 기준이다.
def make_pricelist(pricelist, discounts):
    pricelist.write({
        "currency_id": company.currency_id.id,
        "item_ids": [(5, 0, 0)] + [  # 기존 규칙을 지우고 새로 넣는다
            (0, 0, {"applied_on": "3_global", "compute_price": "percentage",
                    "min_quantity": qty, "percent_price": pct})
            for qty, pct in discounts.items()
        ],
    })
    return pricelist


# 신규 고객은 순서(sequence)가 가장 앞인 가격표를 자동으로 받는다 → "일반"을 맨 앞에 둔다.
# 가격표 기능을 켤 때 Odoo가 만든 기본 가격표가 있으면 그것을 쓴다.
Pricelist = env["product.pricelist"]
general = Pricelist.search([("company_id", "in", [company.id, False])], limit=1) or Pricelist.create({"name": "일반"})
general.write({"name": "일반", "sequence": 1})
make_pricelist(general, {1000: 3})
silver = make_pricelist(Pricelist.create({"name": "Silver", "sequence": 10}), {300: 5, 1000: 8})
gold = make_pricelist(Pricelist.create({"name": "Gold", "sequence": 20}), {300: 8, 1000: 12})

# 결제 조건: 기존 고객은 월말 정산, 신규 고객은 선결제(Odoo 기본 "즉시 결제")
month_end = env["account.payment.term"].create({
    "name": "월말 정산",
    "line_ids": [(0, 0, {"value": "percent", "value_amount": 100,
                         "delay_type": "days_after_end_of_month", "nb_days": 0})],
})
env.ref("account.account_payment_term_immediate").name = "선결제"

# 7.3 고객사. 이메일은 고객용 시험 Gmail(CUSTOMER_GMAIL, 없으면 내 Gmail)의 + 별칭이라 회신이 내 시험 계정으로만 간다.
# 그린팜은 신규 고객 시나리오(E18)라 넣지 않는다.
gmail_user, gmail_domain = (os.environ.get("CUSTOMER_GMAIL") or os.environ["GMAIL_ADDRESS"]).split("@")
customers = [
    ("대한물산", "daehan", gold, "ko_KR"),
    ("미래에너지", "mirae", gold, "ko_KR"),
    ("한성정밀", "hansung", silver, "ko_KR"),
    ("동방식품", "dongbang", general, "ko_KR"),
    ("Global Tech Co.", "globaltech", silver, "en_US"),
]
for name, alias, pricelist, lang in customers:
    env["res.partner"].create({
        "name": name,
        "is_company": True,
        "email": f"{gmail_user}+{alias}@{gmail_domain}",
        "lang": lang,
        "property_product_pricelist": pricelist.id,
        "property_payment_term_id": month_end.id,
    })

env.cr.commit()
print(f"[seed] 가격표 {len(general | silver | gold)}개, 고객 {len(customers)}곳")

# 최소 주문 수량은 Odoo 표준 필드가 없어 사용자 정의 필드(x_ 접두사)로 만든다
env["ir.model.fields"].create({
    "model_id": env.ref("product.model_product_template").id,
    "name": "x_min_order_qty",
    "field_description": "최소 주문 수량",
    "ttype": "integer",
})

# 재고가 부족하면 제조 지시서가 생기도록 주문 생산(MTO, 기본은 꺼져 있음) + 제조 경로를 쓴다
mto = env.ref("stock.route_warehouse0_mto")
mto.active = True
# 기본은 "항상 주문 수량 전부 생산". 고객 출고 규칙을 "재고 먼저, 모자란 만큼만 생산"으로 바꾼다.
mto.rule_ids.filtered(lambda r: r.location_dest_id.usage == "customer").procure_method = "mts_else_mto"
routes = [(6, 0, [mto.id, env.ref("mrp.route_warehouse0_manufacture").id])]
warehouse = env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
# 창고는 재고 모듈 설치 때 그때의 회사 이름("My Company")으로 만들어진다. 위에서 회사 이름만 바꿨으니 창고도 맞춘다
warehouse.name = company.name
stock_location = warehouse.lot_stock_id

# 7.1 제품과 재고: (코드, 제품명, 단가, 재고, 생산 기간(일), 최소 주문 수량)
products = [
    ("TS-100", "일반형 온도센서", 8000, 1200, 5, 50),
    ("TS-200", "산업용 온도센서", 12000, 320, 7, 100),
    ("TS-300", "고온용 온도센서", 25000, 80, 14, 20),
    ("PS-100", "저압 압력센서", 18000, 450, 7, 50),
    ("PS-200", "고압 방폭 압력센서", 45000, 0, 21, 10),
    ("HS-100", "온습도 센서", 15000, 600, 7, 50),
    ("GW-10", "IoT 게이트웨이", 120000, 35, 10, 1),
    ("CB-05", "전용 케이블 5m", 3000, 5000, 3, 100),
]
# BoM에 부품이 하나도 없으면 Odoo는 주문 생산 제조 주문을 확정하지 않고 초안으로 둔다
# (mrp/models/stock_rule.py의 _should_auto_confirm_procurement_mo) → 고객이 수락해도 생산 지시가 안 나간다.
# 가상 부품 1개(정의서 7.1)를 넣어 수락과 동시에 확정되게 한다. 재고 관리 안 하는 소모품이라 부품 재고는 따지지 않는다.
kit = env["product.product"].create({"name": "센서 부품 키트", "type": "consu", "sale_ok": False})
for code, name, price, qty, lead_days, min_qty in products:
    product = env["product.template"].create({
        "default_code": code, "name": name, "list_price": price,
        "type": "consu", "is_storable": True,
        "x_min_order_qty": min_qty, "route_ids": routes,
    })
    # 생산 기간은 Odoo 19에서 제품이 아니라 BoM에 들어간다
    env["mrp.bom"].create({"product_tmpl_id": product.id, "product_qty": 1, "produce_delay": lead_days,
                           "bom_line_ids": [(0, 0, {"product_id": kit.id, "product_qty": 1})]})
    if qty:  # 재고 조정으로 현재고를 넣는다
        env["stock.quant"].with_context(inventory_mode=True).create({
            "product_id": product.product_variant_id.id,
            "location_id": stock_location.id,
            "inventory_quantity": qty,
        }).action_apply_inventory()

# 단종품: 조회는 되지만 판매할 수 없게 둔다. BoM과 재고는 없다. 대체품 안내는 RAG 문서가 맡는다.
env["product.template"].create({
    "default_code": "TS-150", "name": "구형 온도센서 (단종)", "list_price": 0,
    "type": "consu", "is_storable": True, "sale_ok": False,
})

env.cr.commit()
print(f"[seed] 제품 {len(products)}개 + 단종품 1개, BoM {env['mrp.bom'].search_count([])}개")

# 7.4 메일 발송: Odoo가 Gmail SMTP로 보낸다. 받는 주소는 모두 내 Gmail의 + 별칭이다.
gmail = os.environ["GMAIL_ADDRESS"]
env["ir.mail_server"].create({
    "name": "Gmail",
    "smtp_host": "smtp.gmail.com", "smtp_port": 587, "smtp_encryption": "starttls_strict",
    "smtp_authentication": "login", "smtp_user": gmail,
    "smtp_pass": os.environ["GMAIL_APP_PASSWORD"].replace(" ", ""),
    "from_filter": gmail,  # Gmail은 로그인한 주소로만 보낼 수 있다
})
# 보내는 사람 주소를 Gmail 주소로 맞춘다 (다르면 Gmail이 바꾸거나 거부한다)
company.email = gmail
env.ref("base.user_admin").email = gmail
ICP = env["ir.config_parameter"]
ICP.set_param("mail.default.from", gmail)
# 견적서 메일의 고객 포털 링크 주소. 고정하지 않으면 처음 접속한 주소로 바뀐다.
ICP.set_param("web.base.url", "http://localhost:8069")
ICP.set_param("web.base.url.freeze", "True")
env.cr.commit()
print("[seed] 메일 서버: Gmail SMTP, 포털 주소 http://localhost:8069")

# 고객이 포털에서 수락하면 Odoo가 보내는 주문 확인 메일(에이전트는 관여하지 않는다).
# 한국어 기본 번역이 원문 "has been confirmed"(주문 확정)를 "결제가 확인되었습니다"로 옮겼다.
# 월말 정산·선결제 고객 모두 수락 시점에는 결제가 없으니 원문 뜻대로 고친다. 한국어 본문만 바뀐다.
confirm_mail = env.ref("sale.mail_template_sale_confirmation").with_context(lang="ko_KR")
body = str(confirm_mail.body_html)
for wrong, right in (("</span> 결제가", "</span> 주문이"), ("확인되었습니다.<br/>", "확정되었습니다.<br/>")):
    assert body.count(wrong) == 1, f"주문 확인 메일 번역이 바뀌었다(Odoo 업데이트?): {wrong}"  # 엉뚱한 곳을 바꾸지 않게
    body = body.replace(wrong, right)
confirm_mail.body_html = body
env.cr.commit()
print("[seed] 주문 확인 메일: 한국어 '결제가 확인' → '주문이 확정'")

# 에이전트가 JSON-2 API에 쓸 API 키. DB를 새로 만들 때마다 바뀌므로 reset.sh가 이 줄을 .env에 넣는다.
# shortcut: 관리자 키라 모든 권한이 있다. 외부에 배포할 때는 권한을 줄인 전용 사용자로 바꾼다.
admin = env.ref("base.user_admin")
api_key = env["res.users.apikeys"].with_user(admin).sudo()._generate(None, "quote-agent", None)
env.cr.commit()
print(f"ODOO_API_KEY={api_key}")
