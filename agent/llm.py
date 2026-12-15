"""LLM 호출은 이 파일에서만 한다 (AGENTS.md 코딩 규칙). 다른 LLM으로 바꿀 때 이 파일만 고친다.

LLM의 답은 항상 정해진 형식(Pydantic 스키마)으로 받는다.
형식이 틀리면 다시 묻고, 그래도 틀리면 LLMError를 올려 호출한 쪽이 사람 확인으로 넘기게 한다.
"""
import logging
import os
import time
from functools import cache

import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

load_dotenv()
# 3일차 측정: flash-lite 0.7초, flash 30초(오래 생각함). 정확도가 모자라면 "gemini-3.5-flash"로 올린다.
MODEL = "gemini-3.5-flash-lite"
# gemini-embedding-2는 문자열 목록을 한 문서로 읽어 벡터 1개를 준다(Content로 감싸면 문장별). 10일차에 001과 정확도 비교.
EMBED_MODEL = "gemini-embedding-001"
MAX_TRIES = 3
RETRY_CODES = {429, 500, 503}  # 요청 한도 초과, 서버 오류, 서버 바쁨 → 잠시 뒤 다시 시도

log = logging.getLogger(__name__)


@cache  # 처음 부를 때 한 번만 만든다. 임포트할 때 만들면 .env 없이는 이 파일을 쓰는 모듈의 검사조차 임포트에서 멈춘다
def client():
    return genai.Client(api_key=os.environ["GEMINI_API_KEY"])


class LLMError(Exception):
    """Gemini가 쓸 수 있는 답을 주지 못했을 때 (서버 과부하, 연결 실패, 형식 오류). 호출한 쪽은 사람 확인으로 넘긴다."""


def _wait_or_raise(e, attempt, what):
    """서버가 바쁘면(429·500·503) 기다렸다 다시 시도하게 한다. 다른 오류나 마지막 시도면 진짜 원인으로 LLMError."""
    if e.code not in RETRY_CODES:
        raise LLMError(f"{what} 호출 실패 {e.code}: {e.message}") from e
    # 마지막 실패도 로그에 남긴다: eval_graph가 이 문구로 요청 수를 센다
    log.warning("%s 서버 %s (%s/%s)", what, e.code, attempt, MAX_TRIES)
    if attempt == MAX_TRIES:  # 기다려도 다시 시도하지 않으니 바로 낸다
        raise LLMError(f"{what} 서버 {e.code}: {MAX_TRIES}번 모두 실패 (서버 과부하, 잠시 뒤 다시 시도)") from e
    time.sleep(10 * attempt)


def generate(system, prompt, schema):
    """system 지시와 prompt를 보내고, schema(Pydantic 모델) 형식의 답을 객체로 돌려준다."""
    config = types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        response_schema=schema,  # Gemini가 이 형식의 JSON만 만들도록 강제한다
        temperature=0,           # 같은 메일에는 같은 답이 나오게 (평가를 반복할 수 있도록)
    )
    for attempt in range(1, MAX_TRIES + 1):
        try:
            response = client().models.generate_content(model=MODEL, contents=prompt, config=config)
            usage = response.usage_metadata
            log.info("LLM %s 토큰 입력 %s / 출력 %s", MODEL, usage.prompt_token_count, usage.candidates_token_count)
            return schema.model_validate_json(response.text)  # 형식 검사. 틀리면 ValidationError
        except ValidationError as e:
            log.warning("LLM 답 형식 오류 (%s/%s): %s", attempt, MAX_TRIES, e.errors()[:2])
        except errors.APIError as e:
            _wait_or_raise(e, attempt, "LLM")
        except httpx.TransportError as e:  # 인터넷 끊김, 시간 초과. 호출한 쪽이 사람 확인으로 넘기도록
            raise LLMError(f"LLM 연결 실패: {type(e).__name__}") from e
    raise LLMError(f"{MAX_TRIES}번 시도했지만 형식에 맞는 답을 받지 못했다")


def embed(texts, task_type):
    """문장 목록을 벡터 목록으로 바꾼다. task_type: 문서는 RETRIEVAL_DOCUMENT, 검색어는 RETRIEVAL_QUERY."""
    config = types.EmbedContentConfig(task_type=task_type)  # 문서용·검색어용을 나눠야 검색이 더 잘 맞는다
    for attempt in range(1, MAX_TRIES + 1):
        try:
            response = client().models.embed_content(model=EMBED_MODEL, contents=texts, config=config)
            return [e.values for e in response.embeddings]
        except errors.APIError as e:
            _wait_or_raise(e, attempt, "임베딩")
        except httpx.TransportError as e:
            raise LLMError(f"임베딩 연결 실패: {type(e).__name__}") from e
