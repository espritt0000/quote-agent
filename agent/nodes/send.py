"""발송 노드: Odoo로 견적서 메일을 보내고 CRM에 영업 기회를 남긴다 (요구사항 F11, F12).

승인이 필요 없거나 담당자가 승인한 메일만 여기로 온다. 견적서가 없으면 메일만 보낸다.
"""
import html
import logging

from agent.nodes.register import register
from agent.services.erp_client import record_opportunity, send_mail, send_quote

log = logging.getLogger(__name__)


def send(state):
    # 관계없는 메일(광고·제휴)은 등록 없이 온다. 담당자가 승인해 보낼 때만 Odoo에 연락처를 만든다 (재시도해도 register가 찾아 씀)
    customer = state["customer"] or register(state)["customer"]
    written, customer_id = state["reply"], customer["id"]
    if "quote" not in state:  # 답변·안내만 있는 회신 (기술 문의, 수량 확인 요청, 클레임 접수 등)
        send_mail(customer_id, written.subject, to_html(written.body))
        log.info("발송 → 견적서 없는 회신 보냄 (고객 %s)", customer_id)
        return {"customer": customer}
    quote = state["quote"]
    # CRM 먼저: 발송 뒤 CRM이 실패해 다시 돌리면 고객이 같은 메일을 두 번 받는다. 내부 기록 중복이 낫다
    lead_id = record_opportunity(quote, customer_id)
    send_quote(quote["id"], written.subject, to_html(written.body))
    log.info("발송 → %s 메일 보냄, 영업 기회 %s", quote["name"], lead_id)
    return {"opportunity_id": lead_id}


def to_html(text):
    # LLM이 쓴 글은 escape해서 넣는다. 본문에 태그나 링크를 심어도 글자로만 보인다
    return "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in text.split("\n\n") if p.strip())


if __name__ == "__main__":
    # 실행: python -m agent.nodes.send (Odoo·Gemini 0회)
    assert to_html("안녕하세요\n세움테크입니다\n\n<a href=x>클릭</a>") == \
        "<p>안녕하세요<br>세움테크입니다</p><p>&lt;a href=x&gt;클릭&lt;/a&gt;</p>"
    # 등록 없이 온 관계없는 메일을 담당자가 승인하면, 보내기 직전에 등록한다 (가짜 함수, Odoo 0회)
    from types import SimpleNamespace
    from unittest import mock
    state = {"customer": None, "reply": SimpleNamespace(subject="s", body="b")}
    with mock.patch(f"{__name__}.register", return_value={"customer": {"id": 7}}) as reg, \
         mock.patch(f"{__name__}.send_mail") as mail:
        assert send(state) == {"customer": {"id": 7}}
        assert reg.call_count == 1 and mail.call_args.args[0] == 7
    print("send 확인 통과")
