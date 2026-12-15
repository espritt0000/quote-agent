# tests/ 안내

pytest 검사입니다. 모든 검사가 가짜 함수로 돌아 Odoo·Gmail·Gemini·Discord를 부르지 않고, 비밀 값 없이 GitHub Actions(`.github/workflows/tests.yml`)에서도 돕니다.

## 맡은 일 (Purpose)

| 파일 | 검사 대상 |
|---|---|
| `conftest.py` | 가짜 환경 변수(가짜 주소·키). 실수로 진짜 서비스를 부르면 바로 실패하게 |
| `test_<노드>.py` | `agent/nodes/`의 노드 하나씩 (`register`·`send`는 `test_send_register.py`) |
| `test_llm.py`, `test_erp_client.py`, `test_mail_client.py`, `test_discord.py` | `agent/llm.py`, `agent/services/` |
| `test_api.py`, `test_run_inbox.py`, `test_recheck.py` | 입구와 납기 재확인 |
| `test_threads.py` | `dashboard/threads.py` 상태 판정 |
| `test_imports.py` | `.env` 없이 주요 모듈을 import할 수 있는지, import만으로 `chroma_db/`가 안 생기는지 |
| `test_doc_paths.py` | 문서(AGENTS.md·ARCHITECTURE.md·README·`docs/adr/`·`docs/design.md`·`docs/setup.md`)에 적힌 경로가 실제로 있는지. CI에서는 따로 먼저 돈다 |
| `test_check_docs.py` | push 직전 문서 점검 훅(`.claude/hooks/check_docs.py`)이 폴더를 맞게 고르는지 |

## 다른 폴더와의 연결 (Dependencies)

- 부르는 곳: `agent`, `dashboard` (import). `rag`는 `test_imports.py`에서 import만.
- 외부 호출은 각 검사가 `monkeypatch.setattr(node, "find_customer", ...)`처럼 **그 모듈 안의 이름**을 바꿔 막는다.

## 자주 고치는 곳 (Common changes)

| 하고 싶은 것 | 고칠 곳 |
|---|---|
| 노드를 고쳤을 때 | 같은 이름의 `test_<노드>.py` |
| 새 환경 변수 | `conftest.py`에 가짜 값 추가 |
| 새 모듈 | `test_imports.py`의 import 목록 |

## 확인 (Verify)

```bash
python -m pytest                       # 전체, 몇 초
python -m pytest tests/test_quote.py   # 파일 하나
python -m pytest -k approval           # 이름으로 고르기
```

> **주의:** `from agent.services.erp_client import find_customer`처럼 노드가 이름을 가져와 쓰면, 바꿀 곳은 `erp_client`가 아니라 그 노드 모듈입니다. 정답표(`data/emails/*_answers.json`)를 검사에 쓰지 않습니다.
