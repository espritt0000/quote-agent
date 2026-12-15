# rag/ 안내

`data/documents/`의 사양서·정책 문서를 조각으로 나눠 Chroma에 넣고, 질문과 가까운 조각을 찾습니다. 전체 구조는 [../ARCHITECTURE.md](../ARCHITECTURE.md).

## 맡은 일 (Purpose)

| 파일 | 하는 일 |
|---|---|
| `ingest.py` | 문서를 `## 제목` 단위로 잘라(`split_sections`) 임베딩 후 `chroma_db/`에 새로 만든다 (`main`) |
| `retriever.py` | `search(query, k=3)`: 질문 임베딩 → 가까운 조각 k개 (출처 문서·섹션 포함) |

## 다른 폴더와의 연결 (Dependencies)

- 부르는 곳: `agent.llm.embed` (임베딩도 LLM 파일 한 곳에서만)
- 불리는 곳: `agent/nodes/answer.py`(답변 근거), `evaluation/eval_rag.py`(검색 정확도)
- 데이터: 원본 `data/documents/*.md` → 결과 `chroma_db/` (Git 제외, 언제든 다시 만든다)

## 자주 고치는 곳 (Common changes)

| 하고 싶은 것 | 고칠 곳 |
|---|---|
| 문서 내용 | `data/documents/` 수정 → `python -m rag.ingest` 다시. 정책은 `docs/requirements.md` 9장 목록과 같아야 한다 |
| 자르는 단위 | `ingest.split_sections()` |
| 가져오는 조각 수 | `retriever.search()`의 `k`(기본 3)와 `agent/nodes/answer.py`의 `search(...)[:k]` |

## 확인 (Verify)

```bash
python -m rag.ingest         # "문서 5개, 조각 31개 저장" (임베딩 요청)
python -m rag.retriever      # "retriever 확인 통과"
python -m evaluation.eval_rag  # 질문 26개, 임베딩 26회
```

> **주의:** 검색은 답이 없어도 가장 가까운 조각을 돌려줍니다. "답이 있는가"는 거리 숫자가 아니라 `answer.py`의 LLM이 판단합니다. `retriever`는 첫 검색 때 DB를 열어, 임포트만으로 `chroma_db/`가 생기지 않습니다(`tests/test_imports.py`가 확인).
