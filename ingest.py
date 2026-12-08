"""Source ingestion + lightweight retrieval (no heavy ML deps)."""
import io
import math
import re
from collections import Counter
from dataclasses import dataclass

import requests
from bs4 import BeautifulSoup


@dataclass
class Source:
    name: str
    text: str


def read_pdf(data: bytes) -> str:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    return "\n".join((p.extract_text() or "") for p in reader.pages)


def read_docx(data: bytes) -> str:
    import docx
    d = docx.Document(io.BytesIO(data))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text for c in row.cells))
    return "\n".join(parts)


def read_url(url: str) -> str:
    r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript"]):
        tag.decompose()
    return re.sub(r"\n{3,}", "\n\n", soup.get_text("\n")).strip()


def read_upload(name: str, data: bytes) -> str:
    n = name.lower()
    if n.endswith(".pdf"):
        return read_pdf(data)
    if n.endswith(".docx"):
        return read_docx(data)
    return data.decode("utf-8", errors="ignore")


def build_context(sources, max_chars=24000) -> str:
    """Concatenate sources, sharing the character budget fairly between them."""
    sources = [s for s in sources if s.text.strip()]
    if not sources:
        return ""
    per = max_chars // len(sources)
    parts = []
    for s in sources:
        body = s.text.strip()
        if len(body) > per:
            body = body[:per] + " …[truncated]"
        parts.append(f"=== SOURCE: {s.name} ===\n{body}")
    return "\n\n".join(parts)


# ---------- tiny BM25 for chat retrieval ----------
def _tok(s):
    return re.findall(r"[a-z0-9]+", s.lower())


def chunk(sources, size=1200, overlap=150):
    out = []
    for s in sources:
        t = s.text
        i = 0
        while i < len(t):
            out.append((s.name, t[i:i + size]))
            i += size - overlap
    return out


def retrieve(sources, query, k=6, size=1200):
    chunks = chunk(sources, size)
    if not chunks:
        return []
    docs = [_tok(c[1]) for c in chunks]
    avg = sum(len(d) for d in docs) / len(docs) or 1
    df = Counter()
    for d in docs:
        df.update(set(d))
    q = _tok(query)
    N = len(docs)
    scores = []
    for idx, d in enumerate(docs):
        tf = Counter(d)
        sc = 0.0
        for w in q:
            if w in tf:
                idf = math.log(1 + (N - df[w] + 0.5) / (df[w] + 0.5))
                sc += idf * tf[w] * 2.2 / (tf[w] + 1.2 * (0.25 + 0.75 * len(d) / avg))
        scores.append((sc, idx))
    scores.sort(reverse=True)
    return [chunks[i] for sc, i in scores[:k] if sc > 0] or chunks[:k]
