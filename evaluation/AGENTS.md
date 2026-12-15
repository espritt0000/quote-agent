# evaluation/ 안내

에이전트 성능을 정답표와 비교해 숫자로 재는 스크립트입니다. 결과 파일은 `results/`, 정리는 [docs/evaluation.md](../docs/evaluation.md).

## 맡은 일 (Purpose)

| 파일 | 재는 것 | Gemini 요청 | 실제 발송 |
|---|---|---|---|
| `eval_extract.py` | 분류·추출 정확도 (`dev`, `attack`, `holdout`) | 메일당 생성 1회 | 없음 |
| `eval_rag.py` | 검색 상위 3개 안에 정답 문서 | 질문당 임베딩 1회 | 없음 |
| `eval_graph.py` | 전체 흐름: 견적 금액·승인 여부·처리 시간 | 생성 약 50회 | **있음** (승인 불필요 메일) |
| `run_graph.py` | 메일 ID를 골라 그래프를 돌려 보기 (정답표 안 봄) | 메일당 1~3회 | **있음** |
| `load_inbox.py` | 테스트 메일을 IMAP으로 Gmail 라벨에 넣기 (발송 아님) | 0 | 없음 |

## 다른 폴더와의 연결 (Dependencies)

- 부르는 곳: `agent.graph`, `agent.nodes.extract`, `agent.llm`(모델 이름), `rag.retriever`, `agent.services.mail_client`
- 데이터: `data/emails/*_emails.json`(메일)과 `*_answers.json`(정답표)
- **정답표는 이 폴더에서만 읽습니다.** 에이전트 코드·프롬프트에 정답이나 테스트 메일 내용을 넣지 않습니다(과적합 방지).

## 자주 고치는 곳 (Common changes)

| 하고 싶은 것 | 고칠 곳 |
|---|---|
| 비교하는 칸 | `eval_extract.compare()` |
| RAG 질문·정답 | `eval_rag.QUESTIONS` |
| 요청 간격 (429가 잦을 때) | 각 파일의 `REQUEST_GAP` (무료 등급 분당 15회) |
| 새 메일 묶음 | `data/emails/`에 `<이름>_emails.json`·`_answers.json`. `run_graph`로 돌리려면 `run_graph.load_mails()`의 묶음 목록에 추가 |

## 확인 (Verify)

```bash
python -m evaluation.eval_extract dev   # 생성 모델은 3회씩 돌려 비교한다
python -m evaluation.eval_rag
```

> **주의:** Gemini 무료 한도는 하루 500회(17시 초기화)입니다. 큰 평가는 돌리기 전에 예상 요청 수를 말합니다. `eval_graph`는 먼저 `odoo/reset.sh`, 회마다 reset. `holdout`(확인용 5개)은 다시 돌리지 않습니다.
