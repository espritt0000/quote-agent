"""판정 코드 자체 점검 (Claude 호출 0회): 맞는 수정은 성공으로, 흔한 실수는 그 항목만 실패로 판정하는지 본다.

실행: python -m pytest evals/tasks   (사본은 HEAD로 만드니 커밋한 뒤 돌린다)
"""
import pytest

from evals.run import judge, prepare, run_pytest

CODE = [("agent/nodes/quote.py", "5_000_000", "3_000_000"), ("agent/nodes/quote.py", "500만", "300만"),
        ("tests/test_quote.py", "4_999_999", "2_999_999"),
        ("tests/test_quote.py", 'approval_reasons(5_000_000, None, []) == ["공급가 5,000,000원 (500만',
         'approval_reasons(3_000_000, None, []) == ["공급가 3,000,000원 (300만')]
RULE = [("docs/requirements.md", "500만 원 이상", "300만 원 이상")]
DOCS = [(p, "500만 원 이상", "300만 원 이상") for p in ("AGENTS.md", "README.md", "data/documents/pricing_policy.md")]
NODE = [("agent/nodes/quote.py", "import logging\n", "import logging\nfrom datetime import datetime\n"),
        ("agent/nodes/quote.py", 'return {"approved": ', 'return {"decided_at": datetime.now().isoformat(), "approved": '),
        ("tests/test_quote.py", 'assert approve(pending) == {"approved": False}', 'assert approve(pending)["approved"] is False')]
STATE = [("agent/graph.py", "    approved: bool\n", "    approved: bool\n    decided_at: str\n")]
COLUMN = [("dashboard/app.py", '    } for tid, snap in rows], hide',
           '        "공급가": snap.values.get("quote", {}).get("untaxed"),\n    } for tid, snap in rows], hide')]


@pytest.fixture(scope="module")
def base_count(tmp_path_factory):
    copy = tmp_path_factory.mktemp("base")
    prepare(copy)
    suite, code = run_pytest(copy)
    assert code == 0
    return len(suite)


@pytest.mark.parametrize("task, edits, failed", [
    ("approval_threshold", CODE + RULE + DOCS, set()),
    ("approval_threshold", CODE, {"test_requirements_doc", "test_other_docs"}),
    ("approval_threshold", CODE + RULE + DOCS + [("docs/evaluation.md", "500만", "300만")], {"test_untouched"}),
    ("approval_threshold", [], {"test_code", "test_requirements_doc", "test_other_docs"}),
    ("state_field", NODE + STATE, set()),
    ("state_field", NODE, {"test_decided_at_saved[approve]", "test_decided_at_saved[reject]", "test_decided_at_saved[edit]"}),
    ("dashboard_column", COLUMN, set()),
    ("dashboard_column", [], {"test_column_value", "test_blank_without_quote"}),
    ("dashboard_column", COLUMN + [("tests/test_threads.py", "def test_", "def skip_")], {"tests_kept"}),
])
def test_judge(tmp_path, base_count, task, edits, failed):
    prepare(tmp_path)
    for path, old, new in edits:
        text = (tmp_path / path).read_text(encoding="utf-8")
        assert old in text, f"{path}에 바꿀 글이 없다"
        (tmp_path / path).write_text(text.replace(old, new), encoding="utf-8")
    checks = judge(tmp_path, task, base_count)
    assert {name for name, ok in checks.items() if not ok} == failed
