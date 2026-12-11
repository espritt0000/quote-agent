"""대시보드 상태 판정·알림 문장·승인 잠금 (Odoo·Gemini 0회, 가짜 그래프)."""
from types import SimpleNamespace
from unittest import mock

import pytest

from agent.schemas import Extraction, InquiryType
from dashboard.threads import DONE, FAILED, PENDING, REJECTED, RUNNING, alert_text, decide, status

MAIL = {"subject": "견적 요청", "from_name": "김민수"}
CLAIM = Extraction.model_construct(types=[InquiryType.CLAIM])


def snap(next_, error=None, **values):
    return SimpleNamespace(next=next_, values=values, tasks=[SimpleNamespace(error=error)] if next_ else [])


def text(*args):
    return alert_text(*args)[0][1]


@pytest.mark.parametrize("snapshot, expected", [
    (snap(("approve",)), PENDING),
    (snap(("reply",), error="LLMError"), FAILED),
    (snap(("reply",)), RUNNING),  # run_inbox가 처리하는 도중
    (snap((), approved=False), REJECTED),
    (snap((), approved=True), DONE),
    (snap(()), DONE),  # 승인 없이 바로 발송된 메일
])
def test_status(snapshot, expected):
    assert status(snapshot) == expected


def test_pending_alert():
    [(team, pending)] = alert_text("t1", snap(("approve",), mail=MAIL, customer={"name": "대한물산"},
                                              quote={"name": "S00001"}, approval_reasons=["공급가 500만 원 이상"]))
    assert team == "SALES" and pending.startswith("🔔 승인 대기: 대한물산 | 견적 요청 | t1")
    assert "S00001 · 이유: 공급가 500만 원 이상" in pending
    assert "견적서 없는 회신" in text("t1", snap(("approve",), mail=MAIL, customer=None, approval_reasons=["수량 누락"]))
    assert "김민수 |" in text("t1", snap(("approve",), mail=MAIL, approval_reasons=[]))  # 고객 조회 전이면 보낸 사람 이름


def test_failed_alert_hides_address():
    leak = "OdooError('같은 메일 주소의 고객사가 2곳이다: a+b@example.com')"  # 다시 읽은 오류 문자열 그대로
    [(team, failed)] = alert_text("t1", snap(("reply",), error=leak, mail=MAIL))
    assert team == "OPS" and "멈춘 단계 reply: OdooError\n" in failed and "@" not in failed  # 고객 주소를 보내지 않는다
    assert "reply: ValueError\n" in text("t1", snap(("reply",), error=ValueError("a@b.c"), mail=MAIL))  # 예외 객체


def test_claim_and_quiet_cases():
    assert alert_text("t1", snap(("reply",), mail=MAIL)) == []  # 처리 중
    [(team, claimed)] = alert_text("t1", snap((), mail=MAIL, extraction=CLAIM))
    assert team == "QUALITY" and claimed.startswith("📮 클레임 접수")
    assert alert_text("t1", snap((), mail=MAIL, extraction=CLAIM, approved=False)) == []  # 반려된 건 담당자가 이미 안다
    assert alert_text("t1", snap((), mail=MAIL)) == []  # 바로 발송된 견적
    # 견적이 섞인 클레임은 승인 대기 → 영업(승인)과 품질(클레임) 둘 다. 승인 뒤에는 다시 알리지 않으니 지금 보낸다
    mixed = alert_text("t1", snap(("approve",), mail=MAIL, extraction=CLAIM, approval_reasons=["클레임과 다른 문의"]))
    assert [t for t, _ in mixed] == ["SALES", "QUALITY"]


def test_empty_edit_rejected():
    # 고친 회신이 비어 있으면 승인을 거절하고 그래프를 이어 가지 않는다 (가짜 그래프, 발송 0)
    fake = mock.Mock()
    fake.get_state.return_value = SimpleNamespace(next=("approve",))
    with mock.patch("agent.approve.build", return_value=fake), mock.patch("agent.approve.open_checkpointer"):
        for empty in (("", "본문"), ("제목", " \n\n ")):
            with pytest.raises(ValueError):
                decide("t1", True, empty)
        assert fake.invoke.call_count == 0
        decide("t1", True, ("제목", "본문"))
        assert fake.invoke.call_args.args[0].resume == {"subject": "제목", "body": "본문"}
