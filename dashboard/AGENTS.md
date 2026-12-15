# dashboard/ 안내

담당자가 승인 대기·전체 현황·클레임·실패를 보고 승인·반려·다시 시도하는 Streamlit 화면입니다. 전체 구조는 [../ARCHITECTURE.md](../ARCHITECTURE.md).

## 맡은 일 (Purpose)

| 파일 | 하는 일 |
|---|---|
| `app.py` | 화면(탭 4개, 버튼). Streamlit은 버튼마다 파일을 위에서부터 다시 실행해서, 목록은 매번 체크포인터에서 새로 읽는다 |
| `threads.py` | 상태 판정(`status`), 목록 읽기(`load_threads`), Discord 알림 문장(`alert_text`), 승인·재시도(`decide`, `retry`, 프로세스 안 잠금 `_lock`) |

화면과 판정을 나눈 이유: 판정을 Streamlit 없이 pytest로 검사하려고.

## 다른 폴더와의 연결 (Dependencies)

- 부르는 곳: `agent.graph`(그래프·체크포인터), `agent.approve`(재개), `agent.schemas`, `agent.services.discord_client`
- 불리는 곳: `agent/api.py`가 `threads.alert`·`decide`·`status`를, `agent/run_inbox.py`가 `alert`를 import한다. **`threads.py`를 바꾸면 API와 예비 입구도 바뀐다.**
- 데이터: `output/checkpoints.db`만 읽는다. 목록을 보는 데 Odoo·Gemini를 부르지 않는다.

## 자주 고치는 곳 (Common changes)

| 하고 싶은 것 | 고칠 곳 |
|---|---|
| 상태 이름·판정 규칙 | `threads.py`의 `PENDING`·`FAILED` 등 상수와 `status()` |
| 알림 문장 | `threads.alert_text()` (대시보드·API·`run_inbox`가 같이 씀) |
| 탭·버튼·표시 칸 | `app.py`의 `show_pending`·`show_all`·`show_claims`·`show_failed` |
| 접속 주소 | `.streamlit/config.toml` (`127.0.0.1` 고정. 로그인 없이 바꾸지 않는다) |

## 확인 (Verify)

```bash
python -m pytest tests/test_threads.py
python -m streamlit run dashboard/app.py   # http://127.0.0.1:8501
```

> **주의:** 승인 버튼은 곧 실제 고객 메일 발송입니다. 같은 thread를 대시보드·API·명령어에서 동시에 승인하면 잠금이 프로세스 안에서만 걸려 막지 못합니다.
