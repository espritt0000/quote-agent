"""질문과 뜻이 가까운 문서 조각을 Chroma에서 찾는다. 먼저 python -m rag.ingest로 DB를 만들어 둔다.

확인: python -m rag.retriever → "retriever 확인 통과"
"""
import logging
from functools import cache

import chromadb

from agent.llm import embed
from rag.ingest import COLLECTION, DB_PATH

log = logging.getLogger(__name__)


@cache  # 처음 검색할 때 연다. 임포트만 해도 chroma_db/ 폴더가 생기지 않게
def _client():
    return chromadb.PersistentClient(path=DB_PATH)


def search(query, k=3):
    """가까운 순서로 조각 k개를 돌려준다. distance는 0에 가까울수록 뜻이 비슷하다(코사인 거리)."""
    vector = embed([query], "RETRIEVAL_QUERY")
    # 매번 가져온다: ingest가 컬렉션을 새로 만들면 예전에 잡아 둔 것은 못 쓰게 된다
    collection = _client().get_collection(COLLECTION)
    result = collection.query(query_embeddings=vector, n_results=k)
    hits = [
        {"source": meta["source"], "section": meta["section"], "text": text, "distance": round(dist, 3)}
        for text, meta, dist in zip(result["documents"][0], result["metadatas"][0], result["distances"][0])
    ]
    log.info("RAG 검색 [%s] → %s", query, [(h["distance"], h["source"], h["section"]) for h in hits])
    return hits


if __name__ == "__main__":
    # 테스트 메일과 다른, 직접 만든 질문. 정답 문서가 상위 3개 안에 있어야 한다.
    checks = {
        "고압 배관에 쓸 방폭 센서가 있나요?": "product_specs.md",
        "처음 거래하는데 결제는 어떻게 하나요?": "pricing_policy.md",
        "재고가 모자라면 일부만 먼저 받을 수 있나요?": "delivery_guide.md",
        "설치 후 6개월 만에 고장 났어요. 무상 수리 되나요?": "warranty_policy.md",
        "Can I get a calibration certificate with the sensors?": "faq.md",
    }
    for query, expected in checks.items():
        hits = search(query)
        print(query)
        for h in hits:
            print(f"   {h['distance']}  {h['source']} / {h['section']}")
        assert expected in [h["source"] for h in hits], f"{expected}가 상위 3개에 없다"
    print("retriever 확인 통과")
