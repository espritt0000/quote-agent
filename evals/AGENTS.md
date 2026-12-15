# evals/ 안내

코딩 에이전트(Claude Code)가 이 저장소에서 일을 잘하는지 재는 시험입니다. 메일을 처리하는 에이전트의 평가는 `evaluation/`입니다.

## 맡은 일 (Purpose)

| 위치 | 하는 일 |
|---|---|
| `run.py` | 커밋된 파일로 사본을 만들고, `claude -p`로 작업을 시키고, 판정해 기록한다 |
| `tasks/` | 작업마다 파일 하나: 시킬 말(`PROMPT`)과 판정 검사(pytest 함수) |
| `results/` | 실행마다 JSON 하나: 성공 여부, 토큰, 시간, 비용, 커밋, 모델 |

**성공**은 모든 항목 통과입니다. 공통 항목은 제한 시간(15분) 안에 끝남, 기존 pytest 통과, 검사 수가 줄지 않음이고, 나머지는 작업 파일에 있습니다.

## 다른 폴더와의 연결 (Dependencies)

- 부르는 곳: `claude` 명령(PC에 로그인된 것), `git`, `tests/`(사본에서 전체 실행)
- 판정 검사는 사본 안에서 `agent`·`dashboard`를 import한다. Odoo·Gmail·Gemini는 부르지 않는다.

## 자주 고치는 곳 (Common changes)

| 하고 싶은 것 | 고칠 곳 |
|---|---|
| 새 작업 | `tasks/`에 파일 추가. 맞는 수정과 흔한 실수를 판정 점검 표에도 추가 |
| 모델·횟수 | `--model`, `--runs` (기본 sonnet, 3회) |

## 확인 (Verify)

```bash
python -m pytest evals/tasks    # 판정 코드 점검. Claude 호출 0회
python -m evals.run             # 작업마다 3회. Claude 사용량을 쓴다
```

> **주의:** 사본은 HEAD로 만듭니다. 고친 문서의 효과를 재려면 먼저 커밋합니다. 사본에는 `tasks/`·`results/`의 내용이 없습니다. 에이전트가 판정 기준을 보면 시험이 되지 않기 때문이라, 이 안내에도 작업별 정답을 적지 않습니다.
