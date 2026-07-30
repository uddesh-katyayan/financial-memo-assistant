from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class DocumentRef:
    doc_id: str
    filename: str


@dataclass
class SearchHit:
    doc_id: str
    filename: str
    snippet: str
    line_no: int


@dataclass
class DocumentMetadata:
    doc_id: str
    filename: str
    size_bytes: int
    truncated: bool = False


class LocalTxtDocumentStore:
    """Reads all *.txt files from a directory (non-recursive)."""

    def __init__(self, root: Path, glob: str = "*.txt") -> None:
        self.root = Path(root)
        self.glob = glob
        self._cache: dict[str, str] = {}

    def list_documents(self) -> list[DocumentRef]:
        if not self.root.is_dir():
            return []
        paths = sorted(self.root.glob(self.glob), key=lambda p: p.name.lower())
        return [DocumentRef(doc_id=p.name, filename=p.name) for p in paths if p.is_file()]

    def read_document(self, doc_id: str, *, offset: int = 0, limit: int | None = None) -> str:
        path = self.root / doc_id
        if not path.is_file():
            raise FileNotFoundError(doc_id)
        text = path.read_text(encoding="utf-8", errors="replace")
        self._cache[doc_id] = text
        if limit is not None:
            return text[offset : offset + limit]
        if offset:
            return text[offset:]
        return text

    def search(self, query: str, *, limit: int = 20) -> list[SearchHit]:
        q = query.lower()
        hits: list[SearchHit] = []
        for ref in self.list_documents():
            text = self._cache.get(ref.doc_id) or self.read_document(ref.doc_id)
            for i, line in enumerate(text.splitlines(), start=1):
                if q in line.lower():
                    hits.append(
                        SearchHit(
                            doc_id=ref.doc_id,
                            filename=ref.filename,
                            snippet=line.strip()[:200],
                            line_no=i,
                        )
                    )
                    if len(hits) >= limit:
                        return hits
        return hits

    def metadata(self, doc_id: str) -> DocumentMetadata:
        path = self.root / doc_id
        size = path.stat().st_size if path.is_file() else 0
        return DocumentMetadata(doc_id=doc_id, filename=doc_id, size_bytes=size)
