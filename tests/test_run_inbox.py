"""run_inbox.process의 갈래를 가짜 그래프로 확인한다 (Gmail·Odoo·Gemini 0회)."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from agent import run_inbox

CONFIG = {"configurable": {"thread_id": "gmail-<m7@example.com>"}}  # thread_id는 Message-ID, 읽음 표시는 UID
MAIL = {"uid": "7", "key": "<m7@example.com>", "subject": "s"}


def run(values, next_nodes, fails=False):
    """(graph.invoke 호출, mark_read 호출, 알림을 불렀는지)"""
    graph = MagicMock()
    graph.get_state.return_value = SimpleNamespace(values=values, next=next_nodes)
    graph.invoke.side_effect = RuntimeError("gemini") if fails else None
    with patch.object(run_inbox, "mark_read") as mark_read, patch.object(run_inbox, "alert") as alert:
        try:
            run_inbox.process(graph, "imap", dict(MAIL))
        except RuntimeError:
            pass
    return graph.invoke.call_args, mark_read.call_args, alert.called


@pytest.mark.parametrize("values, next_nodes, fails, invoked, marked, alerted", [
    ({}, (), False, (({"mail": MAIL}, CONFIG), {}), (("imap", "7"), {}), True),  # 처음 본 메일 → 처음부터 실행
    ({"mail": MAIL}, ("reply",), False, ((None, CONFIG), {}), (("imap", "7"), {}), True),  # 회신에서 실패했던 메일 → 이어서
    ({"mail": MAIL}, (), False, None, (("imap", "7"), {}), False),            # 이미 끝남 → 다시 돌리지 않는다
    ({"mail": MAIL}, ("approve",), False, None, (("imap", "7"), {}), False),  # 승인 대기 → 읽음 표시만
    ({}, (), True, (({"mail": MAIL}, CONFIG), {}), None, False),              # 첫 실패 → 안 읽음으로 남겨 재시도, 알리지 않음
    ({"mail": MAIL}, ("reply",), True, ((None, CONFIG), {}), (("imap", "7"), {}), True),  # 두 번째 실패 → 읽음 표시하고 멈춤
])
def test_process(values, next_nodes, fails, invoked, marked, alerted):
    assert run(values, next_nodes, fails) == (invoked, marked, alerted)
