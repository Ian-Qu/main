from __future__ import annotations

import ast
import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable

import faiss
import numpy as np
from pathspec import PathSpec
from sentence_transformers import SentenceTransformer

DEFAULT_IGNORES = [
    ".git/",
    ".venv/",
    "venv/",
    "node_modules/",
    "dist/",
    "build/",
    "__pycache__/",
    "tests/",
    "test/",
]

@dataclass
class Snippet:
    path: str
    qualname: str
    start_line: int
    end_line: int
    source: str
    normalized: str
    hash: str

class NormalizeNames(ast.NodeTransformer):
    def __init__(self) -> None:
        self.mapping: dict[str, str] = {}
        self.counter = 0

    def _alias(self, name: str) -> str:
        if name not in self.mapping:
            self.counter += 1
            self.mapping[name] = f"v{self.counter}"
        return self.mapping[name]

    def visit_Name(self, node: ast.Name) -> ast.AST:
        if isinstance(node.ctx, (ast.Load, ast.Store, ast.Del)):
            return ast.copy_location(ast.Name(id=self._alias(node.id), ctx=node.ctx), node)
        return node

    def visit_arg(self, node: ast.arg) -> ast.arg:
        node.arg = self._alias(node.arg)
        return node


def load_ignore_spec(repo: Path) -> PathSpec:
    patterns = list(DEFAULT_IGNORES)
    gitignore = repo / ".gitignore"
    if gitignore.exists():
        patterns.extend(gitignore.read_text(encoding="utf-8").splitlines())
    return PathSpec.from_lines("gitwildmatch", patterns)


def iter_python_files(repo: Path) -> Iterable[Path]:
    spec = load_ignore_spec(repo)
    for path in repo.rglob("*.py"):
        rel = path.relative_to(repo).as_posix()
        if spec.match_file(rel):
            continue
        yield path


def normalize_source(source: str) -> str:
    tree = ast.parse(source)
    tree = NormalizeNames().visit(tree)
    ast.fix_missing_locations(tree)
    dumped = ast.dump(tree, annotate_fields=False, include_attributes=False)
    return dumped


def extract_snippets(repo: Path, min_lines: int) -> list[Snippet]:
    snippets: list[Snippet] = []
    for file_path in iter_python_files(repo):
        text = file_path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        lines = text.splitlines()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and getattr(node, "end_lineno", None):
                length = node.end_lineno - node.lineno + 1
                if length < min_lines:
                    continue
                source = "\n".join(lines[node.lineno - 1: node.end_lineno])
                normalized = normalize_source(source)
                snippets.append(Snippet(
                    path=file_path.relative_to(repo).as_posix(),
                    qualname=node.name,
                    start_line=node.lineno,
                    end_line=node.end_lineno,
                    source=source,
                    normalized=normalized,
                    hash=hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
                ))
    return snippets


def exact_duplicate_groups(snippets: list[Snippet]) -> list[list[Snippet]]:
    groups: dict[str, list[Snippet]] = defaultdict(list)
    for snippet in snippets:
        groups[snippet.hash].append(snippet)
    return [items for items in groups.values() if len(items) > 1]


def near_duplicate_groups(snippets: list[Snippet], similarity_threshold: float) -> list[list[Snippet]]:
    if len(snippets) < 2:
        return []
    model = SentenceTransformer("sentence-transformers/paraphrase-MiniLM-L6-v2")
    texts = [s.normalized for s in snippets]
    embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    arr = np.asarray(embeddings, dtype="float32")
    index = faiss.IndexFlatIP(arr.shape[1])
    index.add(arr)
    scores, neighbors = index.search(arr, 6)
    seen: set[tuple[int, ...]] = set()
    groups: list[list[Snippet]] = []
    for i, row in enumerate(neighbors):
        members = sorted({int(j) for j, score in zip(row, scores[i]) if j != -1 and score >= similarity_threshold})
        if len(members) < 2:
            continue
        key = tuple(members)
        if key in seen:
            continue
        seen.add(key)
        groups.append([snippets[m] for m in members])
    exact_hashes = {tuple(sorted(s.hash for s in group)) for group in exact_duplicate_groups(snippets)}
    filtered = []
    for group in groups:
        hashes = tuple(sorted(s.hash for s in group))
        if hashes not in exact_hashes:
            filtered.append(group)
    return filtered


def choose_canonical(group: list[Snippet]) -> Snippet:
    return max(group, key=lambda s: (len(s.source), -s.start_line))


def build_plan(repo: Path, min_lines: int = 6, similarity_threshold: float = 0.90) -> dict:
    snippets = extract_snippets(repo, min_lines=min_lines)
    exact = exact_duplicate_groups(snippets)
    near = near_duplicate_groups(snippets, similarity_threshold=similarity_threshold)
    clusters = []
    cluster_id = 1
    for kind, groups in (("exact", exact), ("near", near)):
        for group in groups:
            canonical = choose_canonical(group)
            clusters.append({
                "cluster_id": f"cluster-{cluster_id:03d}",
                "kind": kind,
                "canonical": asdict(canonical),
                "members": [asdict(s) for s in group],
                "recommended_action": "extract_shared_helper_or_replace_calls",
            })
            cluster_id += 1
    report_lines = [
        "# Duplicate code report",
        "",
        f"Scanned `{repo}`",
        "",
        f"- Functions analyzed: {len(snippets)}",
        f"- Exact duplicate clusters: {len(exact)}",
        f"- Near duplicate clusters: {len(near)}",
        "",
    ]
    for cluster in clusters:
        report_lines.append(f"## {cluster['cluster_id']} ({cluster['kind']})")
        report_lines.append(f"Canonical: `{cluster['canonical']['path']}:{cluster['canonical']['start_line']}`")
        for member in cluster["members"]:
            report_lines.append(f"- `{member['path']}:{member['start_line']}-{member['end_line']}` `{member['qualname']}`")
        report_lines.append("")
    return {
        "repo": str(repo),
        "settings": {"min_lines": min_lines, "similarity_threshold": similarity_threshold},
        "summary": {
            "functions_analyzed": len(snippets),
            "exact_clusters": len(exact),
            "near_clusters": len(near),
        },
        "clusters": clusters,
        "report_markdown": "\n".join(report_lines),
    }
