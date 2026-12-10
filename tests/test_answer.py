"""답변 노드에서 코드가 막는 규칙 (LLM과 검색은 가짜, 요청 0회)."""
from unittest import mock

from agent.nodes import answer as node
from agent.nodes.answer import TECH_CHECK, answer
from agent.schemas import Answer, Answers, Extraction

HIT = {"source": "a.md", "section": "인증", "text": "KC 보유", "distance": 0.2}
OK = Answer(question="q1", answer="KC 있습니다", sources=["a.md / 인증"], needs_tech_check=False)
FAKE = Answer(question="q1", answer="UL 있습니다", sources=["a.md / UL"], needs_tech_check=False)


def run(questions, fake_answers, types=("기술 문의",), products=None):
    """(answer 노드 결과, 검색어 목록)"""
    extraction = Extraction(types=list(types), company=None, contact_name=None, items=[], desired_date=None,
                            questions=questions, discount_request=None, language="ko", confidence=1.0)
    with mock.patch.object(node, "search", return_value=[HIT]) as fake_search, \
         mock.patch.object(node, "generate", return_value=Answers(answers=fake_answers)):
        out = answer({"extraction": extraction, "customer": None, "review_reasons": [], "notices": [],
                      "products": products or {}})
    return out, [c.args[0] for c in fake_search.call_args_list]


def test_grounded_answer_kept():
    assert run(["q1"], [OK])[0]["answers"][0].answer == "KC 있습니다"


def test_unknown_source_replaced():
    made_up = run(["q1"], [FAKE])[0]["answers"][0]  # 받은 적 없는 근거 → 문장까지 안내문으로
    assert made_up.needs_tech_check and made_up.answer == TECH_CHECK["ko"]


def test_missing_answer_needs_review():
    assert "답 누락" in run(["q1", "q2"], [OK])[0]["review_reasons"][0]


def test_document_notices_without_questions():
    # 질문이 없어도 단종품·클레임이면 문서 안내를 붙인다 (LLM은 부르지 않는다)
    gone, _ = run([], [], types=["견적"], products={"TS-150": {"sellable": False}, "TS-200": {"sellable": True}})
    assert gone == {"answers": [], "notices": ["문서 [a.md / 인증]: KC 보유"]}
    assert len(run([], [], types=["클레임"])[0]["notices"]) == 1  # 가짜 검색은 조각 1개만 준다
    assert run([], [], types=["견적"])[0]["notices"] == []


def test_queries():
    # 12-07: 질문은 코드 없이 검색하고, 문의 제품 사양은 따로 검색한다
    _, searched = run(["q1"], [OK], products={"TS-200": {"sellable": True, "name": "산업용 온도센서"}})
    assert searched == ["q1", "TS-200 산업용 온도센서 사양"]
