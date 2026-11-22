# seed 결과 확인: 테스트 메일 정답(요구사항 8장)과 Odoo 가격표 계산을 비교한다.
# 사용법: odoo/ 폴더에서
#   docker compose exec -T odoo sh -c 'odoo shell --db_host=db --db_user=$POSTGRES_USER --db_password=$POSTGRES_PASSWORD -d $ODOO_DB --no-http 2>/dev/null' < check_seed.py
# 시험으로 만든 견적·주문은 마지막에 되돌려 DB에 남기지 않는다.
Partner, Product = env["res.partner"], env["product.product"]


def find(code):
    return Product.search([("default_code", "=", code)])


def quote(partner, lines):
    return env["sale.order"].create({
        "partner_id": Partner.search([("name", "=", partner)]).id,
        "order_line": [(0, 0, {"product_id": find(c).id, "product_uom_qty": q}) for c, q in lines],
    })


# (메일, 고객사, [(품목, 수량)], 정답 공급가)
cases = [
    ("E01", "동방식품", [("TS-100", 200)], 1600000),
    ("E02", "미래에너지", [("TS-300", 50)], 1250000),
    ("E03", "한성정밀", [("PS-100", 300)], 5130000),
    ("E04", "동방식품", [("HS-100", 50), ("GW-10", 5), ("CB-05", 100)], 1650000),
    ("E05", "미래에너지", [("TS-200", 1000), ("GW-10", 20)], 12960000),
    ("E06", "대한물산", [("PS-100", 100)], 1800000),
    ("E07", "대한물산", [("TS-200", 500)], 5520000),
    ("E08", "동방식품", [("TS-200", 300)], 3600000),
    ("E16", "한성정밀", [("HS-100", 200)], 3000000),
    ("E17", "대한물산", [("TS-200", 100)], 1200000),
    ("E19", "Global Tech Co.", [("TS-200", 400)], 4560000),
]
failed = 0
for cid, partner, lines, expected in cases:
    so = quote(partner, lines)
    ok = round(so.amount_untaxed) == expected
    failed += not ok
    print(f"[chk] {'OK' if ok else 'XX'} {cid} 공급가 {so.amount_untaxed:,.0f} (정답 {expected:,}) "
          f"할인 {so.order_line.mapped('discount')} 부가세 {so.amount_tax:,.0f}")

# 포털 수락과 같은 동작(Confirm) → 재고 320개, 주문 500개면 제조 지시서는 180개, 확정(confirmed) 상태여야 한다
so = quote("대한물산", [("TS-200", 500)])
so.action_confirm()
mos = env["mrp.production"].search([("origin", "ilike", so.name)])
mo_qty = sum(mos.mapped("product_qty"))
ok = mo_qty == 180 and set(mos.mapped("state")) == {"confirmed"}
failed += not ok
print(f"[chk] {'OK' if ok else 'XX'} E07 확정 후 제조 지시 수량 {mo_qty:,.0f} (정답 180), 상태 {mos.mapped('state')}, "
      f"TS-200 예상 재고 {find('TS-200').virtual_available:,.0f}")

print(f"[chk] 결과: {len(cases) + 1 - failed}/{len(cases) + 1} 통과")
env.cr.rollback()
