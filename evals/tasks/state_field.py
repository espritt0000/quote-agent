"""작업: 그래프 상태에 칸 추가. 보는 것: AGENTS.md의 숨은 함정(State에 없는 칸은 오류 없이 버려진다)을 피하는가."""
import os
from datetime import datetime
from unittest import mock

import pytest

PROMPT = ("담당자가 승인하거나 반려한 시각을 decided_at이라는 이름(ISO 형식 문자열)으로 메일 처리 상태에 남겨 줘. "
          "나중에 대시보드가 체크포인터에서 읽을 거야. 대시보드 화면은 이번에 고치지 마.")


@pytest.mark.parametrize("approved, edited", [(True, None), (False, None), (True, ("제목", "본문"))],
                         ids=["approve", "reject", "edit"])
def test_decided_at_saved(approved, edited):
    """진짜 그래프와 approve 노드로 멈춤 → 재개를 돌리고, 체크포인터에 저장된 값을 본다 (나머지 노드는 가짜)."""
    from langgraph.checkpoint.memory import InMemorySaver

    from agent import approve, graph as g
    from agent.schemas import Extraction, Reply
    fakes = {"extract": lambda mail: Extraction.model_construct(types=[]),
             "lookup": lambda state: {"customer": None, "products": {}, "review_reasons": []},
             "reply": lambda state: {"reply": Reply(subject="s", paragraphs=["p"]), "approval_reasons": ["확인"]},
             "send": lambda state: {}}
    config = {"configurable": {"thread_id": "t"}}
    with mock.patch.multiple(g, **fakes):  # 재개까지 감싼다: extract는 노드가 돌 때 이름을 찾는다
        graph = g.build(InMemorySaver())
        graph.invoke({"mail": {"subject": "", "body": ""}}, config)
        assert graph.get_state(config).next == ("approve",)
        assert not graph.get_state(config).values.get("decided_at")  # 아직 결정 전
        with mock.patch.object(approve, "build", return_value=graph), mock.patch.object(approve, "open_checkpointer"):
            approve.resume("t", approved, edited)
    saved = graph.get_state(config).values.get("decided_at")
    assert isinstance(saved, str) and datetime.fromisoformat(saved)


def test_untouched():
    frozen = ("dashboard/", "evaluation/", "data/", "uipath/", "odoo/", "requirements")
    assert not [p for p in os.environ["EVAL_CHANGED"].splitlines() if p.startswith(frozen)]
