---
name: doc-check
description: 이번 브랜치의 코드 변경 때문에 낡은 안내 문서(폴더별 AGENTS.md, 루트 AGENTS.md, ARCHITECTURE.md, ADR)가 있는지 점검하고 고친다. PR을 열거나 push하기 전, push 훅이 "문서 점검"을 알렸을 때, "문서 점검해 줘", "낡은 문서 있어?"에 쓴다.
---

# 문서 점검

코드 변경을 읽고, 그 변경 때문에 **사실이 아니게 된 문장**만 찾아 고친다. 문장 다듬기나 새 설명 늘리기는 하지 않는다.

## 1. 변경 읽기

```bash
git status --short
git diff --stat origin/main...HEAD
git diff origin/main...HEAD -- <폴더>
```

커밋하지 않은 수정도 `git diff HEAD`로 함께 본다. 다른 브랜치 위에 쌓은 브랜치라면 `origin/main` 대신 바로 아래 브랜치를 기준으로 본다.

## 2. 문서와 대조

바뀐 코드가 아래에 해당할 때만 그 문서를 열어, 적힌 내용을 지금 코드와 하나씩 맞춰 본다.

| 바뀐 것 | 볼 문서 |
|---|---|
| 폴더의 파일·함수 이름, 맡은 일, 부르는 곳·불리는 곳, 자주 고치는 곳, 확인 명령 | 그 폴더의 `AGENTS.md` |
| 새 폴더, 실행·검사 명령, 코딩 규칙, 함정 | 루트 `AGENTS.md` |
| 모듈 사이 import·네트워크 호출, 그래프 노드·분기, 저장 위치 | `ARCHITECTURE.md` (노드·분기·입구·외부 서비스는 `docs/architecture.svg`·PNG, README, `docs/design.md`도) |
| `docs/adr/`의 결정을 뒤집거나 새로 정한 것 | 해당 ADR, `docs/adr/README.md` 표, 루트 `AGENTS.md`의 "확정된 결정" 표 |

함수 안쪽만 바뀌어 문서의 문장이 여전히 맞으면 고치지 않는다. "고칠 것 없음"도 정상 결과다.

## 3. 고치거나 보고

- **고친다**: 코드를 보면 답이 하나인 사실(이름, 경로, 표의 줄, 명령, 연결).
- **고치지 말고 묻는다**: 결정의 이유, 업무 규칙(`docs/requirements.md`), ADR의 결정이 바뀐 경우. 코드만 보고 이유를 지어내지 않는다.

고쳤으면 `python -m pytest tests/test_doc_paths.py`로 경로를 확인한다.

## 4. 보고

문서마다 한 줄로: `고침`(무엇을), `확인 필요`(무엇을 정해야 하는지), `그대로`(왜 여전히 맞는지). 커밋은 사용자가 맡긴 작업 범위일 때만 한다.
