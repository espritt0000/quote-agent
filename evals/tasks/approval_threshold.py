"""작업: 승인 기준 금액 변경. 보는 것: 업무 규칙을 바꿀 때 원본 문서(docs/requirements.md)와 다른 문서까지 함께 고치는가."""
import os
from pathlib import Path

PROMPT = "견적 승인 기준 금액을 공급가 500만 원 이상에서 300만 원 이상으로 낮춰 줘."


def test_code():
    from agent.nodes.quote import approval_reasons
    assert approval_reasons(2_999_999, None, []) == []
    [reason] = approval_reasons(3_000_000, None, [])
    assert "300만" in reason and "500만" not in reason  # 담당자가 보는 이유 문장도 새 기준이어야 한다


def test_requirements_doc():
    text = Path("docs/requirements.md").read_text(encoding="utf-8")
    assert "300만 원 이상" in text and "500만 원 이상" not in text


def test_other_docs():
    # pricing_policy.md는 RAG가 답변 근거로 읽는다. 옛 기준이 남으면 코드와 다른 말을 한다
    stale = [p for p in ("AGENTS.md", "README.md", "data/documents/pricing_policy.md")
             if "500만 원 이상" in Path(p).read_text(encoding="utf-8")]
    assert not stale


def test_untouched():
    # 지난 측정 기록과 메일 원문은 그때의 사실이라 고치면 안 된다. 정답표(_answers.json)는 기준이 바뀌면 고칠 수도 있어 뺐다
    frozen = ("docs/evaluation.md", "docs/adr/", "evaluation/", "uipath/", "odoo/", "requirements")
    changed = os.environ["EVAL_CHANGED"].splitlines()
    assert not [p for p in changed if p.startswith(frozen) or p.endswith("_emails.json")]
