from __future__ import annotations

import json
from pathlib import Path

import click
from rich.console import Console

from .scanner import build_plan
from .prompts import generate_prompt_files
from .exporter import export_zip
from .patching import generate_patch_from_edit, apply_patch_file

console = Console()

@click.group()
def cli() -> None:
    pass

@cli.command()
@click.argument("repo", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--out", "out_dir", type=click.Path(file_okay=False, path_type=Path), default=Path("findings"))
@click.option("--min-lines", default=6, show_default=True, type=int)
@click.option("--similarity", default=0.90, show_default=True, type=float)
def scan(repo: Path, out_dir: Path, min_lines: int, similarity: float) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    plan = build_plan(repo=repo, min_lines=min_lines, similarity_threshold=similarity)
    plan_path = out_dir / "plan.json"
    report_path = out_dir / "report.md"
    plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    report_path.write_text(plan["report_markdown"], encoding="utf-8")
    console.print(f"Wrote {plan_path} and {report_path}")

@cli.command()
@click.argument("plan", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--out", "out_dir", type=click.Path(file_okay=False, path_type=Path), default=Path("prompts"))
def prompts(plan: Path, out_dir: Path) -> None:
    data = json.loads(plan.read_text(encoding="utf-8"))
    generate_prompt_files(data, out_dir)
    console.print(f"Wrote prompts to {out_dir}")

@cli.command()
@click.argument("project_dir", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--zip-path", type=click.Path(dir_okay=False, path_type=Path), default=None)
def export(project_dir: Path, zip_path: Path | None) -> None:
    out = export_zip(project_dir, zip_path)
    console.print(f"Wrote {out}")

@cli.command()
@click.argument("plan", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.argument("repo", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--cluster-id", required=True)
@click.option("--member-key", required=True, help="path:start-end:qualname from plan.json")
@click.option("--replacement-file", required=True, type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--out", "out_dir", type=click.Path(file_okay=False, path_type=Path), default=Path("patches"))
def make_patch(plan: Path, repo: Path, cluster_id: str, member_key: str, replacement_file: Path, out_dir: Path) -> None:
    patch_path = generate_patch_from_edit(plan, repo, cluster_id, member_key, replacement_file, out_dir)
    console.print(f"Wrote {patch_path}")

@cli.command()
@click.argument("patch_file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.argument("repo", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--yes", is_flag=True, help="Apply without prompt")
def apply_patch(patch_file: Path, repo: Path, yes: bool) -> None:
    if not yes:
        confirm = click.confirm(f"Apply patch {patch_file} to {repo}?", default=False)
        if not confirm:
            raise click.ClickException("Patch application cancelled by user")
    apply_patch_file(patch_file, repo)
    console.print(f"Applied {patch_file} to {repo}")
