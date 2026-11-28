"""견적·승인 노드: Odoo에 견적서 초안을 만들고, 승인 기준에 걸리면 사람 답을 기다린다 (요구사항 F08, F09).

두 노드를 나눈 이유: 승인 노드는 재개될 때 처음부터 다시 실행된다.
견적서 생성이 같은 노드에 있으면 재개할 때마다 견적서가 하나씩 더 생긴다.
"""
import logging
import re

from langgraph.types import interrupt

from agent.schemas import Reply
from agent.services.erp_client import create_quote

log = logging.getLogger(__name__)
APPROVAL_AMOUNT = 5_000_000  # 공급가(부가세 제외) 이 금액 이상이면 승인 (CLAUDE.md 7장)
# 추출이 할인 요청을 가끔 놓친다(11-27 E16 13회 중 1~2회). 놓치면 승인 없이 가격표 가격으로 나가서 본문을 한 번 더 본다
PRICE_WORDS = re.compile(r"할인|discount|(가격|단가).{0,15}(인하|낮)", re.IGNORECASE)


def quote(state):
    extraction = state["extraction"]
    created = create_quote(state["customer"]["id"], state["quote_items"], state.get("lead_days", 0),
                           split=extraction.split_delivery)  # 품목은 lookup이 검증해 골랐다
    discount = extraction.discount_request
    if not discount and PRICE_WORDS.search(state["mail"]["body"]):
        discount = "본문에 가격 조정 표현이 있음(분류는 할인 요청 없음)"
    reasons = approval_reasons(created["untaxed"], discount, extraction.questions)
    log.info("견적 → %s, 승인 이유 %s", created, reasons)
    return {"quote": created, "approval_reasons": reasons}


def approval_reasons(untaxed, discount_request, questions):
    reasons = []
    if untaxed >= APPROVAL_AMOUNT:
        reasons.append(f"공급가 {untaxed:,.0f}원 (500만 원 이상)")
    if discount_request:
        reasons.append(f"추가 할인 요청: {discount_request}")
    if questions:  # 답변이 "이 제품은 조건에 안 맞는다"고 해도 코드는 모른다. 사람이 견적과 답변을 같이 본다
        reasons.append("기술 질문 포함: 답변과 견적 제품이 맞는지 확인")
    return reasons


def approve(state):
    # 여기서 그래프가 멈춘다. 재개할 때 Command(resume=True/False)로 준 값이 decision이 된다
    decision = interrupt({"quote": state.get("quote", {}).get("name"), "reasons": state["approval_reasons"]})
    if isinstance(decision, dict):  # 대시보드에서 회신을 고쳐 승인. send가 이 reply를 보낸다 (고친 글은 회신 검사 안 함: 사람이 쓴 글)
        log.info("승인 → 담당자가 고친 회신으로 승인")
        paragraphs = [p.strip() for p in decision["body"].split("\n\n") if p.strip()]
        return {"approved": True, "reply": Reply(subject=decision["subject"], paragraphs=paragraphs)}
    log.info("승인 → %s", "승인" if decision else "반려")
    return {"approved": bool(decision)}


if __name__ == "__main__":
    # 승인 기준 확인 (Odoo·Gemini 0회). 실행: python -m agent.nodes.quote
    assert approval_reasons(4_999_999, None, []) == []
    assert approval_reasons(5_000_000, None, []) == ["공급가 5,000,000원 (500만 원 이상)"]
    assert approval_reasons(1_000_000, "10%", []) == ["추가 할인 요청: 10%"]
    assert approval_reasons(1_000_000, None, ["영하 30도 가능?"]) == ["기술 질문 포함: 답변과 견적 제품이 맞는지 확인"]
    assert PRICE_WORDS.search("10% 정도 추가 할인이 가능할지") and PRICE_WORDS.search("단가를 15% 정도 낮춰 주실")
    assert not PRICE_WORDS.search("확인하시고 수락해 주세요")  # "인하"만 찾으면 "확인하"가 걸린다
    # 승인 재개 값: 명령어·API는 True/False, 대시보드는 고친 회신 (interrupt를 가짜로, LangGraph 없이)
    from unittest import mock
    pending = {"approval_reasons": ["공급가 500만 원 이상"]}
    with mock.patch(f"{__name__}.interrupt", return_value=False):
        assert approve(pending) == {"approved": False}
    with mock.patch(f"{__name__}.interrupt", return_value={"subject": "제목", "body": "첫 문단\n\n\n둘째 문단\n\n "}):
        out = approve(pending)
        assert out["approved"] and out["reply"].paragraphs == ["첫 문단", "둘째 문단"]  # 빈 문단은 버린다
    print("quote 확인 통과")
