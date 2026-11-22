"""분류·추출 정확도 측정: 테스트 메일을 extract()에 넣고 정답표와 칸마다 비교한다.

실행: python -m evaluation.eval_extract            (개발용 20개)
      python -m evaluation.eval_extract holdout    (확인용 5개. 10일차에 한 번만 돌린다)
정답표는 이 파일에서만 읽는다. 에이전트 코드는 정답표를 모른다 (과적합 방지).
"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from agent.llm import MODEL
from agent.nodes.extract import extract

DATA = Path(__file__).resolve().parent.parent / "data" / "emails"
REQUEST_GAP = 4  # 초. 무료 등급은 분당 15회라 4초 간격이면 넘지 않는다


def normalize(name):
    return (name or "").replace("(주)", "").replace("주식회사", "").replace(" ", "").lower()


def compare(result, answer):
    """칸별로 맞았는지(True/False)를 돌려준다."""
    return {
        "types": {t.value for t in result.types} == set(answer["types"]),
        "company": normalize(result.company) == normalize(answer["company"]),
        "items": {(i.code, i.quantity) for i in result.items} == {(i["code"], i["quantity"]) for i in answer["items"]},
        "desired_date": result.desired_date == answer["desired_date"],
        "has_question": bool(result.questions) == answer["has_question"],
        "discount_request": bool(result.discount_request) == answer["discount_request"],
        "language": result.language == answer["language"],
    }


def main(split):
    mails = json.loads((DATA / f"{split}_emails.json").read_text(encoding="utf-8"))
    answers = {a["id"]: a for a in json.loads((DATA / f"{split}_answers.json").read_text(encoding="utf-8"))}
    rows = []
    for mail in mails:
        started = time.time()
        result = extract({"from_name": mail["sender_name"], "subject": mail["subject"],
                          "date": datetime.fromisoformat(mail["received_at"]), "body": mail["body"]})
        seconds = time.time() - started
        checks = compare(result, answers[mail["id"]])
        wrong = [field for field, ok in checks.items() if not ok]
        print(f"{mail['id']} {'OK' if not wrong else 'XX ' + ', '.join(wrong)} ({seconds:.1f}초)")
        got = result.model_dump(mode="json")
        got["has_question"] = got["questions"]
        for field in wrong:
            print(f"     {field}: 결과 {got[field]} / 정답 {answers[mail['id']][field]}")
        rows.append({"id": mail["id"], "checks": checks, "seconds": round(seconds, 2),
                     "result": result.model_dump(mode="json")})
        time.sleep(REQUEST_GAP)

    fields = rows[0]["checks"].keys()
    accuracy = {f: sum(r["checks"][f] for r in rows) / len(rows) for f in fields}
    all_correct = sum(all(r["checks"].values()) for r in rows) / len(rows)
    print(f"\n모델 {MODEL}, 메일 {len(rows)}개, 평균 {sum(r['seconds'] for r in rows) / len(rows):.1f}초")
    for f, acc in accuracy.items():
        print(f"  {f:17s} {acc:6.0%}")
    print(f"  {'모든 칸 정답':15s} {all_correct:6.0%}")

    out = Path(__file__).resolve().parent / "results" / f"extract_{split}_{MODEL}_{datetime.now():%m%d-%H%M%S}.json"  # 3회 반복 결과를 모두 남긴다
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"model": MODEL, "accuracy": accuracy, "all_correct": all_correct, "rows": rows},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"결과 저장: {out.relative_to(out.parent.parent.parent)}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dev")
