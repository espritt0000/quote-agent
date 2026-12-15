# AGENTS.md

코딩 에이전트(Claude Code, Codex 등)와 처음 보는 개발자가 먼저 읽는 안내입니다. 사람용 소개와 성과는 [README.md](README.md), 구조와 의존성은 [ARCHITECTURE.md](ARCHITECTURE.md), 노드를 고칠 때는 [agent/AGENTS.md](agent/AGENTS.md)를 봅니다.

## 개요

고객 견적 메일 → Gemini 분류·추출 → Odoo 19 조회 → RAG 답변 → Odoo 견적서 → (필요하면 사람 승인) → Odoo가 회신 발송.
LangGraph 그래프 하나가 메일 한 통을 처리하고, 승인 대기 상태는 SQLite 체크포인터(`output/checkpoints.db`)에 남습니다.
업무 규칙(승인 기준, 분류 기준, 세부 정책)의 원본은 [docs/requirements.md](docs/requirements.md)입니다.

## 폴더

폴더마다 짧은 `AGENTS.md`(맡은 일, 다른 폴더와의 연결, 자주 고치는 곳)가 있습니다. 그 폴더를 고치기 전에 읽습니다.

| 폴더 | 내용 |
|---|---|
| `agent/` | 그래프(`graph.py`), 노드(`nodes/`), 외부 연결(`services/`), LLM(`llm.py`), API(`api.py`) |
| `rag/` | 문서 넣기(`ingest.py`), 검색(`retriever.py`). 벡터DB는 `chroma_db/`(Git 제외) |
| `dashboard/` | Streamlit 승인 화면(`app.py`), 체크포인터 상태 판정(`threads.py`) |
| `uipath/` | Gmail 트리거 로봇. `ProcessMail.cs`가 `http://127.0.0.1:8000`의 API를 부른다 |
| `evaluation/` | 평가 스크립트, 결과는 `evaluation/results/`, 정리는 `docs/evaluation.md` |
| `evals/` | 코딩 에이전트 평가: 대표 작업을 사본에서 `claude -p`로 시키고 자동 판정 (`evaluation/`은 메일 에이전트 평가) |
| `data/` | RAG 원본 문서(`documents/`), 테스트 메일과 정답표(`emails/`) |
| `odoo/` | docker-compose, `reset.sh`(DB 재생성), `seed.py` |
| `tests/` | pytest. 가짜 함수만 써서 Odoo·Gmail·Gemini·비밀 값 없이 돈다 |
| `.claude/` | Claude Code 공용 설정: 문서 점검 스킬(`.claude/skills/doc-check/SKILL.md`), push·PR 직전 훅(`.claude/settings.json`, `.claude/hooks/check_docs.py`) |

## 명령

