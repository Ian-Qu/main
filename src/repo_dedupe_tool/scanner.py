from __future__ import annotations

import ast
import hashlib
import io
import keyword
import tokenize
from collections import defaultdict
from dataclasses import asdict, dataclass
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
    extraction_mode: str = "ast"

    @property
    def line_count(self) -> int:
        return self.end_line - self.start_line + 1

    @property
    def location_key(self) -> tuple[str, int, int]:
        return (self.path, self.start_line, self.end_line)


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

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node.name = "FUNC"
        self.generic_visit(node)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        node.name = "ASYNC_FUNC"
        self.generic_visit(node)
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        node.name = "CLASS"
        self.generic_visit(node)
        return node


class UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))
        self.rank = [0] * size

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra = self.find(a)
        rb = self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            self.parent[ra] = rb
        elif self.rank[ra] > self.rank[rb]:
            self.parent[rb] = ra
        else:
            self.parent[rb] = ra
            self.rank[ra] += 1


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
    return ast.dump(tree, annotate_fields=False, include_attributes=False)


def normalize_source_fallback(source: str) -> str:
    out: list[str] = []
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        for tok_type, tok_str, *_ in tokens:
            if tok_type in {
                tokenize.COMMENT,
                tokenize.NL,
                tokenize.NEWLINE,
                tokenize.INDENT,
                tokenize.DEDENT,
                tokenize.ENCODING,
            }:
                continue
            if tok_type == tokenize.NAME:
                if tok_str in keyword.kwlist:
                    out.append(tok_str)
                elif tok_str in {"def", "async", "class"}:
                    out.append(tok_str)
                else:
                    out.append("IDENT")
            elif tok_type == tokenize.NUMBER:
                out.append("NUMBER")
            elif tok_type == tokenize.STRING:
                out.append("STRING")
            else:
                out.append(tok_str)
    except tokenize.TokenError:
        compact = []
        for line in source.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                compact.append(stripped)
        return " ".join(compact)
    return " ".join(out)


def _line_indent(line: str) -> int:
    expanded = line.expandtabs(8)
    return len(expanded) - len(expanded.lstrip(" "))


def _qualname_map(tree: ast.AST) -> dict[ast.AST, str]:
    qualnames: dict[ast.AST, str] = {}

    def walk(node: ast.AST, parents: list[str]) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                walk(child, parents + [child.name])
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualnames[child] = ".".join(parents + [child.name]) if parents else child.name
                walk(child, parents + [child.name])
            else:
                walk(child, parents)

    walk(tree, [])
    return qualnames


def extract_snippets_with_ast(text: str, rel_path: str, min_lines: int) -> list[Snippet]:
    snippets: list[Snippet] = []
    tree = ast.parse(text)
    qualnames = _qualname_map(tree)
    lines = text.splitlines()

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        end_lineno = getattr(node, "end_lineno", None)
        if end_lineno is None:
            continue
        length = end_lineno - node.lineno + 1
        if length < min_lines:
            continue
        source = "\n".join(lines[node.lineno - 1 : end_lineno])
        normalized = normalize_source(source)
        snippets.append(
            Snippet(
                path=rel_path,
                qualname=qualnames.get(node, node.name),
                start_line=node.lineno,
                end_line=end_lineno,
                source=source,
                normalized=normalized,
                hash=hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
                extraction_mode="ast",
            )
        )
    return snippets


def extract_snippets_fallback(text: str, rel_path: str, min_lines: int) -> list[Snippet]:
    snippets: list[Snippet] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.lstrip()
        if stripped.startswith("def ") or stripped.startswith("async def "):
            start = i
            indent = _line_indent(line)
            j = i + 1
            while j < len(lines):
                current = lines[j]
                current_stripped = current.strip()
                if current_stripped == "":
                    j += 1
                    continue
                current_indent = _line_indent(current)
                if current_indent <= indent and current_stripped.startswith(("def ", "async def ", "class ")):
                    break
                if current_indent <= indent and not current.startswith((" ", "\t")):
                    break
                j += 1
            end = j
            source = "\n".join(lines[start:end]).rstrip() + "\n"
            length = end - start
            if length >= min_lines:
                header = stripped.split("(", 1)[0].replace("async ", "").replace("def ", "").strip()
                normalized = normalize_source_fallback(source)
                snippets.append(
                    Snippet(
                        path=rel_path,
                        qualname=header,
                        start_line=start + 1,
                        end_line=end,
                        source=source,
                        normalized=normalized,
                        hash=hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
                        extraction_mode="fallback",
                    )
                )
            i = end
            continue
        i += 1
    return snippets


def extract_snippets(repo: Path, min_lines: int) -> tuple[list[Snippet], list[dict]]:
    snippets: list[Snippet] = []
    parse_issues: list[dict] = []
    for file_path in iter_python_files(repo):
        rel_path = file_path.relative_to(repo).as_posix()
        text = file_path.read_text(encoding="utf-8", errors="replace")
        try:
            snippets.extend(extract_snippets_with_ast(text, rel_path, min_lines))
        except SyntaxError as exc:
            fallback = extract_snippets_fallback(text, rel_path, min_lines)
            parse_issues.append(
                {
                    "path": rel_path,
                    "error": str(exc),
                    "fallback_snippets": len(fallback),
                }
            )
            snippets.extend(fallback)
    return snippets, parse_issues


