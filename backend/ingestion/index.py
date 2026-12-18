import json
import os
from typing import Any, Dict, List, Optional
import chromadb
from sentence_transformers import SentenceTransformer

DEFAULT_EMBED_MODEL = "all-MiniLM-L6-v2"
DEFAULT_CHROMA_DIR = "storage/chroma_db"
DEFAULT_COLLECTION = "historical_defects"

_MODEL: Optional[SentenceTransformer] = None
_COLLECTION = None


def get_embedding_model(model_name: str = DEFAULT_EMBED_MODEL) -> SentenceTransformer:
    global _MODEL
    if _MODEL is None:
        _MODEL = SentenceTransformer(model_name)
    return _MODEL


def get_collection(
    persist_dir: str = DEFAULT_CHROMA_DIR,
    collection_name: str = DEFAULT_COLLECTION,
):
    global _COLLECTION
    if _COLLECTION is None:
        os.makedirs(persist_dir, exist_ok=True)
        client = chromadb.PersistentClient(path=persist_dir)
        _COLLECTION = client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )
    return _COLLECTION


def build_chunks_from_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []
    for rec in records:
        defect_id = str(rec.get("defect_id") or rec.get("id") or "unknown")
        ecosystem = str(rec.get("ecosystem") or "unknown")
        component = str(rec.get("component") or "unknown")
        resolution_status = str(rec.get("resolution_status") or "resolved")
        summary = str(rec.get("summary") or rec.get("title") or "")
        resolution = str(rec.get("resolution_summary") or rec.get("resolution") or "")

        sections = {
            "description": f"{summary}\n{rec.get('description', '')}".strip(),
            "stack_trace": str(rec.get("stack_trace") or "").strip(),
            "resolution": resolution.strip(),
        }
        for chunk_type, text in sections.items():
            if not text:
                continue
            chunks.append(
                {
                    "chunk_id": f"{defect_id}_{chunk_type}_0",
                    "text": text,
                    "metadata": {
                        "defect_id": defect_id,
                        "ecosystem": ecosystem,
                        "component": component,
                        "chunk_type": chunk_type,
                        "resolution_status": resolution_status,
                        "summary": summary[:300],
                        "resolution_summary": resolution[:500],
                    },
                }
            )
    return chunks


def index_chunks(
    chunks: List[Dict[str, Any]],
    model_name: str = DEFAULT_EMBED_MODEL,
    persist_dir: str = DEFAULT_CHROMA_DIR,
    collection_name: str = DEFAULT_COLLECTION,
) -> int:
    if not chunks:
        return 0
    model = get_embedding_model(model_name)
    collection = get_collection(persist_dir, collection_name)

    ids = [c["chunk_id"] for c in chunks]
    documents = [c["text"] for c in chunks]
    metadatas = [c["metadata"] for c in chunks]
    embeddings = model.encode(documents, normalize_embeddings=True).tolist()

    collection.upsert(
        ids=ids,
        documents=documents,
        embeddings=embeddings,
        metadatas=metadatas,
    )
    return len(ids)


def retrieve_similar_defects(
    query: str,
    component: Optional[str] = None,
    top_k: int = 5,
    model_name: str = DEFAULT_EMBED_MODEL,
) -> List[Dict[str, Any]]:
    model = get_embedding_model(model_name)
    collection = get_collection()
    if collection.count() == 0:
        return []

    query_vec = model.encode([query], normalize_embeddings=True).tolist()
    where_filter = {"component": component} if component and component != "unknown" else None

    try:
        res = collection.query(
            query_embeddings=query_vec,
            n_results=top_k,
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )
    except Exception:
        res = collection.query(
            query_embeddings=query_vec,
            n_results=top_k,
            include=["documents", "metadatas", "distances"],
        )

    matches: List[Dict[str, Any]] = []
    ids = (res.get("ids") or [[]])[0]
    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    dists = (res.get("distances") or [[]])[0]

    for idx, chunk_id in enumerate(ids):
        dist = dists[idx] if idx < len(dists) else 1.0
        similarity_score = round(max(0.0, min(1.0, 1.0 - float(dist))), 4)
        meta = metas[idx] if idx < len(metas) and metas[idx] else {}
        matches.append(
            {
                "chunk_id": chunk_id,
                "defect_id": meta.get("defect_id", chunk_id),
                "ecosystem": meta.get("ecosystem", "unknown"),
                "component": meta.get("component", "unknown"),
                "chunk_type": meta.get("chunk_type", "description"),
                "summary": meta.get("summary", ""),
                "resolution_summary": meta.get("resolution_summary", ""),
                "document": docs[idx] if idx < len(docs) else "",
                "similarity_score": similarity_score,
            }
        )
    return matches


if __name__ == "__main__":
    sample_records = [
        {
            "defect_id": "bug_101",
            "ecosystem": "apache",
            "component": "auth-service",
            "resolution_status": "resolved",
            "summary": "NullPointerException during session token refresh",
            "description": "TokenManager.refresh throws NullPointerException when refresh token is null.",
            "stack_trace": "java.lang.NullPointerException at TokenManager.refresh(TokenManager.java:84)",
            "resolution_summary": "Added null check on refresh token before calling trim() and returned 401.",
        }
    ]
    os.makedirs("data/processed", exist_ok=True)
    with open("data/processed/sample_defects.json", "w", encoding="utf-8") as f:
        json.dump(sample_records, f, indent=2)
    chunks = build_chunks_from_records(sample_records)
    count = index_chunks(chunks)
    print(f"Indexed {count} chunks into ChromaDB.")