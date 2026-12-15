from pathlib import Path

MARKER = "tasker.toml"
FORMAT_VERSION = 2  # 2: plans in item folders (see tasker.core.plans_migration)


def marker_path(root: Path) -> Path:
    return root / MARKER


def projects_dir(root: Path) -> Path:
    return root / "projects"


def ideas_dir(root: Path) -> Path:
    return root / "ideas"


def backup_dir(root: Path) -> Path:
    return root / "backup"


def project_dir(root: Path, slug: str) -> Path:
    return projects_dir(root) / slug


def project_plans_dir(root: Path, slug: str) -> Path:
    return project_dir(root, slug) / "plans"


def context_path(root: Path, slug: str) -> Path:
    return project_dir(root, slug) / "context.md"


def idea_dir(root: Path, item_id: int) -> Path:
    return ideas_dir(root) / f"T-{item_id}"


def idea_plans_dir(root: Path, item_id: int) -> Path:
    return idea_dir(root, item_id) / "plans"


def executed_dir(plans_dir: Path) -> Path:
    return plans_dir / "executed"


def items_dir(root: Path) -> Path:
    return root / "items"


def item_dir(root: Path, item_id: int) -> Path:
    return items_dir(root) / f"T-{item_id}"
