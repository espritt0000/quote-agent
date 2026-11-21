"""승인 대기 중인 메일을 승인하거나 반려하고, 멈춘 그래프를 이어 간다.

실행: python -m agent.approve <thread_id> yes|no
9일차 대시보드의 승인 버튼도 같은 resume()을 부른다.
"""
import logging
import sys

from langgraph.types import Command

from agent.graph import build, open_checkpointer


def resume(thread_id, approved):
    graph = build(open_checkpointer())
    config = {"configurable": {"thread_id": thread_id}}
    if graph.get_state(config).next != ("approve",):  # 없는 thread거나 이미 처리된 메일
        raise ValueError(f"{thread_id}는 승인 대기 상태가 아니다")
    return graph.invoke(Command(resume=approved), config)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="  %(name)s: %(message)s")
    thread_id, answer = sys.argv[1], sys.argv[2]
    if answer not in ("yes", "no"):
        sys.exit("두 번째 값은 yes 또는 no")
    state = resume(thread_id, answer == "yes")
    target = state["quote"]["name"] if "quote" in state else "견적서 없는 회신"
    print(f"{target} {'승인 → 발송 완료' if state['approved'] else '반려 → 발송 안 함'}")
