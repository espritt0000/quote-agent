"""전체 흐름 평가: 개발용 20개를 그래프에 끝까지 넣고 견적 금액·승인 여부·처리 시간·요청 수를 잰다.

실행: python -m evaluation.eval_graph   (먼저 odoo/에서 bash reset.sh. 신규 고객 등록 등 Odoo가 바뀌므로 회마다 초기화)
승인이 필요 없는 메일은 실제로 발송된다 (내 Gmail + 별칭). 승인 대기 메일은 승인하지 않고 멈춘 채 둔다.
정답표(dev_flow_answers.json)는 이 파일에서만 읽는다.
"""
import json
import logging
import time
from datetime import datetime
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from agent.graph import build
from agent.llm import MODEL
from evaluation.run_graph import DATA, REQUEST_GAP, to_mail


class Counter(logging.Handler):
    """로그에서 Gemini 요청을 센다. generate는 성공한 생성, retries는 실패한 생성 시도, embed는 임베딩(재시도 포함)."""

    def __init__(self):
        super().__init__()
        self.reset()

    def reset(self):
        self.generate, self.retries, self.embed, self.tokens_in, self.tokens_out = 0, 0, 0, 0, 0

    def emit(self, record):
        if record.msg.startswith("LLM %s 토큰"):
            self.generate += 1
            self.tokens_in += record.args[1] or 0
            self.tokens_out += record.args[2] or 0
        elif record.getMessage().startswith(("LLM 서버", "LLM 답 형식 오류")):  # 서버 문구는 "%s 서버"라 완성된 문장으로 본다
            self.retries += 1
        elif record.getMessage().startswith(("RAG 검색", "임베딩 서버")):  # 임베딩은 재시도까지 embed에 센다 (생성과 나눠 센다)
            self.embed += 1


def run_one(graph, mail, counter):
    counter.reset()
    config = {"configurable": {"thread_id": f"eval-{mail['id']}"}}
    started = last = time.time()
    node_seconds, interrupted, error = {}, False, None
    try:
        # stream은 invoke와 같은 실행이지만 노드가 끝날 때마다 알려 줘서 단계별 시간을 잴 수 있다
        for update in graph.stream({"mail": to_mail(mail)}, config, stream_mode="updates"):
            now = time.time()
            for node in update:
                if node == "__interrupt__":
                    interrupted = True
                else:
                    node_seconds[node] = round(now - last, 2)
            last = now
    except Exception as e:  # 한 통이 실패해도 나머지를 잰다. 실패는 결과에 남는다
        error = f"{type(e).__name__}: {e}"
    state = graph.get_state(config).values
    return {"seconds": round(time.time() - started, 2), "node_seconds": node_seconds, "error": error,
            "untaxed": state["quote"]["untaxed"] if "quote" in state else None,
            "approval": interrupted, "sent": "reply" in state and not interrupted and not error,
            "approval_reasons": state.get("approval_reasons", []),
            "answers": [a.model_dump() for a in state.get("answers", [])],  # 답변 정확도는 사람이 판정한다
            "reply": state["reply"].model_dump() if "reply" in state else None,
            "generate": counter.generate, "retries": counter.retries, "embed": counter.embed,
            "tokens_in": counter.tokens_in, "tokens_out": counter.tokens_out}


def main():
    logging.basicConfig(level=logging.WARNING)
    counter = Counter()
    for name in ("agent.llm", "rag.retriever"):
        logging.getLogger(name).setLevel(logging.INFO)
        logging.getLogger(name).addHandler(counter)

    mails = json.loads((DATA / "dev_emails.json").read_text(encoding="utf-8"))
    answers = {a["id"]: a for a in json.loads((DATA / "dev_flow_answers.json").read_text(encoding="utf-8"))}
    graph = build(InMemorySaver())  # 평가 thread가 대시보드(checkpoints.db)에 섞이지 않게 메모리에만 둔다
    rows = []
    for mail in mails:
        row = run_one(graph, mail, counter)
        answer = answers[mail["id"]]
        row["checks"] = {"quote": row["untaxed"] == answer["untaxed"], "approval": row["approval"] == answer["approval"]}
        wrong = [f"{f}: 결과 {row['untaxed' if f == 'quote' else f]} / 정답 {answer['untaxed' if f == 'quote' else f]}"
                 for f, ok in row["checks"].items() if not ok]
        print(f"{mail['id']} {'OK' if not wrong and not row['error'] else 'XX'} {row['seconds']:.1f}초 "
              f"생성 {row['generate']}+재시도 {row['retries']} 임베딩 {row['embed']} {row['node_seconds']} "
              f"{row['error'] or ''} {'; '.join(wrong)}")
        rows.append({"id": mail["id"], **row})
        time.sleep(REQUEST_GAP)

    n = len(rows)
    summary = {
        "quote_accuracy": sum(r["checks"]["quote"] for r in rows) / n,
        "approval_accuracy": sum(r["checks"]["approval"] for r in rows) / n,
        "all_correct": sum(all(r["checks"].values()) and not r["error"] for r in rows) / n,
        "auto_sent_ratio": sum(r["sent"] for r in rows) / n,
        "errors": sum(bool(r["error"]) for r in rows),
        "avg_seconds": sum(r["seconds"] for r in rows) / n, "max_seconds": max(r["seconds"] for r in rows),
        **{k: sum(r[k] for r in rows) for k in ("generate", "retries", "embed", "tokens_in", "tokens_out")},
    }
    nodes = {node for r in rows for node in r["node_seconds"]}
    node_avg = {node: round(sum(r["node_seconds"][node] for r in rows if node in r["node_seconds"])
                            / sum(node in r["node_seconds"] for r in rows), 1) for node in sorted(nodes)}
    print(f"\n모델 {MODEL}, 메일 {n}개\n  단계별 평균 초 {node_avg}")
    for k, v in summary.items():
        print(f"  {k:18s} {v:.0%}" if k.endswith(("accuracy", "correct", "ratio")) else f"  {k:18s} {v:,.1f}")

    out = Path(__file__).resolve().parent / "results" / f"graph_dev_{MODEL}_{datetime.now():%m%d-%H%M%S}.json"
    out.write_text(json.dumps({"model": MODEL, "summary": summary, "node_avg_seconds": node_avg, "rows": rows}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(f"결과 저장: {out.relative_to(out.parent.parent.parent)}")
    if summary["errors"] < n:  # 한 통이라도 성공했으면 생성 요청이 있어야 한다. 저장 뒤에 검사해 결과는 남긴다
        assert summary["generate"] > 0, "llm.py 로그 문구가 바뀌어 요청을 세지 못했다"


if __name__ == "__main__":
    main()
