# Odoo 샘플 데이터 (docs/requirements.md 7장). reset.sh가 `odoo shell`에 넣어 실행한다.
# odoo shell 안에서는 `env`가 미리 준비돼 있어 Odoo 모델을 바로 쓸 수 있다.

# 7.4 회사 설정: 국가(KR)와 한국어는 reset.sh의 db init에서 이미 정했다
company = env.company
company.name = "세움테크"
env["res.lang"]._activate_lang("en_US")  # Global Tech Co.용 영어

env.cr.commit()
print(f"[seed] 회사: {company.name}, 국가 {company.country_id.code}, 통화 {company.currency_id.name}")