def exact_duplicate_groups(snippets: list[Snippet]) -> list[list[Snippet]]:
    groups: dict[str, list[Snippet]] = defaultdict(list)
    for snippet in snippets:
        groups[snippet.hash].append(snippet)
    return [sorted(items, key=lambda s: (s.path, s.start_line, s.end_line)) for items in groups.values() if len(items) > 1]


def _same_size_band(a: Snippet, b: Snippet) -> bool:
    bigger = max(a.line_count, b.line_count)
    smaller = min(a.line_count, b.line_count)
    if smaller == 0:
        return False
    return (bigger / smaller) <= 1.5


def near_duplicate_groups(snippets: list[Snippet], similarity_threshold: float) -> list[list[Snippet]]:
    if len(snippets) < 2:
        return []

    exact_groups = exact_duplicate_groups(snippets)
    exact_locations = {loc for group in exact_groups for s in group for loc in [s.location_key]}
    candidates = [s for s in snippets if s.location_key not in exact_locations]
    if len(candidates) < 2:
        return []

    model = SentenceTransformer("sentence-transformers/paraphrase-MiniLM-L6-v2")
    texts = [s.normalized for s in candidates]
    embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    arr = np.asarray(embeddings, dtype="float32")

    index = faiss.IndexFlatIP(arr.shape[1])
    index.add(arr)
    k = min(8, len(candidates))
    scores, neighbors = index.search(arr, k)

    uf = UnionFind(len(candidates))
    reciprocal_edges: set[tuple[int, int]] = set()

    for i in range(len(candidates)):
        neighbor_set = {int(j) for j, score in zip(neighbors[i], scores[i]) if j != -1 and j != i and score >= similarity_threshold}
        for j in neighbor_set:
            reverse_set = {int(n) for n, score in zip(neighbors[j], scores[j]) if n != -1 and n != j and score >= similarity_threshold}
            if i in reverse_set:
                edge = tuple(sorted((i, j)))
                reciprocal_edges.add(edge)

    for i, j in reciprocal_edges:
        if not _same_size_band(candidates[i], candidates[j]):
            continue
        if min(candidates[i].line_count, candidates[j].line_count) <= 3 and max(candidates[i].line_count, candidates[j].line_count) >= 6:
            continue
        uf.union(i, j)

    buckets: dict[int, list[Snippet]] = defaultdict(list)
    for idx, snippet in enumerate(candidates):
        buckets[uf.find(idx)].append(snippet)

    groups = []
    for group in buckets.values():
        if len(group) < 2:
            continue
        groups.append(sorted(group, key=lambda s: (s.path, s.start_line, s.end_line)))

    groups.sort(key=lambda g: (-len(g), g[0].path, g[0].start_line))
    return groups


def choose_canonical(group: list[Snippet]) -> Snippet:
    return max(group, key=lambda s: (len(s.source), -s.start_line))


def build_plan(repo: Path, min_lines: int = 3, similarity_threshold: float = 0.90) -> dict:
    snippets, parse_issues = extract_snippets(repo, min_lines=min_lines)
    exact = exact_duplicate_groups(snippets)
    near = near_duplicate_groups(snippets, similarity_threshold=similarity_threshold)

    clusters = []
    cluster_id = 1
    for kind, groups in (("exact", exact), ("near", near)):
        for group in groups:
            canonical = choose_canonical(group)
            clusters.append(
                {
                    "cluster_id": f"cluster-{cluster_id:03d}",
                    "kind": kind,
                    "canonical": asdict(canonical),
                    "members": [asdict(s) for s in group],
                    "recommended_action": "extract_shared_helper_or_replace_calls",
                }
            )
            cluster_id += 1

    report_lines = [
        "# Duplicate code report",
        "",
        f"Scanned `{repo}`",
        "",
        f"- Functions analyzed: {len(snippets)}",
        f"- Exact duplicate clusters: {len(exact)}",
        f"- Near duplicate clusters: {len(near)}",
        f"- Files with parse fallback: {len(parse_issues)}",
        "",
    ]

    if parse_issues:
        report_lines.extend(["## Parse fallbacks", ""])
        for issue in parse_issues:
            report_lines.append(
                f"- `{issue['path']}` fallback snippets={issue['fallback_snippets']} error=`{issue['error']}`"
            )
        report_lines.append("")

    for cluster in clusters:
        report_lines.append(f"## {cluster['cluster_id']} ({cluster['kind']})")
        report_lines.append(f"Canonical: `{cluster['canonical']['path']}:{cluster['canonical']['start_line']}`")
        for member in cluster["members"]:
            report_lines.append(
                f"- `{member['path']}:{member['start_line']}-{member['end_line']}` `{member['qualname']}` mode=`{member['extraction_mode']}`"
            )
        report_lines.append("")

    return {
        "repo": str(repo),
        "settings": {
            "min_lines": min_lines,
            "similarity_threshold": similarity_threshold,
        },
        "summary": {
            "functions_analyzed": len(snippets),
            "exact_clusters": len(exact),
            "near_clusters": len(near),
            "parse_fallback_files": len(parse_issues),
        },
        "parse_issues": parse_issues,
        "clusters": clusters,
        "report_markdown": "\n".join(report_lines),
    }
