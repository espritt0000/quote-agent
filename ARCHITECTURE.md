# ARCHITECTURE.md

모듈이 서로 어떻게 연결되는지와, 한 곳을 고치면 어디까지 영향이 가는지를 정리합니다. 그림으로 된 전체 흐름은 README의 [아키텍처](README.md#아키텍처)(`docs/architecture.svg`)에 있습니다.

## 모듈 의존성

화살표는 "왼쪽이 오른쪽을 부른다"입니다. 실선은 Python import, 점선은 네트워크 호출입니다.

```mermaid
flowchart LR
    subgraph 입구
        uipath["uipath/<br/>ProcessMail.cs"]
        inbox["agent/run_inbox.py"]
        dash["dashboard/<br/>app.py · threads.py"]
    end
    subgraph agent
        api["agent/api.py<br/>(FastAPI)"]
        graph["agent/graph.py<br/>+ nodes/"]
        llm["agent/llm.py"]
        svc["agent/services/<br/>erp · mail · discord"]
        recheck["agent/recheck.py"]
    end
    rag["rag/<br/>ingest · retriever"]
    evaln["evaluation/"]
    tests["tests/"]

    uipath -. "HTTP 127.0.0.1:8000<br/>X-API-Key" .-> api
    api --> graph
    api --> recheck
    api --> dash
    inbox --> graph
    inbox --> dash
    dash --> graph
    graph --> llm
    graph --> svc
    graph --> rag
    rag --> llm
    recheck --> svc
    evaln --> graph
    evaln --> rag
    tests --> graph
    tests --> api
    tests --> dash

    llm -. "HTTPS" .-> gemini[(Gemini API)]
    svc -. "JSON-2 API<br/>127.0.0.1:8069" .-> odoo[(Odoo 19)]
    svc -. "IMAP 읽기" .-> gmail[(Gmail)]
    svc -. "웹훅" .-> discord[(Discord)]
    odoo -. "SMTP 발송" .-> gmail
    rag --- chroma[(chroma_db/)]
    graph --- ckpt[(output/checkpoints.db)]
```

| 연결 | 방식 | 확인한 곳 |
|---|---|---|
| uipath → agent | HTTP `POST /mails` | `uipath/ProcessMail.cs`의 `BaseUrl` |
| dashboard·evaluation·tests → agent | import | `from agent.graph import ...` 등 |
| agent → rag | import | `agent/nodes/answer.py`의 `from rag.retriever import search` |
| rag → agent | import | `rag/ingest.py`·`retriever.py`의 `from agent.llm import embed` |
| agent → dashboard | import | `agent/api.py`·`run_inbox.py`의 `from dashboard.threads import ...` (상태 판정·알림 문장을 대시보드와 같이 쓰려고) |
| agent → Odoo | JSON-2 API (`POST /json/2/<모델>/<메서드>`) | `agent/services/erp_client.py` |

`agent ↔ rag`, `agent ↔ dashboard`는 서로 import하는 짝입니다. 모듈 맨 위에서 서로를 부르면 순환 import가 되니, 새 import를 넣으면 `python -m pytest tests/test_imports.py`로 확인합니다(주요 모듈을 `.env` 없이 한 번에 import해 본다).

## 그래프 흐름

`agent/graph.py`의 `build()`가 정의합니다. 노드별 설명은 [agent/AGENTS.md](agent/AGENTS.md)에 있습니다.

```mermaid
flowchart TD
    S([START]) --> extract --> lookup
    lookup -->|유형 없음| reply
    lookup -->|신규 고객| register
    lookup -->|기존 고객| A{질문·단종품·클레임?}
    register --> A
    A -->|예| answer --> Q
    A -->|아니오| Q{견적이고 review_reasons 없고 품목 있음?}
    Q -->|예| quote --> reply
    Q -->|아니오| reply
    reply -->|approval_reasons 있음| approve
    reply -->|없음| send
    approve -->|승인| send --> E([END])
    approve -->|반려| E
```

## 상태와 데이터가 남는 곳

| 저장소 | 쓰는 곳 | 비고 |
|---|---|---|
| `output/checkpoints.db` (SQLite, WAL) | 그래프 체크포인터, 대시보드·API가 읽음 | 백업 시 `-wal`·`-shm`도 함께 |
| `chroma_db/` | `rag/ingest.py`가 씀 | Git 제외. `python -m rag.ingest`로 다시 만든다 |
| Odoo DB | 견적서·고객·CRM | `odoo/reset.sh`로 초기화 |
| `output/*.log` | API·대시보드 로그 | Git 제외 |

## 고칠 때 영향 범위

| 고치는 것 | 함께 볼 곳 |
|---|---|
| 그래프 노드·분기 | `graph.py`, `docs/architecture.svg`·PNG, README 아키텍처, `docs/design.md`, 이 문서의 그래프 |
| State 칸·Pydantic 타입 | `graph.State`, `graph.SAFE_TYPES`, 승인 대기 thread 정리 |
| 승인 기준 | `agent/nodes/quote.py`·`lookup.py`·`reply.py`, `tests/`, `docs/requirements.md` |
| 상태 판정·알림 문장 | `dashboard/threads.py` (API·`run_inbox`·대시보드가 함께 씀) |
| RAG 문서 | `data/documents/`, `python -m rag.ingest`, `docs/requirements.md` 9장 정책 목록 |
| API 주소·포트 | `uipath/ProcessMail.cs`의 `BaseUrl` |
