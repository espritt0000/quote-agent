"""llm.py의 재시도를 가짜 Gemini로 확인한다 (Gemini 0회, 기다림 없음)."""
from unittest.mock import patch

import pytest
from google.genai import errors

from agent import llm
from evaluation.eval_graph import Counter

BUSY = errors.APIError(503, {"error": {"message": "overloaded"}})


@pytest.fixture
def counter():
    """eval_graph가 로그로 요청 수를 세는 방식 그대로 센다."""
    c = Counter()
    llm.log.addHandler(c)
    yield c
    llm.log.removeHandler(c)


def fail_with(call, error):
    """Gemini가 매번 error를 내게 하고, (LLMError 문구, 기다린 초 목록, Gemini 호출 수)를 돌려준다."""
    with patch.object(llm.client().models, call, side_effect=error) as fake, patch.object(llm.time, "sleep") as sleep:
        with pytest.raises(llm.LLMError) as e:
            llm.generate("s", "p", llm.LLMError) if call == "generate_content" else llm.embed(["t"], "RETRIEVAL_QUERY")
    return str(e.value), [c.args[0] for c in sleep.call_args_list], fake.call_count


def test_generate_busy(counter):
    message, waits, calls = fail_with("generate_content", BUSY)
    assert "서버 503" in message and "형식" not in message  # 원인이 과부하로 보인다
    assert waits == [10, 20] and calls == 3                  # 3번째 실패 뒤에는 기다리지 않는다
    assert counter.retries == 3                              # 마지막 실패도 요청으로 센다


def test_embed_busy(counter):
    message, waits, _ = fail_with("embed_content", BUSY)
    assert "임베딩 서버 503" in message and waits == [10, 20] and counter.embed == 3


def test_no_retry_on_client_error():
    message, waits, calls = fail_with("generate_content", errors.APIError(400, {"error": {"message": "bad"}}))
    assert "호출 실패 400" in message and waits == [] and calls == 1  # 다시 해도 안 될 오류는 바로 낸다
