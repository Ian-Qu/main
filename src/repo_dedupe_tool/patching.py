from __future__ import annotations

import difflib
import json
from pathlib import Path

import click
import patch_ng


def _member_key(member: dict) -> str:
    return f"{member['path']}:{member['start_line']}-{member['end_line']}:{member['qualname']}"


def _replace_function_block(file_text: str, start_line: int, end_line: int, replacement: str) -> str:
    lines = file_text.splitlines(keepends=True)
    new_block = replacement.splitlines(keepends=True)
    if replacement and not replacement.endswith("\n"):
        new_block.append("\n")
    updated = lines[: start_line - 1] + new_block + lines[end_line:]
    return "".join(updated)


def generate_patch_from_edit(plan_path: Path, repo: Path, cluster_id: str, member_key: str, replacement_file: Path, out_dir: Path) -> Path:
    data = json.loads(plan_path.read_text(encoding="utf-8"))
    cluster = next((c for c in data.get("clusters", []) if c["cluster_id"] == cluster_id), None)
    if not cluster:
        raise click.ClickException(f"Unknown cluster_id: {cluster_id}")

    member = next((m for m in cluster["members"] if _member_key(m) == member_key), None)
    if not member:
        available = "\n".join(_member_key(m) for m in cluster["members"])
        raise click.ClickException(f"Unknown member key: {member_key}\nAvailable:\n{available}")

    target = repo / member["path"]
    original = target.read_text(encoding="utf-8")
    replacement = replacement_file.read_text(encoding="utf-8")
    updated = _replace_function_block(original, member["start_line"], member["end_line"], replacement)

    out_dir.mkdir(parents=True, exist_ok=True)
    patch_path = out_dir / f"{cluster_id}_{member['qualname']}.patch"
    diff = difflib.unified_diff(
        original.splitlines(keepends=True),
        updated.splitlines(keepends=True),
        fromfile=f"a/{member['path']}",
        tofile=f"b/{member['path']}",
        lineterm="",
    )
    patch_text = "".join(diff)
    patch_path.write_text(patch_text, encoding="utf-8")
    return patch_path


def apply_patch_file(patch_file: Path, repo: Path) -> None:
    patchset = patch_ng.fromfile(str(patch_file))
    if patchset is False:
        raise click.ClickException(f"Failed to parse patch: {patch_file}")
    ok = patchset.apply(root=str(repo))
    if not ok:
        raise click.ClickException(f"Failed to apply patch: {patch_file}")