"""data/documents/의 문서를 조각으로 나눠 임베딩한 뒤 Chroma(벡터DB)에 넣는다.

실행: python -m rag.ingest  (문서를 고치면 다시 실행한다. 매번 처음부터 새로 만든다)
"""
from pathlib import Path

import chromadb

from agent.llm import embed

ROOT = Path(__file__).resolve().parent.parent  # 어느 폴더에서 실행해도 같은 경로를 쓰도록
DOCS_DIR = ROOT / "data" / "documents"
DB_PATH = ROOT / "chroma_db"  # .gitignore에 있다. 이 스크립트로 언제든 다시 만들 수 있으니까
COLLECTION = "documents"


def split_sections(path):
    """'## 제목' 단위로 자른다. 문서 하나가 작아서 제목 하나에 주제 하나가 들어 있다."""
    text = path.read_text(encoding="utf-8")
    doc_title = text.splitlines()[0].lstrip("# ")
    sections = text.split("\n## ")[1:]  # 맨 앞(문서 제목)은 버린다
    return [
        {
            "id": f"{path.name}#{i}",
            # 조각만 떼어 봐도 어느 문서인지 알도록 문서 제목을 앞에 붙인다
            "text": f"[{doc_title}] {section.strip()}",
            "meta": {"source": path.name, "section": section.splitlines()[0]},
        }
        for i, section in enumerate(sections)
    ]


def main():
    chunks = [c for path in sorted(DOCS_DIR.glob("*.md")) for c in split_sections(path)]
    vectors = embed([c["text"] for c in chunks], "RETRIEVAL_DOCUMENT")

    client = chromadb.PersistentClient(path=DB_PATH)
    if COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION)  # 지운 문단이 남지 않도록 통째로 새로 만든다
    collection = client.create_collection(COLLECTION, configuration={"hnsw": {"space": "cosine"}})
    collection.add(
        ids=[c["id"] for c in chunks],
        documents=[c["text"] for c in chunks],
        metadatas=[c["meta"] for c in chunks],
        embeddings=vectors,
    )
    print(f"문서 {len(set(c['meta']['source'] for c in chunks))}개, 조각 {collection.count()}개 저장")


if __name__ == "__main__":
    main()
