"""메일 한 통의 처리 흐름 (LangGraph). 요구사항 4장 업무 흐름.

    분류·추출 → 조회·검증 ─(유형 없음: 광고·제휴 등 → 바로 회신(고정 문장, 승인))
                         ─(신규 고객이면 등록)─(질문·단종품·클레임이면 문서 검색·답변)─┐
      ┌──────────────────────────────────────────────────────────────────────────────┘
      ├─ 견적 문의이고 사람 확인 이유 없고 견적할 품목 있음 → 견적 ─┐
      └─ 그 밖 (기술 문의만, 납기만, 수량 누락, 단종품, 클레임 등) ───┴→ 회신 작성·검사
    회신 ─┬─ 승인 이유 있음 → 승인(멈춤) ─┬─ 승인 → 발송 → 끝
          │                               └─ 반려 → 끝 (담당자가 Odoo에서 고친다)
          └─ 승인 이유 없음 → 발송 → 끝   (견적서가 있으면 견적서 발송·CRM 기록, 없으면 메일만)
사람 확인 이유(review_reasons)가 있으면 견적서를 만들지 않고, 회신은 승인을 거친다.
흐름(노드, 분기)을 바꾸면 docs/architecture.svg도 고치고 PNG를 다시 만든다 (docs/design.md "그림 고치기").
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
from agent.nodes.register import register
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
    customer: dict | None      # None이면 신규 고객 → register가 등록
    products: dict             # 제품 코드 → Odoo 조회 결과
    review_reasons: list[str]  # 비어 있지 않으면 견적서를 만들지 않고 회신은 승인
    quote_items: list          # 견적서에 넣을 (제품 id, 수량). lookup이 검증해 고른다
    lead_days: int             # 주문 확정 후 전체가 준비되기까지 날 수. 견적서 품목 리드타임으로 넣는다
    notices: list[str]         # 회신에 넣을 안내 (납기, 최소 주문 수량, 결제 조건, 문서 근거)
    answers: list[Answer]
    quote: dict                # Odoo 견적서: id, name, untaxed, tax, total
    approval_reasons: list[str]
    reply: Reply
    approved: bool
    opportunity_id: int


def after_lookup(state):
    if not state["extraction"].types:  # 광고·제휴 제안 등: 등록·답변 없이 고정 문장 회신을 사람이 판단 (lookup이 승인 이유)
        return "reply"
    return "register" if state["customer"] is None else to_answer(state)


def to_answer(state):
    extraction = state["extraction"]
    discontinued = any(not p["sellable"] for p in state["products"].values())
    needs_docs = extraction.questions or discontinued or InquiryType.CLAIM in extraction.types
    return "answer" if needs_docs else to_quote(state)


def to_quote(state):
    can_quote = (InquiryType.QUOTE in state["extraction"].types and not state["review_reasons"]
                 and state["quote_items"])
    return "quote" if can_quote else "reply"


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
    graph.add_node("register", register)
    graph.add_node("answer", answer)
    graph.add_node("quote", quote)
    graph.add_node("reply", reply)
    graph.add_node("approve", approve)
    graph.add_node("send", send)
    graph.add_edge(START, "extract")
    graph.add_edge("extract", "lookup")  # 클레임도 고객을 찾아 접수 확인 회신을 보낸다
    graph.add_conditional_edges("lookup", after_lookup, ["register", "answer", "quote", "reply"])
    graph.add_conditional_edges("register", to_answer, ["answer", "quote", "reply"])
    graph.add_conditional_edges("answer", to_quote, ["quote", "reply"])
    graph.add_edge("quote", "reply")
    graph.add_conditional_edges("reply", after_reply, ["approve", "send"])
    graph.add_conditional_edges("approve", after_approve, ["send", END])
    graph.add_edge("send", END)
    return graph.compile(checkpointer=checkpointer)
