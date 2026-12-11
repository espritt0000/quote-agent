"""발송·신규 고객 등록 노드 (Odoo·Gemini 0회, 가짜 함수)."""
from types import SimpleNamespace
from unittest import mock

from agent.nodes import register as register_node
from agent.nodes import send as send_node
from agent.nodes.register import register
from agent.nodes.send import send, to_html
from agent.schemas import InquiryType

STATE = {"mail": {"from": "a@x.com", "from_name": "A"}, "notices": [],
         "extraction": SimpleNamespace(company="에이", language="ko", types=[InquiryType.QUOTE])}
FOUND = {"id": 1, "name": "에이"}


def test_to_html_escapes():
    assert to_html("안녕하세요\n세움테크입니다\n\n<a href=x>클릭</a>") == \
        "<p>안녕하세요<br>세움테크입니다</p><p>&lt;a href=x&gt;클릭&lt;/a&gt;</p>"


def test_send_registers_unrelated_sender():
    # 등록 없이 온 관계없는 메일을 담당자가 승인하면, 보내기 직전에 등록한다
    state = {"customer": None, "reply": SimpleNamespace(subject="s", body="b")}
    with mock.patch.object(send_node, "register", return_value={"customer": {"id": 7}}) as reg, \
         mock.patch.object(send_node, "send_mail") as mail:
        assert send(state) == {"customer": {"id": 7}}
        assert reg.call_count == 1 and mail.call_args.args[0] == 7


def test_register_creates_once():
    with mock.patch.object(register_node, "find_customer", side_effect=[None, FOUND]), \
         mock.patch.object(register_node, "register_customer") as create:
        out = register(STATE)
        assert out["customer"] == FOUND and create.call_count == 1  # 처음: 만든다
        assert "선결제" in out["notices"][0]
    with mock.patch.object(register_node, "find_customer", return_value=FOUND), \
         mock.patch.object(register_node, "register_customer") as create:
        register(STATE)
        assert create.call_count == 0  # 재시도: 지난번에 만든 고객사가 있으면 또 만들지 않는다


def test_register_claim_without_name():
    nameless = {**STATE, "mail": {"from": "a@x.com", "from_name": ""},
                "extraction": SimpleNamespace(company=None, language="ko", types=[InquiryType.CLAIM])}
    with mock.patch.object(register_node, "find_customer", side_effect=[None, FOUND]), \
         mock.patch.object(register_node, "register_customer") as create:
        assert "notices" not in register(nameless)  # 불량 신고에는 선결제 안내를 붙이지 않는다
        assert create.call_args.args[0] == "신규 고객"  # 이름이 없어도 주소를 고객사 이름으로 쓰지 않는다
