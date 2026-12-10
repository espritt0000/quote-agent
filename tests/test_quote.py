"""승인 기준과 승인 노드 (Odoo·Gemini 0회)."""
from unittest import mock

from agent.nodes import quote as node
from agent.nodes.quote import PRICE_WORDS, approval_reasons, approve


def test_approval_reasons():
    assert approval_reasons(4_999_999, None, []) == []
    assert approval_reasons(5_000_000, None, []) == ["공급가 5,000,000원 (500만 원 이상)"]
    assert approval_reasons(1_000_000, "10%", []) == ["추가 할인 요청: 10%"]
    assert approval_reasons(1_000_000, None, ["영하 30도 가능?"]) == ["기술 질문 포함: 답변과 견적 제품이 맞는지 확인"]


def test_price_words():
    assert PRICE_WORDS.search("10% 정도 추가 할인이 가능할지") and PRICE_WORDS.search("단가를 15% 정도 낮춰 주실")
    assert not PRICE_WORDS.search("확인하시고 수락해 주세요")  # "인하"만 찾으면 "확인하"가 걸린다


def test_approve_resume_values():
    # 승인 재개 값: 명령어·API는 True/False, 대시보드는 고친 회신 (interrupt를 가짜로, LangGraph 없이)
    pending = {"approval_reasons": ["공급가 500만 원 이상"]}
    with mock.patch.object(node, "interrupt", return_value=False):
        assert approve(pending) == {"approved": False}
    with mock.patch.object(node, "interrupt", return_value={"subject": "제목", "body": "첫 문단\n\n\n둘째 문단\n\n "}):
        out = approve(pending)
        assert out["approved"] and out["reply"].paragraphs == ["첫 문단", "둘째 문단"]  # 빈 문단은 버린다