검사 (외부 서비스 없이, CI와 같음):

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest            # 약 90개, 몇 초
python -m pytest tests/test_quote.py   # 파일 하나만
```

실행 (Odoo·`.env` 필요. 자세한 준비와 나머지 명령은 [docs/setup.md](docs/setup.md)):

```bash
uvicorn agent.api:app --host 127.0.0.1 --port 8000   # 에이전트 API, X-API-Key 필요
python -m streamlit run dashboard/app.py             # 대시보드 (127.0.0.1:8501)
python -m agent.approve <thread_id> yes|no           # 명령어 승인·반려
python -m rag.ingest                                 # data/documents를 고치면 다시
```

> **주의:** `evals.run`은 Claude 사용량을 쓰므로 사용자가 시킬 때만 돌립니다. `evaluation.eval_graph`, `evaluation.run_graph`, `agent.run_inbox`, API의 승인 호출은 **실제로 메일을 보내고 Gemini 무료 한도(하루 500회)를 씁니다.** 에이전트는 사용자에게 묻지 않고 돌리지 않습니다. 코드를 고친 뒤 확인은 `python -m pytest`로 합니다.

## 코딩 규칙

- 외부 호출은 한 파일에서만: LLM `agent/llm.py`, Odoo `agent/services/erp_client.py`, Gmail `agent/services/mail_client.py`, Discord `agent/services/discord_client.py`.
- LLM 출력은 Pydantic 스키마(`agent/schemas.py`)로 받는다. 형식이 틀리면 재시도, 그래도 틀리면 사람 확인.
- 금액·할인·세금은 Odoo 가격표가 계산한다. LLM에게 숫자를 만들게 하지 않는다.
- 정답표에 맞추지 않는다: 테스트 메일 내용·ID·정답을 에이전트 코드나 프롬프트에 넣지 않는다. 정답표는 `evaluation/`에서만 읽는다.
- 비밀 값은 `.env`에만 둔다(키 이름은 `.env.example`).
- 문서·Odoo 데이터에 없는 내용은 지어내지 않고 "기술팀 확인 필요"로 둔다. 영어 메일에는 영어로 회신한다.
- 사람 승인 기준(공급가 500만 원 이상, 추가 할인 요청, 기술 질문이 섞인 견적 등)은 [docs/requirements.md](docs/requirements.md) 6장 "승인 기준"이 원본이다. 코드는 `agent/nodes/quote.py`·`lookup.py`·`reply.py`.
- 흐름(노드·분기)이나 입구, 외부 서비스를 바꾸면 `docs/architecture.svg`·PNG, README, [docs/design.md](docs/design.md), [ARCHITECTURE.md](ARCHITECTURE.md)를 함께 고친다.
- 폴더의 역할·연결·흔한 수정 지점이 바뀌면 그 폴더의 `AGENTS.md`도 같은 커밋에서 고친다. PR 전에는 `doc-check` 스킬(/doc-check)로 점검한다(push·PR 직전 훅이 빠뜨린 폴더를 알려 준다. 막지는 않는다).

## 확정된 결정

결정마다 배경, 버린 대안, 결과를 [docs/adr/](docs/adr/README.md)에 풀어 썼습니다.

| 결정 | 이유 |
|---|---|
| 처음부터 Odoo 사용 | 실제 ERP/CRM 연동. 견적서·PDF·가격표 계산을 Odoo 기능으로 |
| LLM은 Gemini 무료 등급 | 비용 0. 분당 15회 제한이라 평가 스크립트가 요청 간격을 둔다 |
| 금액 계산은 Odoo | LLM은 계산 실수를 한다. LLM은 판단과 문장만 |
| 메일은 Gmail로 읽고, 발송은 Odoo | 에이전트는 IMAP 읽기만. 고객 포털 수락까지 실제 흐름으로 |
| 고객 주소는 내 Gmail의 `+` 별칭만 | 회신이 외부로 나가지 않는다 |
| 테스트 메일은 발송하지 않고 IMAP으로 라벨에 넣는다 | 반복 실행해도 메일이 오가지 않는다 |
| 메일 입구는 UiPath 이벤트 트리거 | RPA 연동을 보여 준다. `agent.run_inbox`는 예비 입구 |
| 에이전트는 판매주문을 확정하지 않는다 | 확정은 고객의 포털 수락으로만. 아니면 답 없이 재고가 예약된다 |
| 납기 재확인은 알림까지만 | Odoo `action_cancel`은 상태를 안 따져 수락된 주문까지 취소한다 |

## 숨은 함정 (Gotchas)

- **LangGraph는 State에 없는 칸을 노드가 돌려주면 오류 없이 버린다.** 새 칸은 `agent/graph.py`의 `State`에 먼저 추가한다.
- **State에 새 Pydantic 타입을 넣으면 `graph.SAFE_TYPES`에도 추가한다.** 없으면 체크포인터에서 되살리지 못한다.
- **`approve` 노드는 재개될 때 처음부터 다시 실행된다.** 여기에 Odoo 쓰기나 LLM 호출을 넣지 않는다.
- **State에 저장되는 양식(예: `Reply`)의 칸을 바꾸면 승인 대기 중인 예전 thread가 못 읽는다.**
- `run_inbox`와 UiPath 트리거를 함께 켜면 같은 메일에 회신이 두 번 나간다(thread_id가 다르다).
- `.env`의 `ODOO_URL`은 `127.0.0.1`(`localhost`는 IPv6부터 시도해 호출마다 2초 늦다).
- `odoo/reset.sh`는 `ODOO_API_KEY`를 새로 만든다. 켜 둔 API·대시보드는 다시 켠다.
- 회신 검사는 고객이 쓴 숫자를 회신이 되풀이해도 근거 없는 숫자로 보고 승인으로 넘긴다(안전한 쪽, 알려진 동작).
