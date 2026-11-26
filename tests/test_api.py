"""에이전트 API를 가짜 그래프로 확인한다 (Gmail·Odoo·Gemini 0회).

실행: python -m tests.test_api
"""
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ["AGENT_API_KEY"] = "test-key"  # .env보다 먼저 넣는다 (load_dotenv는 이미 있는 값을 덮지 않는다)
from fastapi.testclient import TestClient  # noqa: E402

from agent import api  # noqa: E402

client = TestClient(api.app, headers={"X-API-Key": "test-key"})
MAIL = {"message_id": "m1", "event_object_id": "m1", "sender": "Buyer@Example.com", "sender_name": "김구매", "subject": "견적",
        "date": "2026-12-01T09:00:00+09:00", "body": "TS-200 500개 견적 부탁드립니다."}
EMPTY = SimpleNamespace(values={}, next=(), tasks=[])
PENDING = SimpleNamespace(values={"quote": {"name": "S00001"}, "approval_reasons": ["공급가"]},
                          next=("approve",), tasks=[])
FAILED = SimpleNamespace(values={"mail": {}}, next=("reply",), tasks=[SimpleNamespace(error="LLMError")])


def post_mail(states, fails=False, **changes):
    graph = MagicMock()
    graph.get_state.side_effect = states
    graph.invoke.side_effect = RuntimeError("gemini") if fails else None
    if "message_id" in changes:  # 로봇은 트리거가 고른 ID를 그대로 함께 보낸다
        changes.setdefault("event_object_id", changes["message_id"])
    with patch.object(api, "graph", graph), patch.object(api, "alert") as alert, \
            patch.object(api.discord_client, "notify") as notify:
        response = client.post("/mails", json={**MAIL, **changes})
    alerts.append(alert.called)
    ops.append([c.args[1] for c in notify.call_args_list])
    return response, graph.invoke.call_args


alerts = []  # post_mail마다 Discord 알림을 불렀는지
ops = []     # post_mail마다 check_event가 보낸 Discord 알림의 팀

# 키가 없거나 틀리면 401 (그래프를 보기 전에 막는다)
assert TestClient(api.app).post("/mails", json=MAIL).status_code == 401
assert client.post("/mails", json=MAIL, headers={"X-API-Key": "wrong"}).status_code == 401

# 새 메일 → 그래프 실행. thread_id는 api-<message_id>, 보낸 사람 주소는 소문자 (mail_client와 같게)
response, call = post_mail([EMPTY, PENDING])
assert response.json() == {"thread_id": "api-m1", "status": "승인 대기", "quote": {"name": "S00001"},
                           "approval_reasons": ["공급가"]}
mail, config = call.args
assert mail["mail"]["from"] == "buyer@example.com" and mail["mail"]["from_name"] == "김구매"
assert config == {"configurable": {"thread_id": "api-m1"}}

# 같은 message_id를 다시 보내면 그래프를 돌리지 않는다 (두 번 발송 방지)
response, call = post_mail([PENDING, PENDING])
assert call is None and response.json()["status"] == "승인 대기"

# 실제 메일의 Message-ID를 그대로 받는다
response, call = post_mail([EMPTY, PENDING], message_id="<CA+x=Yz@mail.gmail.com>")
assert response.status_code == 200 and call.args[1]["configurable"]["thread_id"] == "api-<CA+x=Yz@mail.gmail.com>"

# 처리 중 실패해도 200으로 상태 "실패"를 돌려준다
response, _ = post_mail([EMPTY, FAILED], fails=True)
assert response.status_code == 200 and response.json()["status"] == "실패"

assert alerts == [True, False, True, True]  # 새로 처리한 메일만 (실패 포함). 같은 ID 재요청은 다시 알리지 않는다
assert ops == [[], [], [], []]               # 트리거 메일과 같으면 운영 알림 없음

# 로봇이 트리거가 고른 메일이 아닌 메일을 가져왔으면(11-26 버그) 처리하지 않고 운영 채널에 알린다. ID가 비어도 같다
for event_id in ("m-other", ""):
    response, call = post_mail([EMPTY, PENDING], event_object_id=event_id)
    assert response.status_code == 409 and call is None, event_id   # 그래프를 돌리지 않는다 (Gemini 0회)
    assert ops[-1] == ["OPS"], event_id

# 입력 검사: 시간대 없는 날짜(납기 기준일이 모호), 주소 형식, message_id 글자
for bad in ({"date": "2026-12-01T09:00:00"}, {"sender": "no-at-sign"}, {"message_id": "a/b"}):
    assert client.post("/mails", json={**MAIL, **bad}).status_code == 422, bad

# 없는 thread 조회 → 404
with patch.object(api, "graph", MagicMock(**{"get_state.return_value": EMPTY})):
    assert client.get("/threads/api-none").status_code == 404

# 승인 대기가 아닌 thread 승인 → 409, 승인 대기면 decide를 부른다
with patch.object(api, "decide", side_effect=ValueError("승인 대기 상태가 아니다")):
    assert client.post("/threads/api-m1/approve", json={"approved": True}).status_code == 409
with patch.object(api, "decide") as decide, patch.object(api, "graph", MagicMock(**{"get_state.return_value": PENDING})):
    assert client.post("/threads/api-m1/approve", json={"approved": False}).status_code == 200
    assert decide.call_args.args == ("api-m1", False)
print("api 확인 통과")
