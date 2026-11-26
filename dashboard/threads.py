"""대시보드가 보는 메일 처리 상태. 모두 체크포인터(output/checkpoints.db)에서 읽는다 (Odoo·Gemini 0회).

화면 코드(app.py)와 나눈 이유: 상태 판정을 Streamlit 없이 검사할 수 있게.
실행(자체 검사): python -m dashboard.threads
"""
import threading
from types import SimpleNamespace

from agent import approve
from agent.schemas import Extraction, InquiryType
from agent.services import discord_client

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


def alert_text(thread_id, snapshot):
    """담당자가 봐야 할 상태면 [(받을 팀, 알림 문장), ...], 아니면 []. 승인 대기 → 영업, 실패 → 운영, 클레임 → 품질."""
    values, state, mail = snapshot.values, status(snapshot), snapshot.values.get("mail", {})
    who = (values.get("customer") or {}).get("name") or mail.get("from_name") or "신규 고객"
    # 고객 메일 주소는 넣지 않는다: 외부 서비스(Discord)에 남기지 않으려고. 누군지는 고객사 이름으로 충분
    head = f"{who} | {mail.get('subject', '')} | {thread_id}"
    if state == PENDING:
        quote = (values.get("quote") or {}).get("name", "견적서 없는 회신")
        found = [("SALES", f"🔔 승인 대기: {head}\n{quote} · 이유: {', '.join(values.get('approval_reasons', []))}\n→ 대시보드 승인 대기 탭")]
        if is_claim(values):  # 다른 문의가 섞인 클레임은 승인 대기라, 승인 뒤 완료돼도 알림을 다시 보내지 않는다 → 지금 품질에도
            found.append(("QUALITY", f"📮 클레임 접수 (다른 문의와 함께 와서 영업 승인 대기, 고객 회신은 승인 뒤): {head}\n"
                                     "→ 대시보드 클레임 탭, 품질팀 전달"))
        return found
    if state == FAILED:
        # 오류 이름만 보낸다: 문구에 고객 주소가 들어갈 수 있다(예: 같은 주소 고객사 2곳). 자세한 문구는 대시보드 실패 탭
        error = failed_error(snapshot)  # 체크포인터에서 다시 읽으면 "OdooError('...')" 문자열이다 (11-25 측정)
        kind = error.split("(", 1)[0] if isinstance(error, str) else type(error).__name__
        return [("OPS", f"⚠️ 처리 실패: {head}\n멈춘 단계 {snapshot.next[0]}: {kind}\n→ 대시보드 실패 탭에서 다시 시도")]
    if state == DONE and is_claim(values):
        return [("QUALITY", f"📮 클레임 접수 (고객에게 접수 확인 회신 발송): {head}\n→ 대시보드 클레임 탭, 품질팀 전달")]
    return []


def alert(graph, thread_id):
    """메일 처리가 한 번 끝난 뒤 입구(run_inbox, API, 다시 시도)가 부른다.
    approve 노드 안에서 보내지 않는 이유: 승인 뒤 재개하면 멈춘 노드를 처음부터 다시 실행해 알림이 두 번 간다."""
    for team, text in alert_text(thread_id, graph.get_state({"configurable": {"thread_id": thread_id}})):
        discord_client.notify(text, team)


def decide(thread_id, approved, edited=None):
    with _lock:
        return approve.resume(thread_id, approved, edited)


def retry(graph, thread_id):
    """실패한 단계부터 다시 돌린다. 그 단계가 LLM을 부르면 Gemini 요청이 생긴다."""
    config = {"configurable": {"thread_id": thread_id}}
    with _lock:
        if status(graph.get_state(config)) != FAILED:  # 다른 탭에서 이미 다시 시도해 끝난 경우
            raise ValueError(f"{thread_id}는 실패 상태가 아니다")
        state = graph.invoke(None, config)
    alert(graph, thread_id)  # 다시 시도한 메일이 승인 대기로 멈출 수 있다
    return state


if __name__ == "__main__":
    snap = lambda next_, error=None, **values: SimpleNamespace(
        next=next_, values=values, tasks=[SimpleNamespace(error=error)] if next_ else [])
    assert status(snap(("approve",))) == PENDING
    assert status(snap(("reply",), error="LLMError")) == FAILED
    assert status(snap(("reply",))) == RUNNING  # run_inbox가 처리하는 도중
    assert status(snap((), approved=False)) == REJECTED
    assert status(snap((), approved=True)) == DONE
    assert status(snap(())) == DONE  # 승인 없이 바로 발송된 메일
    mail = {"subject": "견적 요청", "from_name": "김민수"}
    claim = Extraction.model_construct(types=[InquiryType.CLAIM])
    text = lambda *args: alert_text(*args)[0][1]  # noqa: E731
    [(team, pending)] = alert_text("t1", snap(("approve",), mail=mail, customer={"name": "대한물산"},
                                              quote={"name": "S00001"}, approval_reasons=["공급가 500만 원 이상"]))
    assert team == "SALES" and pending.startswith("🔔 승인 대기: 대한물산 | 견적 요청 | t1")
    assert "S00001 · 이유: 공급가 500만 원 이상" in pending
    assert "견적서 없는 회신" in text("t1", snap(("approve",), mail=mail, customer=None, approval_reasons=["수량 누락"]))
    assert "김민수 |" in text("t1", snap(("approve",), mail=mail, approval_reasons=[]))  # 고객 조회 전이면 보낸 사람 이름
    leak = "OdooError('같은 메일 주소의 고객사가 2곳이다: a+b@example.com')"  # 다시 읽은 오류 문자열 그대로
    [(team, failed)] = alert_text("t1", snap(("reply",), error=leak, mail=mail))
    assert team == "OPS" and "멈춘 단계 reply: OdooError\n" in failed and "@" not in failed  # 고객 주소를 보내지 않는다
    assert "reply: ValueError\n" in text("t1", snap(("reply",), error=ValueError("a@b.c"), mail=mail))  # 예외 객체
    assert alert_text("t1", snap(("reply",), mail=mail)) == []                        # 처리 중
    [(team, claimed)] = alert_text("t1", snap((), mail=mail, extraction=claim))
    assert team == "QUALITY" and claimed.startswith("📮 클레임 접수")
    assert alert_text("t1", snap((), mail=mail, extraction=claim, approved=False)) == []  # 반려된 건 담당자가 이미 안다
    assert alert_text("t1", snap((), mail=mail)) == []                                # 바로 발송된 견적
    # 견적이 섞인 클레임은 승인 대기 → 영업(승인)과 품질(클레임) 둘 다. 승인 뒤에는 다시 알리지 않으니 지금 보낸다
    mixed = alert_text("t1", snap(("approve",), mail=mail, extraction=claim, approval_reasons=["클레임과 다른 문의"]))
    assert [t for t, _ in mixed] == ["SALES", "QUALITY"]

    # 고친 회신이 비어 있으면 승인을 거절하고 그래프를 이어 가지 않는다 (가짜 그래프, 발송 0)
    from unittest import mock
    fake = mock.Mock()
    fake.get_state.return_value = SimpleNamespace(next=("approve",))
    with mock.patch("agent.approve.build", return_value=fake), mock.patch("agent.approve.open_checkpointer"):
        for empty in (("", "본문"), ("제목", " \n\n ")):
            try:
                decide("t1", True, empty)
                raise AssertionError("빈 회신이 통과했다")
            except ValueError:
                pass
        assert fake.invoke.call_count == 0
        decide("t1", True, ("제목", "본문"))
        assert fake.invoke.call_args.args[0].resume == {"subject": "제목", "body": "본문"}
    print("threads 확인 통과")
