"""메일 한 통의 처리 흐름 (LangGraph). 요구사항 5장 흐름도의 앞부분이다.

    분류·추출 ─┬─ 클레임 → 끝 (품질팀 전달은 8일차)
               └─ 조회·검증 ─(질문 있으면 답변)─┬─ 견적 문의이고 사람 확인 이유 없음 → 견적
                                                 └─ 그 밖 → 끝
    견적 → 회신 작성·검사 ─┬─ 승인 이유 있음 → 승인(멈춤) ─┬─ 승인 → 발송·CRM 기록 → 끝
                            │                               └─ 반려 → 끝 (담당자가 Odoo에서 고친다)
                            └─ 승인 이유 없음 → 발송·CRM 기록 → 끝
"""
import sqlite3
from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from agent.nodes.answer import answer
from agent.nodes.extract import extract
from agent.nodes.lookup import lookup
from agent.nodes.quote import approve, quote
from agent.nodes.reply import reply
from agent.nodes.send import send
from agent.schemas import Answer, Extraction, InquiryType, Reply

CHECKPOINT_DB = Path(__file__).resolve().parent.parent / "output" / "checkpoints.db"
# 체크포인트에서 되살릴 수 있는 우리 타입. 목록 밖 타입은 객체로 만들지 않는다 (파일 변조 시 코드 실행 방지)
SAFE_TYPES = [("agent.schemas", name) for name in ("InquiryType", "Item", "Extraction", "Answer", "Reply")]


class State(TypedDict, total=False):
    """노드들이 함께 보는 메모장. 각 노드는 자기가 채운 칸만 돌려준다."""
    mail: dict                 # mail_client가 주는 형식: from, from_name, subject, date, body
    extraction: Extraction
    customer: dict | None      # None이면 신규 고객
    products: dict             # 제품 코드 → Odoo 조회 결과
    review_reasons: list[str]  # 비어 있지 않으면 사람 확인
    answers: list[Answer]
    quote: dict                # Odoo 견적서: id, name, untaxed, tax, total
    approval_reasons: list[str]
    reply: Reply
    approved: bool
    opportunity_id: int


def after_extract(state):
    return END if InquiryType.CLAIM in state["extraction"].types else "lookup"


def after_lookup(state):
    return "answer" if state["extraction"].questions else to_quote(state)


def to_quote(state):
    can_quote = InquiryType.QUOTE in state["extraction"].types and not state["review_reasons"]
    return "quote" if can_quote else END


def after_reply(state):
    return "approve" if state["approval_reasons"] else "send"


def after_approve(state):
    return "send" if state["approved"] else END


def open_checkpointer(path=CHECKPOINT_DB):
    """승인 대기 상태를 파일에 저장하는 체크포인터. 다른 프로세스(승인 명령, 대시보드)에서 이어 갈 수 있다."""
    path.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)  # SqliteSaver가 자체 잠금을 쓴다 (공식 예제)
    return SqliteSaver(conn, serde=JsonPlusSerializer(allowed_msgpack_modules=SAFE_TYPES))


def build(checkpointer=None):
    graph = StateGraph(State)
    graph.add_node("extract", lambda state: {"extraction": extract(state["mail"])})
    graph.add_node("lookup", lookup)
    graph.add_node("answer", answer)
    graph.add_node("quote", quote)
    graph.add_node("reply", reply)
    graph.add_node("approve", approve)
    graph.add_node("send", send)
    graph.add_edge(START, "extract")
    graph.add_conditional_edges("extract", after_extract, ["lookup", END])
    graph.add_conditional_edges("lookup", after_lookup, ["answer", "quote", END])
    graph.add_conditional_edges("answer", to_quote, ["quote", END])
    graph.add_edge("quote", "reply")
    graph.add_conditional_edges("reply", after_reply, ["approve", "send"])
    graph.add_conditional_edges("approve", after_approve, ["send", END])
    graph.add_edge("send", END)
    return graph.compile(checkpointer=checkpointer)
