"""RAG 검색 정확도: 질문마다 상위 3개 조각 안에 정답 문서(와 섹션)가 있는지 잰다. 목표는 문서 기준 90% 이상.

실행: python -m evaluation.eval_rag   (먼저 python -m rag.ingest. 질문 1개당 임베딩 1회, 생성 0회)
임베딩은 같은 입력에 같은 벡터를 주므로 1회만 돌린다 (생성 모델 평가의 3회 반복이 필요 없다).
질문은 테스트 메일과 다르게 직접 만들었다. 정답은 (문서, 섹션 제목 앞부분) 목록이며 하나만 맞으면 된다.
"""
import json
import time
from datetime import datetime
from pathlib import Path

from agent.llm import EMBED_MODEL
from rag.retriever import search

REQUEST_GAP = 2  # 초. 임베딩 분당 한도를 아직 모른다 (CLAUDE.md 4장)
SPECS, DELIVERY, PRICING, FAQ, WARRANTY = ("product_specs.md", "delivery_guide.md", "pricing_policy.md",
                                           "faq.md", "warranty_policy.md")
QUESTIONS = {
    "TS-300은 몇 도까지 측정되나요?": [(SPECS, "TS-300")],
    "HS-100 습도 정확도가 어떻게 되나요?": [(SPECS, "HS-100")],
    "PS-100으로 최대 몇 bar까지 잴 수 있죠?": [(SPECS, "PS-100")],
    "CB-05 케이블은 방수가 되나요?": [(SPECS, "CB-05")],
    "유럽에 수출하려는데 CE 인증 있는 제품인가요?": [(SPECS, "인증 현황")],
    "TS-150을 아직 구할 수 있나요?": [(SPECS, "단종 제품")],
    "Does the TS-200 have an IP67 rating?": [(SPECS, "TS-200")],
    "TS-100 재고가 없으면 생산에 며칠 걸리나요?": [(DELIVERY, "재고가 부족한")],
    "출고하면 송장 번호를 알려 주시나요?": [(DELIVERY, "배송 방법")],
    "재고가 있으면 주문 후 언제 출고되나요?": [(DELIVERY, "재고가 있는")],
    "How long does it take to manufacture GW-10 units when out of stock?": [(DELIVERY, "재고가 부족한")],
    "1,000개 이상 주문하면 할인율이 어떻게 되나요?": [(PRICING, "수량 할인율")],
    "제주도까지 배송하면 배송비가 따로 붙나요?": [(PRICING, "배송비"), (DELIVERY, "배송 방법")],
    "PS-200을 5개만 주문할 수 있나요?": [(PRICING, "최소 주문 수량")],
    "견적을 수락하면 그다음은 어떻게 진행되나요?": [(PRICING, "주문 확정"), (FAQ, "견적서는")],
    "여러 제품 수량을 합쳐서 할인받을 수 있나요?": [(PRICING, "수량 할인율")],
    "What are the payment terms for existing customers?": [(PRICING, "결제 조건")],
    "센서를 PLC에 어떻게 연결하나요?": [(FAQ, "센서는 어떻게 설치")],
    "공인 기관 교정 성적서도 발급되나요?": [(FAQ, "교정 성적서")],
    "테스트용 샘플을 먼저 받아 볼 수 있을까요?": [(FAQ, "샘플")],
    "TS-100을 GW-10에 연결할 수 있나요?": [(FAQ, "GW-10"), (SPECS, "GW-10")],
    "보증 기간이 얼마나 되나요?": [(WARRANTY, "보증 기간")],
    "직원이 센서를 떨어뜨려 고장 났는데 무상 수리 되나요?": [(WARRANTY, "보증 제외")],
    "불량 신고하면 며칠 안에 답을 받을 수 있나요?": [(WARRANTY, "불량 처리")],
    "주문한 제품이 필요 없어졌는데 반품할 수 있나요?": [(WARRANTY, "반품")],
    "How do I report a defective sensor?": [(WARRANTY, "불량 접수")],
}


def grade(hits, expected):
    """(문서가 맞았나, 섹션까지 맞았나, 정답 섹션의 순위 또는 None)."""
    doc = any(h["source"] == src for h in hits for src, _ in expected)
    ranks = [i for i, h in enumerate(hits, 1) for src, sec in expected
             if h["source"] == src and h["section"].startswith(sec)]
    return doc, bool(ranks), min(ranks, default=None)


def main():
    rows = []
    for question, expected in QUESTIONS.items():
        hits = search(question)
        doc, section, rank = grade(hits, expected)
        print(f"{'OK' if section else 'doc' if doc else 'XX'} {question}  → "
              f"{[(h['distance'], h['source'], h['section']) for h in hits]}")
        rows.append({"question": question, "doc": doc, "section": section, "rank": rank,
                     "hits": [{k: h[k] for k in ("source", "section", "distance")} for h in hits]})
        time.sleep(REQUEST_GAP)

    n = len(rows)
    summary = {"doc_top3": sum(r["doc"] for r in rows) / n, "section_top3": sum(r["section"] for r in rows) / n,
               "section_top1": sum(r["rank"] == 1 for r in rows) / n}
    print(f"\n임베딩 {EMBED_MODEL}, 질문 {n}개")
    for k, v in summary.items():
        print(f"  {k:13s} {v:6.0%}")
    out = Path(__file__).resolve().parent / "results" / f"rag_{EMBED_MODEL}_{datetime.now():%m%d-%H%M%S}.json"
    out.write_text(json.dumps({"embed_model": EMBED_MODEL, "summary": summary, "rows": rows},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"결과 저장: {out.relative_to(out.parent.parent.parent)}")


if __name__ == "__main__":
    hit = lambda s, sec: {"source": s, "section": sec}  # noqa: E731  grade 자체 검사 (임베딩 0회)
    assert grade([hit(FAQ, "샘플을 받을 수 있나요?")], [(FAQ, "샘플")]) == (True, True, 1)
    assert grade([hit(FAQ, "x"), hit(SPECS, "GW-10 IoT")], [(FAQ, "GW-10"), (SPECS, "GW-10")]) == (True, True, 2)
    assert grade([hit(FAQ, "x")], [(SPECS, "GW-10")]) == (False, False, None)
    main()
