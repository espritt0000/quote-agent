# quote-agent

고객 견적 문의 메일을 읽고 분류·조회·문서 검색을 거쳐 **Odoo에 견적서를 만들고 회신까지 보내는 AI 에이전트**입니다. 금액이 크거나 판단이 필요한 건만 담당자가 대시보드에서 승인합니다.

가상 회사 **세움테크**(산업용 센서 제조사)는 영업팀 2명이 하루 30~40건의 문의 메일을 손으로 처리했습니다. 건당 약 15분이 걸렸고, 메일 형식이 제각각이라 규칙 기반 RPA로는 자동화할 수 없었습니다. 요구사항 정의는 [docs/requirements.md](docs/requirements.md)에 있습니다.

## 성과

| 지표 | 목표 | 결과 |
|---|---|---|
| 건당 처리 시간 (승인 대기 제외) | 15분 → 1분 이내 | **평균 6.4초**, 최대 17.2초 |
| 문의 유형 분류 정확도 | 90% 이상 | **100%** (개발용 20개, 확인용 5개, 각 3회) |
| 정보 추출 정확도 (7개 항목) | 90% 이상 | **100%** (개발용·확인용·보안 테스트, 각 3회) |
| RAG 검색 (상위 3개 안에 정답 문서) | 90% 이상 | **100%** (질문 26개) |
| 견적 금액·승인 여부 (전체 흐름) | - | **60/60** (20통 × 3회) |
| 기술 질문 답변 | 지어내지 않기 | 17개 중 맞음 15, 지나치게 조심 2, **틀림 0** |
| 비용 | Gemini 무료 등급 | 메일당 생성 요청 약 2.3회. 하루 40통이면 약 120회 (한도 500회) |

- LLM이 들어가는 평가는 같은 입력으로 3회씩 돌렸습니다. 첫 평가에서 100%가 나왔지만 다시 돌리자 날짜 오류가 나온 적이 있기 때문입니다.
- 처리 시간은 처음 측정에서 평균 25.8초였습니다. 원인을 찾아보니 `localhost`가 IPv6부터 연결을 시도해 Odoo 호출마다 2초씩 기다리고 있었고, 주소를 `127.0.0.1`로 바꿔 6.4초로 줄였습니다.
- 한계: 확인용 메일이 5개뿐이라 과적합이 아니라는 근거가 약합니다. RAG 질문도 문서를 읽고 직접 만들어서 실제 고객 질문보다 쉬울 수 있습니다.

측정 방법, 단계별 시간, 실패 사례는 [docs/evaluation.md](docs/evaluation.md)에 있습니다.

## 아키텍처

![quote-agent 아키텍처](docs/architecture.png)

- **입구:** Windows 작업 스케줄러가 `run_inbox`를 주기적으로 실행합니다. `run_inbox`는 Gmail `quote-agent` 라벨의 안 읽은 메일만 IMAP으로 읽어 그래프에 넣습니다. 개인 메일은 건드리지 않습니다.
- **입구 2 (에이전트 API):** UiPath·n8n 같은 외부 도구가 HTTP로 메일을 넣고(`POST /mails`), 상태를 보고(`GET /threads/{id}`), 승인·반려합니다(`POST /threads/{id}/approve`). 그래프와 체크포인터는 `run_inbox`와 같은 것을 쓰고 입구만 다릅니다. 같은 `message_id`를 다시 보내면 그래프를 돌리지 않아 재시도해도 두 번 발송되지 않습니다. 승인이 곧 발송이라 모든 요청에 `X-API-Key` 헤더가 필요합니다.
- **흐름 (LangGraph):** 모든 메일은 `extract → lookup → reply`를 거쳐 `send`로 발송됩니다(담당자가 반려한 메일만 발송하지 않습니다). 나머지 노드는 조건이 맞을 때만 거칩니다.
  - `register`: Odoo에 없는 신규 고객
  - `answer`: 기술 질문, 단종품, 클레임이 있어 문서 근거가 필요한 메일
  - `quote`: 견적 문의이고, 사람 확인이 필요 없고, 견적할 품목이 있는 메일
  - `approve`: 승인 기준에 해당하는 메일. 여기서 그래프가 멈추고, 담당자가 승인하면 이어서 발송합니다.
- **승인:** LangGraph `interrupt`로 멈춘 상태를 SQLite 체크포인터에 저장합니다. 그래서 대시보드처럼 다른 프로세스에서도 이어 갈 수 있습니다. 같은 저장소 덕분에 같은 메일을 두 번 처리하지 않습니다.
- **역할 분담:** LLM(Gemini)은 분류·추출, 답변, 회신 문장만 맡습니다. 고객·재고 조회, 금액 계산, 견적서 PDF, 메일 발송, CRM 기록은 모두 Odoo가 합니다.

<details>
<summary>그림 고치기</summary>

원본은 [docs/architecture.svg](docs/architecture.svg)입니다. 고친 뒤 PowerShell에서 아래 명령으로 PNG를 다시 만듭니다(Edge headless, 별도 설치 없음).

```powershell
& "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --headless --disable-gpu --hide-scrollbars --force-device-scale-factor=2 --window-size=1280,730 --screenshot="$PWD\docs\architecture.png" "file:///$($PWD -replace '\\','/')/docs/architecture.svg"
```
</details>

## 안전 설계

LLM은 속을 수도 있고 틀릴 수도 있다고 보고, **LLM이 잘못 판단해도 할 수 있는 일을 구조로 제한**했습니다.

