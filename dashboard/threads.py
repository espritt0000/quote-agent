"""대시보드가 보는 메일 처리 상태. 모두 체크포인터(output/checkpoints.db)에서 읽는다 (Odoo·Gemini 0회).

화면 코드(app.py)와 나눈 이유: 상태 판정을 Streamlit 없이 검사할 수 있게.
실행(자체 검사): python -m dashboard.threads
"""
import threading
from types import SimpleNamespace

from agent import approve
from agent.schemas import InquiryType

PENDING, FAILED, RUNNING, REJECTED, DONE = "승인 대기", "실패", "처리 중", "반려 (담당자 처리)", "완료"
# 승인 버튼을 여러 탭에서 동시에 눌러도 resume을 한 번에 하나씩 부른다.
# 뒤에 온 호출은 resume 안의 "승인 대기 확인"에 걸려 ValueError가 난다 → 두 번 발송 안 됨.
# shortcut: Streamlit 프로세스 안에서만 막는다. 명령어 approve와 동시에 누르면 못 막는다 (데모는 한 사람이 쓴다)
_lock = threading.Lock()


def status(snapshot):
    if snapshot.next == ("approve",):
        return PENDING
    if snapshot.next:
        # 오류로 멈춘 단계에만 error가 남는다. 없으면 run_inbox가 지금 처리 중 → 다시 시도하면 두 번 발송된다
        # (처리 도중 프로세스가 강제 종료되면 error 없이 "처리 중"으로 계속 남는다)
        return FAILED if any(t.error for t in snapshot.tasks) else RUNNING
    return REJECTED if snapshot.values.get("approved") is False else DONE


def load_threads(graph):
    """thread마다 최신 상태 하나. 최근에 처리(마지막 단계 저장)한 메일이 위로."""
    # shortcut: 모든 thread의 모든 단계 기록을 읽는다. thread 1,250개(한 달 치)에서 0.5초 안팎으로 측정(9일차).
    # 느려지면 SQL로 thread_id만 읽는다(같은 조건에서 0.15초). 공개 API가 아니라 테이블 구조에 기대서 지금은 쓰지 않는다
    ids = {c.config["configurable"]["thread_id"] for c in graph.checkpointer.list(None)}
    rows = [(tid, graph.get_state({"configurable": {"thread_id": tid}})) for tid in ids]
    return sorted(rows, key=lambda row: row[1].created_at, reverse=True)


def is_claim(values):
    extraction = values.get("extraction")
    return extraction is not None and InquiryType.CLAIM in extraction.types


def failed_error(snapshot):
    return next(t.error for t in snapshot.tasks if t.error)  # FAILED일 때만 부른다


def decide(thread_id, approved):
    with _lock:
        return approve.resume(thread_id, approved)


def retry(graph, thread_id):
    """실패한 단계부터 다시 돌린다. 그 단계가 LLM을 부르면 Gemini 요청이 생긴다."""
    config = {"configurable": {"thread_id": thread_id}}
    with _lock:
        if status(graph.get_state(config)) != FAILED:  # 다른 탭에서 이미 다시 시도해 끝난 경우
            raise ValueError(f"{thread_id}는 실패 상태가 아니다")
        return graph.invoke(None, config)


if __name__ == "__main__":
    snap = lambda next_, error=None, **values: SimpleNamespace(
        next=next_, values=values, tasks=[SimpleNamespace(error=error)] if next_ else [])
    assert status(snap(("approve",))) == PENDING
    assert status(snap(("reply",), error="LLMError")) == FAILED
    assert status(snap(("reply",))) == RUNNING  # run_inbox가 처리하는 도중
    assert status(snap((), approved=False)) == REJECTED
    assert status(snap((), approved=True)) == DONE
    assert status(snap(())) == DONE  # 승인 없이 바로 발송된 메일
    print("threads 확인 통과")
