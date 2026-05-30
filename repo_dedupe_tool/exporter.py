from __future__ import annotations

import shutil
from pathlib import Path


def export_zip(project_dir: Path, zip_path: Path | None = None) -> Path:
    zip_path = zip_path or project_dir.with_suffix('.zip')
    root = project_dir.parent
    archive_base = zip_path.with_suffix('')
    shutil.make_archive(str(archive_base), 'zip', root_dir=root, base_dir=project_dir.name)
    return zip_path
