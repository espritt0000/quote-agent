"""에이전트 API를 가짜 그래프로 확인한다 (Gmail·Odoo·Gemini 0회)."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from agent import api

client = TestClient(api.app, headers={"X-API-Key": "test-key"})  # 키는 conftest.py
MAIL = {"message_id": "m1", "event_object_id": "m1", "sender": "Buyer@Example.com", "sender_name": "김구매", "subject": "견적",
        "date": "2026-12-01T09:00:00+09:00", "body": "TS-200 500개 견적 부탁드립니다."}
EMPTY = SimpleNamespace(values={}, next=(), tasks=[])
PENDING = SimpleNamespace(values={"quote": {"name": "S00001"}, "approval_reasons": ["공급가"]},
                          next=("approve",), tasks=[])
FAILED = SimpleNamespace(values={"mail": {}}, next=("reply",), tasks=[SimpleNamespace(error="LLMError")])


def post_mail(states, fails=False, **changes):
    """가짜 그래프로 POST /mails. (응답, graph.invoke 호출, 알림을 불렀는지, check_event가 알린 팀 목록)"""
    graph = MagicMock()
    graph.get_state.side_effect = states
    graph.invoke.side_effect = RuntimeError("gemini") if fails else None
    if "message_id" in changes:  # 로봇은 트리거가 고른 ID를 그대로 함께 보낸다
        changes.setdefault("event_object_id", changes["message_id"])
    with patch.object(api, "graph", graph), patch.object(api, "alert") as alert, \
            patch.object(api.discord_client, "notify") as notify:
        response = client.post("/mails", json={**MAIL, **changes})
    return response, graph.invoke.call_args, alert.called, [c.args[1] for c in notify.call_args_list]


def test_key_required():
    # 키가 없거나 틀리면 401 (그래프를 보기 전에 막는다)
    assert TestClient(api.app).post("/mails", json=MAIL).status_code == 401
    assert client.post("/mails", json=MAIL, headers={"X-API-Key": "wrong"}).status_code == 401


def test_new_mail_runs_graph():
    # thread_id는 api-<message_id>, 보낸 사람 주소는 소문자 (mail_client와 같게)
    response, call, alerted, ops = post_mail([EMPTY, PENDING])
    assert response.json() == {"thread_id": "api-m1", "status": "승인 대기", "quote": {"name": "S00001"},
                               "approval_reasons": ["공급가"]}
    mail, config = call.args
    assert mail["mail"]["from"] == "buyer@example.com" and mail["mail"]["from_name"] == "김구매"
    assert config == {"configurable": {"thread_id": "api-m1"}}
    assert alerted and ops == []  # 트리거 메일과 같으면 운영 알림 없음


def test_same_message_id_not_rerun():
    # 같은 message_id를 다시 보내면 그래프를 돌리지 않고 다시 알리지도 않는다 (두 번 발송 방지)
    response, call, alerted, _ = post_mail([PENDING, PENDING])
    assert call is None and not alerted and response.json()["status"] == "승인 대기"


def test_real_message_id_format():
    # 실제 메일의 Message-ID를 그대로 받는다
    response, call, _, _ = post_mail([EMPTY, PENDING], message_id="<CA+x=Yz@mail.gmail.com>")
    assert response.status_code == 200 and call.args[1]["configurable"]["thread_id"] == "api-<CA+x=Yz@mail.gmail.com>"


def test_failure_returns_200_with_status():
    # 처리 중 실패해도 200으로 상태 "실패"를 돌려주고 알린다
    response, _, alerted, _ = post_mail([EMPTY, FAILED], fails=True)
    assert response.status_code == 200 and response.json()["status"] == "실패" and alerted


@pytest.mark.parametrize("event_id", ["m-other", ""])
def test_wrong_trigger_mail_rejected(event_id):
    # 로봇이 트리거가 고른 메일이 아닌 메일을 가져왔으면(11-26 버그) 처리하지 않고 운영 채널에 알린다. ID가 비어도 같다
    response, call, _, ops = post_mail([EMPTY, PENDING], event_object_id=event_id)
    assert response.status_code == 409 and call is None  # 그래프를 돌리지 않는다 (Gemini 0회)
    assert ops == ["OPS"]


@pytest.mark.parametrize("bad", [{"date": "2026-12-01T09:00:00"}, {"sender": "no-at-sign"}, {"message_id": "a/b"}])
def test_input_validation(bad):
    # 시간대 없는 날짜(납기 기준일이 모호), 주소 형식, message_id 글자
    assert client.post("/mails", json={**MAIL, **bad}).status_code == 422


def test_unknown_thread_404():
    with patch.object(api, "graph", MagicMock(**{"get_state.return_value": EMPTY})):
        assert client.get("/threads/api-none").status_code == 404


def test_approve():
    # 승인 대기가 아닌 thread 승인 → 409, 승인 대기면 decide를 부른다
    with patch.object(api, "decide", side_effect=ValueError("승인 대기 상태가 아니다")):
        assert client.post("/threads/api-m1/approve", json={"approved": True}).status_code == 409
    with patch.object(api, "decide") as decide, patch.object(api, "graph", MagicMock(**{"get_state.return_value": PENDING})):
        assert client.post("/threads/api-m1/approve", json={"approved": False}).status_code == 200
        assert decide.call_args.args == ("api-m1", False)
