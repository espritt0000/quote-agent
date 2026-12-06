"""신규 고객 등록 노드: Odoo에 없는 보낸 사람을 고객사로 만들고 CRM 리드를 남긴다 (요구사항 F04).

등록하면 다음 단계는 기존 고객과 같다. 가격표는 일반, 결제 조건은 선결제라 회신에 안내한다.
"""
import logging

from agent.schemas import InquiryType
from agent.services.erp_client import find_customer, register_customer

log = logging.getLogger(__name__)


def register(state):
    mail, extraction = state["mail"], state["extraction"]
    # 회사 이름이 없으면 보낸 사람 이름으로. 주소는 쓰지 않는다: 이름이 Discord 알림·회신 인사말에 실린다
    name = extraction.company or mail["from_name"] or "신규 고객"
    # 먼저 찾는다: 지난 실행에서 고객사만 만들고 실패했다면, 재시도 때 또 만들지 않고 그것을 쓴다
    if find_customer(mail["from"]) is None:
        register_customer(name, mail["from"], "en_US" if extraction.language == "en" else "ko_KR")
    customer = find_customer(mail["from"])  # 기존 고객과 같은 형식으로 다시 읽는다
    log.info("신규 고객 등록 → %s", customer)
    if {InquiryType.CLAIM, InquiryType.ORDER_ISSUE} & set(extraction.types):  # 이미 산 고객이 다른 주소로 보낸 것. 불량 신고에 결제 안내는 틀린 말
        return {"customer": customer}
    notice = "신규 거래 고객이라 결제 조건은 선결제 (입금 확인 후 출고)"
    return {"customer": customer, "notices": state["notices"] + [notice]}


if __name__ == "__main__":
    # 재시도 안전 확인 (Odoo·Gemini 0회, 가짜 함수). 실행: python -m agent.nodes.register
    from types import SimpleNamespace
    from unittest import mock

    state = {"mail": {"from": "a@x.com", "from_name": "A"}, "notices": [],
             "extraction": SimpleNamespace(company="에이", language="ko", types=[InquiryType.QUOTE])}
    found = {"id": 1, "name": "에이"}
    with mock.patch(f"{__name__}.find_customer", side_effect=[None, found]), \
         mock.patch(f"{__name__}.register_customer") as create:
        out = register(state)
        assert out["customer"] == found and create.call_count == 1  # 처음: 만든다
        assert "선결제" in out["notices"][0]
    with mock.patch(f"{__name__}.find_customer", return_value=found), \
         mock.patch(f"{__name__}.register_customer") as create:
        register(state)
        assert create.call_count == 0  # 재시도: 지난번에 만든 고객사가 있으면 또 만들지 않는다
    nameless = {**state, "mail": {"from": "a@x.com", "from_name": ""},
                "extraction": SimpleNamespace(company=None, language="ko", types=[InquiryType.CLAIM])}
    with mock.patch(f"{__name__}.find_customer", side_effect=[None, found]), \
         mock.patch(f"{__name__}.register_customer") as create:
        assert "notices" not in register(nameless)  # 불량 신고에는 선결제 안내를 붙이지 않는다
        assert create.call_args.args[0] == "신규 고객"  # 이름이 없어도 주소를 고객사 이름으로 쓰지 않는다
    print("register 확인 통과")
