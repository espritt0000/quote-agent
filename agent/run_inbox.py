"""새 메일을 한 번 처리하고 끝난다: quote-agent 라벨의 읽지 않은 메일 → 그래프 → 읽음 표시.

실행: python -m agent.run_inbox
자동 실행은 Windows 작업 스케줄러가 몇 분마다 이 명령을 부른다 (상주 프로그램을 두지 않는다).

중복 발송을 막으려고 그래프를 돌리기 전에 체크포인터를 먼저 본다.
발송까지 끝났는데 읽음 표시에서 실패하면, 다음 실행 때 처음부터 다시 돌려 고객이 같은 메일을 두 번 받기 때문이다.
"""
import logging
import sys
import time

from agent.graph import CHECKPOINT_DB, build, open_checkpointer
from agent.services.mail_client import connect, fetch_unread, mark_read
from dashboard.threads import alert

log = logging.getLogger("run_inbox")
REQUEST_GAP = 4  # 초. Gemini 무료 등급 분당 15회를 넘지 않게 메일 사이를 띄운다


def process(graph, imap, mail):
    # 메일 고유 열쇠(Message-ID). IMAP UID는 라벨을 다시 만들면 다시 매겨져 새 메일을 처리한 메일로 착각한다 (mail_client.mail_key)
    thread_id = f"gmail-{mail['key']}"
    config = {"configurable": {"thread_id": thread_id}}
    snapshot = graph.get_state(config)
    if not snapshot.values:  # 처음 보는 메일
        log.info("새 메일 uid=%s [%s]", mail["uid"], mail["subject"])
        graph.invoke({"mail": mail}, config)  # 첫 실패는 알리지 않는다: 안 읽음으로 남아 다음 실행 때 한 번 더 시도
        alert(graph, thread_id)
    elif snapshot.next and snapshot.next != ("approve",):  # 지난번에 이 노드에서 실패 → 거기서부터 이어서
        log.info("이어서 처리 uid=%s, 실패했던 단계 %s", mail["uid"], snapshot.next)
        try:
            graph.invoke(None, config)
        except Exception:  # 두 번째 실패면 멈춘다. 계속 재시도하면 메일 한 통이 Gemini 하루 한도를 다 쓴다
            mark_read(imap, mail["uid"])  # 실패한 단계는 체크포인터에 남는다 → 9일차 대시보드 실패 목록
            alert(graph, thread_id)
            raise
        alert(graph, thread_id)
    else:  # 이미 끝났거나 승인 대기. 그래프를 다시 돌리지 않고 읽음 표시만
        log.info("이미 처리됨 uid=%s (다음 단계 %s)", mail["uid"], snapshot.next or "없음")
    mark_read(imap, mail["uid"])


def main():
    CHECKPOINT_DB.parent.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(),  # 작업 스케줄러는 화면이 없어서 파일에도 남긴다
                                  logging.FileHandler(CHECKPOINT_DB.parent / "run_inbox.log", encoding="utf-8")])
    graph = build(open_checkpointer())
    failed = 0
    with connect() as imap:  # 실행 한 번에 Gmail 로그인 한 번
        mails = fetch_unread(imap)
        log.info("읽지 않은 메일 %d통", len(mails))
        for i, mail in enumerate(mails):
            if i:
                time.sleep(REQUEST_GAP)
            try:
                process(graph, imap, mail)
            except Exception:  # 한 통이 실패해도 나머지는 처리한다. 실패한 메일은 읽지 않은 채로 남아 다음에 한 번 더 시도
                failed += 1
                log.exception("처리 실패 uid=%s", mail["uid"])
    log.info("끝: %d통 중 실패 %d통", len(mails), failed)
    return 1 if failed else 0  # 작업 스케줄러 "마지막 실행 결과"에 실패가 보이게


if __name__ == "__main__":
    sys.exit(main())
