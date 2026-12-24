"""Transcript chunking, embeddings and vector search for chat (ChromaDB).

Every chunk is stored with its owner's ``user_id`` and every query filters on it.
The database ownership check happens first (``api.repository``); this filter means
a mistake there still couldn't return another user's text.
"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Sequence
from dataclasses import dataclass

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from core.logging_config import get_logger
from core.transcriber import Segment

logger = get_logger(__name__)

# Short chunks keep a citation close to the moment it refers to, and fit the
# embedding model's input limit (128 tokens for the default model).
CHUNK_CHARS = 320
# Changing how chunks are built? Raise this: old vectors live in another collection.
INDEX_VERSION = 1


def chunk_segments(segments: Sequence[Segment], text: str = "", max_chars: int = CHUNK_CHARS) -> list[Document]:
    """Group whole segments into overlapping chunks with start/end times.

    ``first``/``last`` are segment positions. Consecutive chunks share one segment,
    so a sentence split across a boundary is still found together. A transcript
    without segments is split by length and has no times (``start`` is -1).
    """
    if not segments:
        splitter = RecursiveCharacterTextSplitter(chunk_size=max_chars, chunk_overlap=max_chars // 6)
        return [
            Document(page_content=part, metadata={"chunk": i, "start": -1.0, "end": -1.0, "first": -1, "last": -1})
            for i, part in enumerate(splitter.split_text(text))
        ]

    chunks: list[Document] = []
    first = 0
    while first < len(segments):
        last, size = first, len(segments[first].text)
        while last + 1 < len(segments) and size + 1 + len(segments[last + 1].text) <= max_chars:
            last += 1
            size += 1 + len(segments[last].text)
        chunks.append(Document(
            page_content=" ".join(s.text for s in segments[first:last + 1]),
            metadata={"chunk": len(chunks), "start": float(segments[first].start), "end": float(segments[last].end),
                      "first": first, "last": last},
        ))
        if last == len(segments) - 1:
            break
        first = last if last > first else last + 1
    return chunks


class SentenceTransformerEmbeddings(Embeddings):
    """LangChain embeddings backed by a local sentence-transformers model."""

    def __init__(self, model_name: str):
        self.model_name = model_name
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer  # lazy: pulls in torch

                logger.info("Loading embedding model: %s", self.model_name)
                self._model = SentenceTransformer(self.model_name)
            return self._model

    def _encode(self, texts: list[str], kind: str) -> list[list[float]]:
        # E5 models are trained with these prefixes.
        if "e5-" in self.model_name.lower():
            texts = [f"{kind}: {t}" for t in texts]
        return self._load().encode(texts, normalize_embeddings=True, show_progress_bar=False).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._encode(texts, "passage") if texts else []

    def embed_query(self, text: str) -> list[float]:
        return self._encode([text], "query")[0]


@dataclass(frozen=True)
class Hit:
    document: Document
    score: float  # cosine similarity

    @property
    def chunk(self) -> int:
        return self.document.metadata["chunk"]


class TranscriptIndex:
    def __init__(self, embeddings: Embeddings, model_name: str, path: str | None = None):
        """``path=None`` keeps everything in memory (tests)."""
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        options = ChromaSettings(anonymized_telemetry=False)
        client = (chromadb.PersistentClient(path, settings=options) if path
                  else chromadb.EphemeralClient(settings=options))
        # Vectors from different models can't be compared, so each model has its own collection.
        key = hashlib.sha256(f"{model_name}|{INDEX_VERSION}|{CHUNK_CHARS}".encode()).hexdigest()[:16]
        self._client = client
        self._collection = client.get_or_create_collection(
            f"transcripts-{key}", metadata={"hnsw:space": "cosine"}, embedding_function=None,
        )
        self.embeddings = embeddings
        self._lock = threading.Lock()

    def ensure(self, user_id, transcript_id, video_id, chunks: list[Document]) -> None:
        """Index a transcript unless it already is. Safe to repeat: ids are stable."""
        with self._lock:
            stored = self._collection.get(where={"transcript_id": str(transcript_id)}, include=[])
            if len(stored["ids"]) == len(chunks):
                return
            vectors = self.embeddings.embed_documents([c.page_content for c in chunks])
            self._collection.upsert(
                ids=[f"{transcript_id}:{c.metadata['chunk']}" for c in chunks],
                embeddings=vectors,
                documents=[c.page_content for c in chunks],
                metadatas=[{**c.metadata, "user_id": str(user_id), "transcript_id": str(transcript_id),
                            "video_id": str(video_id)} for c in chunks],
            )
        logger.info("Indexed transcript %s (%d chunks)", transcript_id, len(chunks))

    def search(self, user_id, transcript_id, query: str, k: int) -> list[Hit]:
        found = self._collection.query(
            query_embeddings=[self.embeddings.embed_query(query)],
            n_results=k,
            where={"$and": [{"user_id": str(user_id)}, {"transcript_id": str(transcript_id)}]},
            include=["documents", "metadatas", "distances"],
        )
        return [
            Hit(Document(page_content=text, metadata=dict(meta)), 1.0 - distance)
            for text, meta, distance in zip(found["documents"][0], found["metadatas"][0], found["distances"][0])
        ]

    def delete_video(self, user_id, video_id) -> None:
        """Remove a video's vectors from every collection, including ones from older models."""
        where = {"$and": [{"user_id": str(user_id)}, {"video_id": str(video_id)}]}
        for collection in self._client.list_collections():
            collection.delete(where=where)
