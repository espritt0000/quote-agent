# quote-agent

[![tests](https://github.com/espritt0000/quote-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/espritt0000/quote-agent/actions/workflows/tests.yml)

고객 견적 문의 메일을 읽고 분류·조회·문서 검색을 거쳐 **Odoo에 견적서를 만들고 회신까지 보내는 AI 에이전트**입니다. 금액이 크거나 판단이 필요한 건만 담당자가 대시보드에서 승인합니다.

가상 회사 **세움테크**(산업용 센서 제조사)는 영업팀 2명이 하루 30~40건의 문의 메일을 손으로 처리했습니다. 건당 약 15분이 걸렸고, 메일 형식이 제각각이라 규칙 기반 RPA로는 자동화할 수 없었습니다. 요구사항 정의는 [docs/requirements.md](docs/requirements.md)에 있습니다.

> 이 저장소의 회사명(세움테크와 고객사), 인물, 연락처, 거래 내용은 모두 가상입니다. 같은 이름의 실제 회사가 있더라도 이 프로젝트와는 관계가 없습니다.

## 성과

점수는 두 종류입니다. **개발용 메일**은 제가 쓰고 보면서 규칙을 고친 메일이라 점수가 높게 나올 수밖에 없습니다. 그래서 개발 과정을 모르는 다른 AI 에이전트에게 회사·제품 정보만 주고 메일과 정답을 새로 쓰게 한 **독립 평가**도 했습니다(코드를 고치기 전에 3회 측정). 독립 평가 점수가 실제 성능에 더 가깝습니다.

| 독립 평가 (처음 보는 메일) | 결과 |
|---|---|
| 정보 추출 정확도 | 1차 10통 **80%** (3회 모두) → 약점 수정 후 새 10통 **90%** (3회 모두) |
| 승인 판단 (자동 발송할지, 사람에게 넘길지) | 1차 **30/30**, 2차 **27/30** |
| 틀린 내용으로 자동 발송됐을 회신 | **0통**. 2차에서 틀린 3건은 모두 자동 발송이 맞는 메일을 사람 승인으로 넘긴 것(안전한 쪽). 평가에서는 발송 함수를 가짜로 바꿔 실제로 보내지 않았습니다 |

1차 독립 평가에서 "고객이 제품 코드 대신 이름으로 쓴 메일"을 못 찾는 약점이 드러났습니다. 개발용 메일은 거의 모두 코드를 써서 보이지 않던 문제였고, 고친 뒤 새 메일로 다시 쟀습니다. 자세한 내용은 [docs/evaluation.md 9장](docs/evaluation.md#9-독립-평가-새-에이전트가-쓴-메일-10통-n01n10-2026-12-07)에 있습니다.

| 개발용 메일 기준 지표 | 목표 | 결과 |
|---|---|---|
| 건당 처리 시간 (승인 대기 제외) | 15분 → 1분 이내 | **평균 6.4초**, 최대 17.2초 |
| 문의 유형 분류 정확도 | 90% 이상 | **100%** (개발용 20개, 확인용 5개, 각 3회) |
| 정보 추출 정확도 (7개 항목) | 90% 이상 | **100%** (개발용·확인용·보안 테스트, 각 3회) |
| RAG 검색 (상위 3개 안에 정답 문서) | 90% 이상 | **100%** (질문 26개) |
| 견적 금액·승인 여부 (전체 흐름) | - | **60/60** (20통 × 3회) |
| 기술 질문 답변 | 지어내지 않기 | 17개 중 맞음 15, 지나치게 조심 2, **틀림 0** |
| 실제 메일 끝까지 (UiPath 입구) | - | 4통 동시 발송 → **4통 처리**, 도착 → 회신 약 4분 30초 (트리거 대기 약 4분 + 처리 10~15초) |
| 비용 | Gemini 무료 등급 | 메일당 생성 요청 약 2.3회. 하루 40통이면 약 120회 (한도 500회) |

- LLM이 들어가는 평가는 같은 입력으로 3회씩 돌렸습니다. 첫 평가에서 100%가 나왔지만 다시 돌리자 날짜 오류가 나온 적이 있기 때문입니다.
- 처리 시간은 처음 측정에서 평균 25.8초였습니다. 원인을 찾아보니 `localhost`가 IPv6부터 연결을 시도해 Odoo 호출마다 2초씩 기다리고 있었고, 주소를 `127.0.0.1`로 바꿔 6.4초로 줄였습니다.
- 한계: 개발용 표의 100%는 위 독립 평가보다 높습니다. 확인용 메일이 5개뿐이라 그것만으로는 과적합이 아니라는 근거가 약해 독립 평가를 따로 했습니다. RAG 질문도 문서를 읽고 직접 만들어서 실제 고객 질문보다 쉬울 수 있습니다.

측정 방법, 단계별 시간, 실패 사례(실제 메일 시험에서 찾은 메일 유실 버그 포함)는 [docs/evaluation.md](docs/evaluation.md)에 있습니다.

## 아키텍처

![quote-agent 아키텍처](docs/architecture.png)

- **입구 (UiPath):** UiPath 클라우드의 Gmail 이벤트 트리거가 `quote-agent` 라벨에 들어온 메일을 감지해 무인 로봇 작업을 만듭니다(메일 도착 후 약 2~3분). 로봇(`uipath/`, C# 코드 워크플로)은 메일 한 통을 에이전트 API에 넘기기만 합니다. 거르기는 트리거 필터가, 승인은 대시보드가 맡습니다. API 키는 Orchestrator Credential Asset에 둡니다.
- **에이전트 API:** 외부 프로그램이 HTTP로 메일을 넣고(`POST /mails`), 상태를 보고(`GET /threads/{id}`), 승인·반려합니다(`POST /threads/{id}/approve`). 같은 `message_id`를 다시 보내면 그래프를 돌리지 않아, 트리거가 같은 메일로 두 번 돌아도 두 번 발송되지 않습니다. 로봇은 트리거가 고른 메일 ID(`event_object_id`)도 함께 보내고, 가져온 메일과 다르거나 비어 있으면 API가 처리하지 않고 운영 채널에 알립니다(메일이 몰릴 때 로봇이 최신 메일만 집어 나머지가 사라지던 버그를 막는 장치). 승인이 곧 발송이라 모든 요청에 `X-API-Key` 헤더가 필요합니다.
- **예비 입구 (`run_inbox`):** UiPath 없이 Gmail `quote-agent` 라벨의 안 읽은 메일을 IMAP으로 읽어 같은 그래프에 넣는 명령입니다. 트리거가 켜져 있을 때는 쓰지 않습니다(아래 실행 방법).
- **흐름 (LangGraph):** 모든 메일은 `extract → lookup → reply`를 거쳐 `send`로 발송됩니다(담당자가 반려한 메일만 발송하지 않습니다). 나머지 노드는 조건이 맞을 때만 거칩니다.
  - `register`: Odoo에 없는 신규 고객. 견적·문의와 관계없는 메일(광고, 제휴 제안 등)은 등록·답변 없이 바로 `reply`로 가서, LLM 없이 고정 문장 회신을 담당자 승인에 넘깁니다
  - `answer`: 기술 질문, 단종품, 클레임이 있어 문서 근거가 필요한 메일
  - `quote`: 견적 문의이고, 사람 확인이 필요 없고, 견적할 품목이 있는 메일
  - `approve`: 승인 기준에 해당하는 메일. 여기서 그래프가 멈추고, 담당자가 승인하면 이어서 발송합니다. 대시보드에서 회신 제목·본문을 고친 뒤 승인할 수 있습니다(견적서 PDF·금액은 Odoo에서).
- **승인:** LangGraph `interrupt`로 멈춘 상태를 SQLite 체크포인터에 저장합니다. 그래서 대시보드처럼 다른 프로세스에서도 이어 갈 수 있습니다. 같은 저장소 덕분에 같은 메일을 두 번 처리하지 않습니다.
- **담당자 알림 (Discord):** 메일 처리가 끝나면 입구(API, `run_inbox`, 대시보드 다시 시도)가 상태를 보고 Discord에 웹훅으로 올립니다. 채널은 받는 팀 기준으로 나눕니다: 승인 대기는 영업, 클레임 접수는 품질, 처리 실패는 운영 채널입니다. 담당자가 대시보드를 열어 두지 않아도 알 수 있게 하려는 것입니다. 알림만 보내고 승인은 대시보드에서 합니다. 알림이 실패해도 메일 처리는 계속되고, 고객 메일 주소는 메시지에 넣지 않습니다.
- **납기 재확인 (14일차):** 견적은 재고를 잡아 두지 않습니다. 그래서 A회사에 "바로 출고"로 견적을 보낸 뒤 B회사가 먼저 수락하면 A의 약속을 지킬 수 없게 됩니다. API 서버가 5분마다 열린 견적(초안·보냄, 유효기간 안)을 지금 재고로 다시 계산하고(`agent/recheck.py`, 견적 때와 같은 `production_days`), 약속보다 늦어지면 고객이 수락하기 전에 영업 채널에 견적 화면 링크와 함께 알립니다. 견적 취소와 수정 견적, 고객 연락은 담당자가 합니다. 고객이 늦은 납기로도 살지는 물어봐야 알기 때문입니다. 회신에는 "재고는 주문 확정 순서로 배정"된다는 안내를 넣습니다. Odoo 웹훅은 소스를 확인해 보니 다시 보내 주지 않고 헤더도 못 붙여서 쓰지 않았습니다.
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
- **대시보드는 이 PC에서만 열립니다.** 승인 버튼이 곧 고객 메일 발송인데 로그인이 없어서, `.streamlit/config.toml`로 접속 주소를 `127.0.0.1`에 고정했습니다. API는 `X-API-Key`로 막습니다.

**알고 있는 한계:** 고객은 보낸 사람 주소(From)로 찾습니다. From은 위조할 수 있지만, 회신은 Odoo에 등록된 고객 주소로만 가서 위조한 사람이 견적을 받아 가지는 못합니다. 대신 실제 고객이 요청하지 않은 견적서를 받을 수는 있습니다. Gmail이 SPF·DKIM 검사에 실패한 메일을 대부분 걸러 주어 데모 범위에서는 따로 막지 않았고, 운영한다면 메일의 인증 결과(`Authentication-Results` 헤더)를 확인해 실패하면 승인으로 넘깁니다.

그래서 전용 가드레일 서비스는 붙이지 않았습니다. 하루 30~40건 규모에서는 비용과 실패 지점만 늘어나기 때문입니다.

## 기술 스택

| 영역 | 사용 |
|---|---|
| LLM | Gemini `gemini-3.5-flash-lite` (구조화 출력), 임베딩 `gemini-embedding-001` |
| 에이전트 흐름 | LangGraph (조건 분기, `interrupt` 승인, SQLite 체크포인터) |
| RAG | Chroma (사양서·정책 문서 5개, 조각 31개) |
| ERP/CRM | Odoo 19 Community (Docker, PostgreSQL 17), JSON-2 API |
| 메일 입구 | UiPath Orchestrator Gmail 이벤트 트리거 + 무인 로봇(C# 코드 워크플로) → FastAPI. 예비로 Gmail IMAP |
| 메일 발송 | Odoo가 Gmail SMTP로 발송 |
| 대시보드 | Streamlit |
| 담당자 알림 | Discord 웹훅 (`requests`로 POST, 다른 메신저로 바꾸면 `discord_client.py`만 고침) |

## 실행 방법

Windows, Python 3.11 이상, Docker Desktop, Git Bash가 필요합니다.

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # 키 값을 채운다 (ODOO_API_KEY는 reset.sh가 채운다)
```

```powershell
cd odoo; docker compose --env-file ../.env up -d; cd ..   # 컨테이너에는 필요한 변수만 넘긴다
& "C:\Program Files\Git\bin\bash.exe" odoo/reset.sh   # DB 새로 만들기 + 샘플 데이터
python -m rag.ingest                                  # 문서 → Chroma
```

| 하는 일 | 명령 |
|---|---|
| 새 메일 처리 (한 번, UiPath 트리거를 끈 때만) | `python -m agent.run_inbox` |
| 테스트 메일을 라벨에 넣기 (발송 없이) | `python -m evaluation.load_inbox E01 E07` |
| 대시보드 (이 PC에서만, http://127.0.0.1:8501) | `python -m streamlit run dashboard/app.py` |
| 에이전트 API | `uvicorn agent.api:app --host 127.0.0.1 --port 8000` → http://127.0.0.1:8000/docs (`.env`의 `AGENT_API_KEY` 필요). 켜져 있는 동안 5분마다 견적 납기 재확인 |
| 견적 납기 재확인 (한 번) | `python -m agent.recheck` |
| Discord 알림 확인 (주소가 있는 채널마다 시험 글 1개, `.env`의 `DISCORD_WEBHOOK_URL_SALES`·`_QUALITY`·`_OPS`) | `python -m agent.services.discord_client` |
| 명령어로 승인·반려 | `python -m agent.approve <thread_id> yes\|no` |
| 평가 | `python -m evaluation.eval_extract dev`, `python -m evaluation.eval_rag`, `python -m evaluation.eval_graph` |
| 코딩 에이전트 평가 (Claude 사용량을 쓴다) | `python -m evals.run` |
| 검사 (Odoo·Gmail·Gemini 없이, 가짜 함수로) | `pip install -r requirements-dev.txt` 후 `python -m pytest`. GitHub에 올리면 Actions가 같은 검사를 돈다 |
| Odoo·Gmail 연결 확인 (seed 데이터와 맞는지) | `python -m agent.services.erp_client`, `python -m agent.services.mail_client` |

모든 고객 주소는 내가 가진 Gmail의 `+` 별칭(`고객계정+daehan@gmail.com`)이라 회신이 외부로 나가지 않습니다. 고객계정은 `.env`의 `CUSTOMER_GMAIL`(고객용 시험 Gmail)이고, 없으면 `GMAIL_ADDRESS`를 씁니다. `eval_graph`와 `run_inbox`는 승인이 필요 없는 견적을 실제로 발송합니다.

UiPath 트리거가 켜져 있으면 `run_inbox`를 돌리지 않습니다. 둘은 같은 메일을 다른 thread_id(`api-<Gmail ID>`, `gmail-<Message-ID 헤더>`)로 기록해 서로 처리한 메일을 모르고, 로봇은 읽음 표시를 하지 않아 `run_inbox`가 그 메일을 다시 처리해 회신이 두 번 나갑니다. `run_inbox`는 UiPath 없이 돌리는 예비 입구입니다.

<details>
<summary>UiPath 입구 준비 (Orchestrator, 한 번)</summary>

1. 에이전트 API 서버를 켜 둡니다. 로봇이 같은 PC의 `http://127.0.0.1:8000`을 부릅니다.
2. Integration Service에서 Gmail 연결을 만들고, 폴더에 Credential Asset `AGENT_API_KEY`(비밀번호 칸 = `.env`의 키)를 만듭니다.
3. `uip rpa pack uipath --output-path <폴더>` → `uip rpa publish <nupkg>`로 게시하고, 그 폴더에 프로세스를 만듭니다.
4. 이벤트 트리거(Gmail, Email Received)를 만들고 필터를 라벨 **ID** 기준으로 둡니다: `ParentFolders[?contains(ID, 'Label_1')]`. 이름 칸에 ID를 넣으면 어떤 메일과도 맞지 않아 작업이 생기지 않습니다(13일차에 실제로 겪음).
5. `python -m evaluation.load_inbox E01`로 메일을 넣고 2~3분 뒤 `uip or jobs list`로 작업을 확인합니다.
6. 실제 메일로 시험하려면: 내 Gmail에 필터(받는사람 `내계정+quote@gmail.com` → `quote-agent` 라벨)를 만들고, 고객용 계정 Gmail의 "다른 주소에서 메일 보내기"에 `고객계정+daehan@gmail.com`을 추가해 그 주소로 `내계정+quote@gmail.com`에 보냅니다. 별칭 없이 보내면 Odoo 고객사와 주소가 달라 신규 고객으로 등록됩니다.
</details>

## 폴더 구조

```
agent/          그래프(graph.py), 노드(nodes/), Odoo·Gmail·Discord 연결(services/), LLM 연결(llm.py), 에이전트 API(api.py)
uipath/         UiPath 로봇: Gmail 트리거(Main.xaml) → API 호출(ProcessMail.cs)
rag/            문서 넣기(ingest.py), 검색(retriever.py)
dashboard/      Streamlit 대시보드
evaluation/     평가 스크립트와 결과 (메일 처리 에이전트)
evals/          코딩 에이전트 평가: 대표 작업의 성공률·토큰·시간
data/           RAG 문서, 테스트 메일과 정답표
odoo/           docker-compose, 초기화 스크립트, 샘플 데이터
docs/           요구사항 정의서, 평가 결과, 아키텍처 그림
tests/          pytest 검사. 가짜 Gemini·Odoo·그래프로 돌아 외부 서비스를 부르지 않는다
```

## 확장 과제

만들지 않고 남겨 둔 것과 그 이유입니다.

- **대체품 자동 견적:** 지금은 단종품이면 문서 근거로 대체품을 안내하고 승인을 거칩니다. 견적까지 자동으로 만들지 않은 이유는 대체품이 고객 조건(온도 범위, 인증)을 만족하는지 사람이 판단해야 하기 때문입니다. 확장한다면 대체품 견적 초안을 승인 화면에 함께 띄웁니다.
- **실시간 감지:** 메일 입구는 UiPath 이벤트 트리거로 만들었습니다(13일차). 다만 Gmail 트리거도 내부는 폴링이라 도착 후 작업까지 2~3분 걸립니다. 하루 30~40건이면 업무에 영향이 없습니다. 더 줄이려면 Gmail 푸시 알림을 받는 입구를 에이전트 API 앞에 둡니다. 처리 흐름(그래프)과 중복 처리 방지(체크포인터)는 메일을 어디서 받든 그대로 씁니다.
- **재고 보충:** Odoo 재주문 규칙으로 예상 재고가 최소 수량 아래로 내려가면 담당자 보충 목록에 띄웁니다. 지금은 주문 생산만 합니다.
