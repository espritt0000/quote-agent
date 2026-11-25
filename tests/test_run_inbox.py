"""run_inbox.process의 세 갈래를 가짜 그래프로 확인한다 (Gmail·Odoo·Gemini 0회).

실행: python -m tests.test_run_inbox
"""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from agent import run_inbox


def run(values, next_nodes, fails=False):
    graph = MagicMock()
    graph.get_state.return_value = SimpleNamespace(values=values, next=next_nodes)
    graph.invoke.side_effect = RuntimeError("gemini") if fails else None
    with patch.object(run_inbox, "mark_read") as mark_read, patch.object(run_inbox, "alert") as alert:
        try:
            run_inbox.process(graph, "imap", {"uid": "7", "subject": "s"})
        except RuntimeError:
            pass
    alerts.append(alert.called)
    return graph.invoke.call_args, mark_read.call_args


alerts = []  # 경우마다 Discord 알림을 불렀는지

config = {"configurable": {"thread_id": "gmail-7"}}
mail = {"uid": "7", "subject": "s"}

assert run({}, ()) == (((({"mail": mail}, config)), {}), (("imap", "7"), {}))      # 처음 본 메일 → 처음부터 실행
assert run({"mail": mail}, ("reply",))[0] == ((None, config), {})                  # 회신에서 실패했던 메일 → 이어서
assert run({"mail": mail}, ())[0] is None                                          # 이미 끝남 → 다시 돌리지 않는다
assert run({"mail": mail}, ("approve",)) == (None, (("imap", "7"), {}))            # 승인 대기 → 읽음 표시만
assert run({}, (), fails=True)[1] is None                                          # 첫 실패 → 안 읽음으로 남겨 재시도
assert run({"mail": mail}, ("reply",), fails=True)[1] == (("imap", "7"), {})       # 두 번째 실패 → 읽음 표시하고 멈춤
assert alerts == [True, True, False, False, False, True]  # 처리했거나 멈췄을 때만. 다시 시도할 첫 실패는 알리지 않는다
print("run_inbox 확인 통과")
