# Odoo 샘플 데이터 (docs/requirements.md 7장). reset.sh가 `odoo shell`에 넣어 실행한다.
# odoo shell 안에서는 `env`가 미리 준비돼 있어 Odoo 모델을 바로 쓸 수 있다.
import os

# 7.4 회사 설정: 국가(KR)와 한국어는 reset.sh의 db init에서 이미 정했다
company = env.company
company.name = "세움테크"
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

# 7.3 고객사. 이메일은 내 Gmail의 + 별칭이라 모든 메일이 내 메일함으로만 온다.
# 그린팜은 신규 고객 시나리오(E18)라 넣지 않는다.
gmail_user, gmail_domain = os.environ["GMAIL_ADDRESS"].split("@")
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
