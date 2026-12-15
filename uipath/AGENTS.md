# uipath/ 안내

메일 입구 로봇입니다. UiPath 클라우드의 Gmail 이벤트 트리거가 `quote-agent` 라벨 메일을 감지하면 무인 로봇이 메일 한 통을 에이전트 API에 넘깁니다. 거르기는 트리거 필터, 승인은 대시보드가 맡고 로봇은 전달만 합니다.

## 맡은 일 (Purpose)

| 파일 | 하는 일 |
|---|---|
| `Main.xaml` | 트리거 진입점. 메일과 트리거가 고른 메일 ID를 `ProcessMail`에 넘긴다 |
| `ProcessMail.cs` | `POST /mails` 호출(C# 코드 워크플로). `X-API-Key`는 Orchestrator Credential Asset `AGENT_API_KEY`에서 읽는다 |
| `project.json`, `entry-points.json`, `bindings_v2.json`, `project.uiproj` | UiPath Studio 프로젝트 설정 (패키지 이름 `quote-agent-caller`) |

## 다른 폴더와의 연결 (Dependencies)

- 부르는 곳: 에이전트 API `http://127.0.0.1:8000` (`ProcessMail.cs`의 `BaseUrl`). 로봇과 API 서버가 같은 PC에서 돈다.
- 받는 쪽 코드: `agent/api.py`의 `POST /mails`. 요청 칸(`message_id`, `event_object_id` 등)을 바꾸면 둘 다 고친다.
- Python 코드를 import하지 않는다. `tests/`에 이 폴더의 검사는 없다(API 쪽은 `tests/test_api.py`).

## 자주 고치는 곳 (Common changes)

| 하고 싶은 것 | 고칠 곳 |
|---|---|
| API 주소·포트 | `ProcessMail.cs`의 `BaseUrl` (+ uvicorn 실행 명령) |
| 보내는 칸 | `ProcessMail.cs`의 요청 dict (+ `agent/api.py`) |
| 실패로 볼 상태 | `ProcessMail.cs`의 `status == "실패"` 처리 |

## 확인 (Verify)

```bash
uip rpa pack uipath --output-path <폴더>   # 패키지 만들기 → uip rpa publish <nupkg>
python -m evaluation.load_inbox E01       # 라벨에 메일 넣기, 2~3분 뒤 작업 확인
```

> **주의:** API는 처리가 실패해도 200과 status "실패"를 주므로 로봇이 예외를 던져 작업을 실패로 만듭니다. 로봇 작업이 연속 10번 실패하면 트리거가 자동으로 꺼집니다(API 서버가 꺼져 있어도 실패). 트리거가 켜져 있을 때는 `python -m agent.run_inbox`를 돌리지 않습니다(회신이 두 번 나간다). 트리거 필터는 라벨 **ID** 기준입니다.
