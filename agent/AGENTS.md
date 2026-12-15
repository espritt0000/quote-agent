# agent/ 안내

메일 한 통을 처리하는 LangGraph 그래프와 외부 연결입니다. 전체 구조는 [../ARCHITECTURE.md](../ARCHITECTURE.md), 공통 규칙은 [../AGENTS.md](../AGENTS.md).

## 맡은 일 (Purpose)

메일 한 통의 처리 흐름(LangGraph 그래프, `graph.py`), 단계별 노드(`nodes/`), 외부 서비스 연결(`services/`), LLM 연결(`llm.py`), 입구(`api.py`, `run_inbox.py`), 승인 재개(`approve.py`), 납기 재확인(`recheck.py`).

## 다른 폴더와의 연결 (Dependencies)

- 부르는 곳: `rag.retriever`(answer 노드), `dashboard.threads`(`api.py`·`run_inbox.py`가 상태 판정·알림 문장을 같이 씀)
- 불리는 곳: `dashboard`, `rag`(`llm.embed`), `evaluation`, `tests`는 import로, `uipath`는 HTTP `POST /mails`로
- 외부: Gemini(`llm.py`), Odoo JSON-2 API·Gmail IMAP·Discord 웹훅(`services/`)

## 노드 순서 (Workflow)

`graph.py`의 `build()`: `extract → lookup → (register) → (answer) → (quote) → reply → (approve) → send`. 괄호는 조건이 맞을 때만 거칩니다(분기 함수 `after_lookup`, `to_answer`, `to_quote`, `after_reply`, `after_approve`).

| 노드 | 파일 | 하는 일 | 채우는 State 칸 | 외부 호출 |
|---|---|---|---|---|
| extract | `nodes/extract.py` | 분류·추출 | `extraction` | Gemini |
| lookup | `nodes/lookup.py` | 고객·제품 조회, 사람 확인 이유, 견적 품목·납기 안내 | `customer`, `products`, `review_reasons`, `quote_items`, `lead_days`, `notices` | Odoo |
| register | `nodes/register.py` | 신규 고객 등록 | `customer`, `notices` | Odoo |
| answer | `nodes/answer.py` | 질문마다 RAG 검색 후 근거 있는 답 | `answers`, `review_reasons`, `notices` | Chroma, Gemini |
| quote | `nodes/quote.py` `quote()` | Odoo 견적서 초안, 승인 이유 계산 | `quote`, `approval_reasons` | Odoo |
| reply | `nodes/reply.py` | 회신 작성과 검사(근거 없는 숫자, 할인·무료) | `reply`, `approval_reasons` | Gemini |
| approve | `nodes/quote.py` `approve()` | `interrupt`로 멈춰 사람 답을 기다림 | `approved`, 대시보드에서 고쳤으면 `reply` | 없음 |
| send | `nodes/send.py` | 견적서·회신 발송, CRM 영업 기회 (승인 뒤 미등록 고객이면 등록) | `opportunity_id`, `customer` | Odoo |

`review_reasons`가 있으면 견적서를 만들지 않고 회신은 승인으로 갑니다. `approval_reasons`가 있으면 `approve`에서 멈춥니다.

## 흔한 수정 지점 (Common changes)

| 하고 싶은 것 | 고칠 곳 |
|---|---|
| 승인 금액 기준 | `nodes/quote.py`의 `APPROVAL_AMOUNT`와 `approval_reasons()`의 문구, `tests/test_quote.py` |
| 할인 요청 판정 | `nodes/quote.py`의 `PRICE_WORDS` |
| 회신 금지 표현 | `nodes/reply.py`의 `BANNED`, `check_reply()` |
| 분류 확신 기준 | `nodes/lookup.py`의 `MIN_CONFIDENCE` |
| 분류·추출 규칙 | `nodes/extract.py`의 `SYSTEM` 프롬프트, 칸은 `schemas.py`의 `Extraction` |
| 회신 문체·클레임 회신 | `nodes/reply.py`의 `SYSTEM`, `CLAIM_RULES` |
| 문서에 답이 없을 때 문장 | `nodes/answer.py`의 `TECH_CHECK` |
| 새 분기·노드 | `graph.py`의 `build()`와 분기 함수. State 칸 추가는 `State`에 먼저 |
| Gemini 모델·재시도 | `llm.py` (LLM 호출은 여기서만) |
| Odoo 호출 | `services/erp_client.py` (Odoo 호출은 여기서만) |

고친 뒤 확인: `python -m pytest tests/test_<노드>.py` → `python -m pytest`. 노드마다 같은 이름의 검사 파일이 있습니다(`register`·`send`는 `test_send_register.py`).

## 주의 (Gotchas)

- `approve`는 재개될 때 처음부터 다시 실행됩니다. 견적서 생성(`quote`)과 나눈 이유입니다. 여기에 Odoo 쓰기나 LLM 호출을 넣지 않습니다.
- 노드는 자기가 채운 칸만 dict로 돌려줍니다. `State`에 없는 칸은 LangGraph가 오류 없이 버립니다.
- 숫자가 드는 판단과 고객 안내는 코드가 `notices` 문장으로 만들고, LLM은 옮기기만 합니다.
