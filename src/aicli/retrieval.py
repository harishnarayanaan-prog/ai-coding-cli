"""Deterministic BM25 retrieval over AST-parsed functions and repository files."""

from __future__ import annotations

import ast
import math
import re
from pathlib import Path

from pydantic import BaseModel, Field

from aicli.repo import RepoScan

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+")


def tokenize(text: str) -> list[str]:
    """Tokenize code/text into lowercase identifier and number tokens."""
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(text):
        # Split camelCase and snake_case for better recall
        parts = re.sub(r"([a-z])([A-Z])", r"\1 \2", raw).replace("_", " ").split()
        tokens.extend(p.lower() for p in parts if p)
        tokens.append(raw.lower())
    return tokens


class CodeChunk(BaseModel):
    """An indexed file or AST symbol chunk with line-range citation."""

    rel_path: str
    symbol: str
    start_line: int
    end_line: int
    text: str

    @property
    def citation(self) -> str:
        """Return path:start-end citation."""
        return f"{self.rel_path}:{self.start_line}-{self.end_line}"


class SearchHit(BaseModel):
    """A ranked BM25 retrieval result."""

    citation: str
    rel_path: str
    symbol: str
    start_line: int
    end_line: int
    score: float
    snippet: str


class BM25Index:
    """In-memory BM25 index over CodeChunk objects."""

    def __init__(self, chunks: list[CodeChunk], *, k1: float = 1.5, b: float = 0.75) -> None:
        self.chunks = chunks
        self.k1 = k1
        self.b = b
        self._doc_tokens: list[list[str]] = [tokenize(f"{c.rel_path} {c.symbol} {c.text}") for c in chunks]
        self._doc_lens: list[int] = [len(t) for t in self._doc_tokens]
        self._avgdl: float = (sum(self._doc_lens) / len(self._doc_lens)) if self._doc_lens else 1.0
        self._tf: list[dict[str, int]] = []
        self._df: dict[str, int] = {}
        for toks in self._doc_tokens:
            counts: dict[str, int] = {}
            for tok in toks:
                counts[tok] = counts.get(tok, 0) + 1
            self._tf.append(counts)
            for tok in counts:
                self._df[tok] = self._df.get(tok, 0) + 1

    def search(self, query: str, *, top_k: int = 5) -> list[SearchHit]:
        """Rank chunks by BM25 score for a query."""
        q_tokens = tokenize(query)
        if not q_tokens or not self.chunks:
            return []
        n_docs = len(self.chunks)
        scores: list[tuple[int, float]] = []
        for idx, tf_map in enumerate(self._tf):
            dl = self._doc_lens[idx]
            score = 0.0
            for term in q_tokens:
                tf = tf_map.get(term, 0)
                if tf == 0:
                    continue
                df = self._df.get(term, 0)
                idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / self._avgdl))
                score += idf * (tf * (self.k1 + 1.0)) / denom
            if score > 0.0:
                scores.append((idx, score))
        scores.sort(key=lambda item: (-item[1], self.chunks[item[0]].citation))
        hits: list[SearchHit] = []
        for idx, score in scores[:top_k]:
            chunk = self.chunks[idx]
            lines = chunk.text.splitlines()
            snippet = "\n".join(lines[:12])
            hits.append(
                SearchHit(
                    citation=chunk.citation,
                    rel_path=chunk.rel_path,
                    symbol=chunk.symbol,
                    start_line=chunk.start_line,
                    end_line=chunk.end_line,
                    score=round(score, 4),
                    snippet=snippet,
                )
            )
        return hits


def extract_chunks(root: Path, scan: RepoScan) -> list[CodeChunk]:
    """Extract AST function/class chunks for Python files and file chunks for others."""
    chunks: list[CodeChunk] = []
    for fmeta in scan.files:
        fpath = root / fmeta.rel_path
        try:
            text = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lines = text.splitlines()
        if fmeta.rel_path.endswith(".py"):
            try:
                tree = ast.parse(text)
                added_ast = False
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        start = getattr(node, "lineno", 1)
                        end = getattr(node, "end_lineno", start)
                        body = "\n".join(lines[start - 1 : end])
                        chunks.append(
                            CodeChunk(
                                rel_path=fmeta.rel_path,
                                symbol=node.name,
                                start_line=start,
                                end_line=end,
                                text=body,
                            )
                        )
                        added_ast = True
                if not added_ast and lines:
                    chunks.append(
                        CodeChunk(
                            rel_path=fmeta.rel_path,
                            symbol="<module>",
                            start_line=1,
                            end_line=len(lines),
                            text=text,
                        )
                    )
                continue
            except SyntaxError:
                pass
        if lines:
            chunks.append(
                CodeChunk(
                    rel_path=fmeta.rel_path,
                    symbol="<file>",
                    start_line=1,
                    end_line=len(lines),
                    text="\n".join(lines[:120]),
                )
            )
    return chunks


class AskResult(BaseModel):
    """Answer with citations from local BM25 retrieval."""

    query: str
    citations: list[SearchHit] = Field(default_factory=list)
    summary: str


class PlanResult(BaseModel):
    """Deterministic change plan grounded in retrieved citations."""

    goal: str
    target_citations: list[str] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    test_framework: str = "unknown"


def ask_repo(root: Path, scan: RepoScan, query: str, *, top_k: int = 5) -> AskResult:
    """Answer a question about the repository using BM25 citations."""
    index = BM25Index(extract_chunks(root, scan))
    hits = index.search(query, top_k=top_k)
    if not hits:
        summary = "No matching symbols or files found in repository."
    else:
        cited = ", ".join(f"{h.symbol} ({h.citation})" for h in hits)
        summary = f"Top matches for '{query}': {cited}."
    return AskResult(query=query, citations=hits, summary=summary)


def plan_change(root: Path, scan: RepoScan, goal: str, *, top_k: int = 5) -> PlanResult:
    """Produce a structured, read-only plan with citations for a change goal."""
    index = BM25Index(extract_chunks(root, scan))
    hits = index.search(goal, top_k=top_k)
    citations = [h.citation for h in hits]
    steps = [
        f"Inspect cited locations: {', '.join(citations) if citations else 'no direct matches found'}.",
        "Draft minimal unified diff (dry-run by default).",
        "Validate diff safety and apply with backup snapshot (--apply).",
        f"Run project tests ({scan.test_framework}) in controlled subprocess.",
    ]
    return PlanResult(
        goal=goal,
        target_citations=citations,
        steps=steps,
        test_framework=scan.test_framework,
    )
