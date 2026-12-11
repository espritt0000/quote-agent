"""회신 검사 규칙과 회신 노드 (Gemini 0회, 가짜 LLM)."""
from unittest import mock

import pytest

from agent.nodes import reply as node
from agent.nodes.reply import CLAIM_RULES, SYSTEM, UNRELATED, check_reply, reply
from agent.schemas import Extraction, InquiryType, Reply

FACTS = "견적서 번호: S00009\n- 온도센서 (TS-200) 400개\n  답변: 측정 범위는 -40 ~ 125℃입니다."
ASK = Extraction(types=["할인 요청"], company=None, contact_name=None, items=[], desired_date=None,
                 questions=[], discount_request="5% 추가 할인", language="ko", confidence=1.0)
BASE = {"extraction": ASK, "customer": {"name": "대한물산"}, "products": {}, "notices": [], "review_reasons": []}


def test_body_joins_paragraphs():
    assert Reply(subject="s", paragraphs=["인사", "안내"]).body == "인사\n\n안내"  # 문단은 빈 줄로 잇는다


def test_clean_reply_passes():
    ok = Reply(subject="[세움테크] S00009 견적서", paragraphs=["TS-200 400개 견적서를 첨부합니다. 측정 범위는 -40 ~ 125℃입니다."])
    assert check_reply(ok, FACTS) == []


def test_unsupported_numbers_and_banned_words():
    bad = Reply(subject="견적", paragraphs=["1,200,000원에 드리며 5% 할인과 케이블 무료 제공, 12월 3일 납품"])
    assert check_reply(bad, FACTS) == ["회신에 근거 없는 숫자: 1,200,000", "회신에 근거 없는 숫자: 5",
                                      "회신에 근거 없는 숫자: 12", "회신에 근거 없는 숫자: 3",
                                      "회신에 금지 표현: 할인", "회신에 금지 표현: 무료"]
    assert check_reply(Reply(subject="Quote", paragraphs=["Free shipping, works in a freezer"]), FACTS) == \
        ["회신에 금지 표현: Free"]  # freezer는 걸리지 않는다


def test_customer_numbers_are_not_evidence():
    asked = FACTS + "\n- 질문: 개당 9,000원 맞죠?\n  답변: 기술팀 확인 후 다시 안내드리겠습니다."
    assert check_reply(Reply(subject="견적", paragraphs=["문의하신 개당 9,000원으로 진행합니다."]), asked) == \
        ["회신에 근거 없는 숫자: 9,000"]  # 고객이 질문에 쓴 숫자는 근거가 아니다
    named = "고객사: ABC 1000000\n담당자: 김 777\n" + FACTS
    assert check_reply(Reply(subject="견적", paragraphs=["1000000원, 777"]), named) == \
        ["회신에 근거 없는 숫자: 1000000", "회신에 근거 없는 숫자: 777"]  # 메일에서 뽑은 이름 속 숫자도 근거가 아니다


def test_date_formats_match():
    dated = FACTS + "\n- TS-200 500개: 나머지는 생산 후 2026-12-08 출고 가능"
    assert check_reply(Reply(subject="견적", paragraphs=["12월 8일 출고 가능합니다."]), dated) == []


@pytest.mark.parametrize("empty", [[], ["", "  "]])
def test_empty_body(empty):
    assert check_reply(Reply(subject="견적", paragraphs=empty), FACTS) == ["회신 본문이 비어 있음"]


def test_discount_without_quote_needs_approval():
    with mock.patch.object(node, "generate", return_value=Reply(subject="회신", paragraphs=["문의 감사합니다."])):
        assert reply(BASE)["approval_reasons"] == ["추가 할인 요청: 5% 추가 할인"]
        quoted = {**BASE, "quote": {"name": "S00009"}, "quote_items": [], "approval_reasons": ["추가 할인 요청: 5% 추가 할인"]}
        assert reply(quoted)["approval_reasons"] == ["추가 할인 요청: 5% 추가 할인"]  # quote 노드가 붙였으면 한 번만


@pytest.mark.parametrize("types, expected", [([InquiryType.CLAIM], SYSTEM + CLAIM_RULES), ([InquiryType.TECH], SYSTEM)])
def test_claim_rules_only_for_claims(types, expected):
    with mock.patch.object(node, "generate", return_value=Reply(subject="회신", paragraphs=["감사합니다."])) as llm:
        reply({**BASE, "extraction": ASK.model_copy(update={"types": types, "discount_request": None})})
        assert llm.call_args.args[0] == expected


def test_unrelated_mail_uses_fixed_text():
    # 관계없는 메일은 LLM을 부르지 않는다 (고객 정보가 없어도 된다)
    spam = {"extraction": ASK.model_copy(update={"types": [], "discount_request": None, "language": "en"}),
            "customer": None, "review_reasons": ["견적·문의와 관계없는 메일"]}
    with mock.patch.object(node, "generate") as llm:
        out = reply(spam)
        assert llm.call_count == 0 and out["reply"] is UNRELATED["en"]
        assert out["approval_reasons"] == ["견적·문의와 관계없는 메일"]
    assert all(check_reply(r, "") == [] for r in UNRELATED.values())  # 고정 문장도 회신 검사에 안 걸린다
