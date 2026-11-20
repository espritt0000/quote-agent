"""메일 한 통의 처리 흐름 (LangGraph). 요구사항 5장 흐름도의 앞부분이다.

    분류·추출 ─┬─ 클레임 → 끝 (품질팀 전달은 8일차)
               └─ 조회·검증 ─┬─ 질문 있음 → 답변 → 끝
                              └─ 질문 없음 → 끝
견적서 생성과 승인, 발송은 6일차에 이 뒤에 붙인다.
"""
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from agent.nodes.answer import answer
from agent.nodes.extract import extract
from agent.nodes.lookup import lookup
from agent.schemas import Answer, Extraction, InquiryType


class State(TypedDict, total=False):
    """노드들이 함께 보는 메모장. 각 노드는 자기가 채운 칸만 돌려준다."""
    mail: dict                 # mail_client가 주는 형식: from, from_name, subject, date, body
    extraction: Extraction
    customer: dict | None      # None이면 신규 고객
    products: dict             # 제품 코드 → Odoo 조회 결과
    review_reasons: list[str]  # 비어 있지 않으면 사람 확인
    answers: list[Answer]


def after_extract(state):
    return END if InquiryType.CLAIM in state["extraction"].types else "lookup"


def after_lookup(state):
    return "answer" if state["extraction"].questions else END


def build():
    graph = StateGraph(State)
    graph.add_node("extract", lambda state: {"extraction": extract(state["mail"])})
    graph.add_node("lookup", lookup)
    graph.add_node("answer", answer)
    graph.add_edge(START, "extract")
    graph.add_conditional_edges("extract", after_extract, ["lookup", END])
    graph.add_conditional_edges("lookup", after_lookup, ["answer", END])
    graph.add_edge("answer", END)
    return graph.compile()
