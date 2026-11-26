"""테스트 메일을 그래프에 넣어 처리 과정을 눈으로 확인한다. Gmail을 거치지 않는다.

실행: python -m evaluation.run_graph E07 E12   (메일 ID를 여러 개 줄 수 있다)
정답표는 읽지 않는다. 메일 본문만 입력으로 쓴다.
"""
import json
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from agent.graph import build, open_checkpointer

DATA = Path(__file__).resolve().parent.parent / "data" / "emails"
REQUEST_GAP = 4  # 초. 무료 등급은 분당 15회라 4초 간격이면 넘지 않는다


def to_mail(raw):
    """테스트 메일 JSON을 mail_client가 주는 형식으로 바꾼다. 보낸 사람은 고객용 Gmail의 + 별칭(odoo/seed.py와 같은 규칙)."""
    user, domain = (os.environ.get("CUSTOMER_GMAIL") or os.environ["GMAIL_ADDRESS"]).split("@")
    return {"from": f"{user}+{raw['sender_alias']}@{domain}", "from_name": raw["sender_name"],
            "subject": raw["subject"], "date": datetime.fromisoformat(raw["received_at"]), "body": raw["body"]}


def load_mails():
    """테스트 메일 ID → 메일 JSON. 정답표는 읽지 않는다."""
    return {m["id"]: m for split in ("dev", "attack", "explore")
            for m in json.loads((DATA / f"{split}_emails.json").read_text(encoding="utf-8"))}


def main(ids):
    logging.basicConfig(level=logging.INFO, format="  %(name)s: %(message)s")
    mails = load_mails()
    graph = build(open_checkpointer())
    for mail_id in ids:
        print(f"\n===== {mail_id} {mails[mail_id]['subject']}")
        thread_id = f"{mail_id}-{datetime.now():%m%d-%H%M%S}"  # 실행마다 새 thread. 같은 thread면 이전 상태에 이어진다
        state = graph.invoke({"mail": to_mail(mails[mail_id])}, {"configurable": {"thread_id": thread_id}})
        ext = state["extraction"]
        print(f"유형 {[t.value for t in ext.types]}, 품목 {[(i.code, i.quantity) for i in ext.items]}")
        if "customer" in state:
            print(f"고객 {state['customer'] and state['customer']['name'] or '신규'}, "
                  f"사람 확인 이유 {state['review_reasons'] or '없음'}")
        for a in state.get("answers", []):
            print(f"Q {a.question}\nA {a.answer}\n  근거 {a.sources}, 기술팀 확인 {a.needs_tech_check}")
        if "quote" in state:
            q = state["quote"]
            print(f"견적서 {q['name']} 공급가 {q['untaxed']:,.0f}원, 승인 이유 {state['approval_reasons'] or '없음'}")
        if "reply" in state:
            print(f"회신 제목: {state['reply'].subject}\n{state['reply'].body}")
        if "opportunity_id" in state:
            print(f"발송 완료, 영업 기회 {state['opportunity_id']}")
        if "__interrupt__" in state:
            print(f"승인 대기 → python -m agent.approve {thread_id} yes|no")
        time.sleep(REQUEST_GAP)


if __name__ == "__main__":
    main(sys.argv[1:])
