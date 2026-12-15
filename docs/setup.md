# 실행 방법

[README](../README.md)의 빠른 시작을 풀어 쓴 문서입니다. 명령은 모두 저장소 루트에서 실행합니다.

## 준비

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

## 실행 명령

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

## UiPath 입구 준비 (Orchestrator, 한 번)

1. 에이전트 API 서버를 켜 둡니다. 로봇이 같은 PC의 `http://127.0.0.1:8000`을 부릅니다.
2. Integration Service에서 Gmail 연결을 만들고, 폴더에 Credential Asset `AGENT_API_KEY`(비밀번호 칸 = `.env`의 키)를 만듭니다.
3. `uip rpa pack uipath --output-path <폴더>` → `uip rpa publish <nupkg>`로 게시하고, 그 폴더에 프로세스를 만듭니다.
4. 이벤트 트리거(Gmail, Email Received)를 만들고 필터를 라벨 **ID** 기준으로 둡니다: `ParentFolders[?contains(ID, 'Label_1')]`. 이름 칸에 ID를 넣으면 어떤 메일과도 맞지 않아 작업이 생기지 않습니다(13일차에 실제로 겪음).
5. `python -m evaluation.load_inbox E01`로 메일을 넣고 2~3분 뒤 `uip or jobs list`로 작업을 확인합니다.
6. 실제 메일로 시험하려면: 내 Gmail에 필터(받는사람 `내계정+quote@gmail.com` → `quote-agent` 라벨)를 만들고, 고객용 계정 Gmail의 "다른 주소에서 메일 보내기"에 `고객계정+daehan@gmail.com`을 추가해 그 주소로 `내계정+quote@gmail.com`에 보냅니다. 별칭 없이 보내면 Odoo 고객사와 주소가 달라 신규 고객으로 등록됩니다.