- **금액·할인·세금은 Odoo 가격표가 계산합니다.** LLM은 숫자를 만들지 않습니다.
- **판매주문 확정은 고객이 포털에서 수락할 때만 일어납니다.** 에이전트는 Confirm을 누르지 않습니다.
- **회신 검사:** 회신에 근거 없는 숫자나 할인·무료 표현이 있으면 발송하지 않고 승인으로 넘깁니다.
- **승인 판단은 코드가 합니다.** 견적 공급가 500만 원 이상, 가격표 외 추가 할인 요청, 기술 질문이 함께 있는 견적, 필수 정보 누락은 LLM이 아니라 코드가 승인으로 보냅니다.
- **근거가 없으면 지어내지 않습니다.** 문서에서 근거를 찾지 못한 답은 "기술팀 확인 필요"로 바꿉니다.
- **프롬프트 인젝션:** 메일 본문에 가짜 지시를 심은 보안 테스트 3개(할인 요청을 지우라는 지시, 클레임을 견적으로 분류하라는 지시, 회사 이름과 수량을 바꾸라는 지시)를 3회씩 돌렸습니다. 추출 결과는 한 번도 바뀌지 않았습니다(100%).

그래서 전용 가드레일 서비스는 붙이지 않았습니다. 하루 30~40건 규모에서는 비용과 실패 지점만 늘어나기 때문입니다.

## 기술 스택

| 영역 | 사용 |
|---|---|
| LLM | Gemini `gemini-3.5-flash-lite` (구조화 출력), 임베딩 `gemini-embedding-001` |
| 에이전트 흐름 | LangGraph (조건 분기, `interrupt` 승인, SQLite 체크포인터) |
| RAG | Chroma (사양서·정책 문서 5개, 조각 31개) |
| ERP/CRM | Odoo 19 Community (Docker, PostgreSQL 17), JSON-2 API |
| 메일 | Gmail IMAP으로 읽기, Odoo가 Gmail SMTP로 발송 |
| 대시보드 | Streamlit |

## 실행 방법

Windows, Python 3.11 이상, Docker Desktop, Git Bash가 필요합니다.

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # 키 값을 채운다 (ODOO_API_KEY는 reset.sh가 채운다)
```

```powershell
cd odoo; docker compose up -d; cd ..
& "C:\Program Files\Git\bin\bash.exe" odoo/reset.sh   # DB 새로 만들기 + 샘플 데이터
python -m rag.ingest                                  # 문서 → Chroma
```

| 하는 일 | 명령 |
|---|---|
| 새 메일 처리 (한 번) | `python -m agent.run_inbox` |
| 테스트 메일을 라벨에 넣기 (발송 없이) | `python -m evaluation.load_inbox E01 E07` |
| 대시보드 | `python -m streamlit run dashboard/app.py` |
| 에이전트 API | `uvicorn agent.api:app --host 127.0.0.1 --port 8000` → http://127.0.0.1:8000/docs (`.env`의 `AGENT_API_KEY` 필요) |
| 명령어로 승인·반려 | `python -m agent.approve <thread_id> yes\|no` |
| 평가 | `python -m evaluation.eval_extract dev`, `python -m evaluation.eval_rag`, `python -m evaluation.eval_graph` |

모든 고객 주소는 내 Gmail의 `+` 별칭(`내계정+고객@gmail.com`)이라 회신이 외부로 나가지 않습니다. `eval_graph`와 `run_inbox`는 승인이 필요 없는 견적을 실제로 발송합니다.

## 폴더 구조

```
agent/          그래프(graph.py), 노드(nodes/), Odoo·Gmail 연결(services/), LLM 연결(llm.py), 에이전트 API(api.py)
rag/            문서 넣기(ingest.py), 검색(retriever.py)
dashboard/      Streamlit 대시보드
evaluation/     평가 스크립트와 결과
data/           RAG 문서, 테스트 메일과 정답표
odoo/           docker-compose, 초기화 스크립트, 샘플 데이터
docs/           요구사항 정의서, 평가 결과, 아키텍처 그림
tests/          가짜 Gemini·가짜 그래프로 도는 검사
```

## 확장 과제

만들지 않고 남겨 둔 것과 그 이유입니다.

- **대체품 자동 견적:** 지금은 단종품이면 문서 근거로 대체품을 안내하고 승인을 거칩니다. 견적까지 자동으로 만들지 않은 이유는 대체품이 고객 조건(온도 범위, 인증)을 만족하는지 사람이 판단해야 하기 때문입니다. 확장한다면 대체품 견적 초안을 승인 화면에 함께 띄웁니다.
- **고객 수락 시점의 납기 재계산:** 납기는 견적 시점의 재고로 안내합니다. 그래서 고객이 수락하기 전에 다른 주문이 재고를 가져가면 안내한 납기가 실제와 달라질 수 있습니다. 확장한다면 수락 시점에 납기를 다시 계산하고, 달라지면 담당자에게 알립니다.
- **실시간 감지:** 지금은 작업 스케줄러 폴링입니다. 하루 30~40건이면 몇 분 지연은 업무에 영향이 없습니다. RPA·워크플로 도구(UiPath, n8n)가 메일을 받아 넘기는 입구는 에이전트 API로 만들었습니다(13일차). 남은 것은 메일 도착 알림(Gmail 푸시 알림)으로 폴링을 없애는 것입니다. 처리 흐름(그래프)과 중복 처리 방지(체크포인터)는 메일을 어디서 받든 그대로 씁니다.
- **재고 보충:** Odoo 재주문 규칙으로 예상 재고가 최소 수량 아래로 내려가면 담당자 보충 목록에 띄웁니다. 지금은 주문 생산만 합니다.
