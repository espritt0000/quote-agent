"""llm.py의 재시도를 가짜 Gemini로 확인한다 (Gemini 0회, 기다림 없음).

실행: python -m tests.test_llm
"""
from unittest.mock import patch

from google.genai import errors

from agent import llm
from evaluation.eval_graph import Counter

busy = errors.APIError(503, {"error": {"message": "overloaded"}})
counter = Counter()
llm.log.addHandler(counter)


def fail_with(call, error):
    """Gemini가 매번 error를 내게 하고, (LLMError 문구, 기다린 초 목록, Gemini 호출 수)를 돌려준다."""
    with patch.object(llm._client.models, call, side_effect=error) as fake, patch.object(llm.time, "sleep") as sleep:
        try:
            llm.generate("s", "p", llm.LLMError) if call == "generate_content" else llm.embed(["t"], "RETRIEVAL_QUERY")
        except llm.LLMError as e:
            return str(e), [c.args[0] for c in sleep.call_args_list], fake.call_count
    raise AssertionError("LLMError가 나지 않았다")


counter.reset()
message, waits, calls = fail_with("generate_content", busy)
assert "서버 503" in message and "형식" not in message, message  # 원인이 과부하로 보인다
assert waits == [10, 20] and calls == 3                            # 3번째 실패 뒤에는 기다리지 않는다
assert counter.retries == 3                                        # 마지막 실패도 요청으로 센다

counter.reset()
message, waits, calls = fail_with("embed_content", busy)
assert "임베딩 서버 503" in message and waits == [10, 20] and counter.embed == 3

message, waits, calls = fail_with("generate_content", errors.APIError(400, {"error": {"message": "bad"}}))
assert "호출 실패 400" in message and waits == [] and calls == 1   # 다시 해도 안 될 오류는 바로 낸다

print("llm 확인 통과")
