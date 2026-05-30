from __future__ import annotations

from pathlib import Path

PROMPT_TEMPLATE = """# Refactor task: {cluster_id}

You are refactoring duplicate repository logic with minimal behavior change.

## Goal
Create one shared implementation and replace duplicate logic safely.

## Constraints
- Preserve public behavior.
- Keep function signatures stable unless a wrapper is added.
- Prefer extracting a helper into the nearest shared module.
- Return a unified diff only.
- Mention any risks briefly.

## Canonical snippet
Path: {canonical_path}

```python
{canonical_source}
```

## Duplicate members
{members}

## Response format
1. Short rationale.
2. Unified diff.
3. Risk notes.
"""


def generate_prompt_files(plan: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for cluster in plan.get("clusters", []):
        canonical = cluster["canonical"]
        members = []
        for item in cluster["members"]:
            members.append(f"- {item['path']}:{item['start_line']}-{item['end_line']} {item['qualname']}\\n```python\\n{item['source']}\\n```")
        text = PROMPT_TEMPLATE.format(
            cluster_id=cluster["cluster_id"],
            canonical_path=canonical["path"],
            canonical_source=canonical["source"],
            members="\n\n".join(members),
        )
        (out_dir / f"{cluster['cluster_id']}.md").write_text(text, encoding="utf-8")
