"""Create ACTION shortcuts for local editorial and peer-review cases."""
from __future__ import annotations

import os
import re
from pathlib import Path


def action_root(value: str | Path | None = None) -> Path:
    """Resolve ACTION_DIR, defaulting to ~/workspace/action-office."""
    configured = value if value is not None else os.environ.get("ACTION_DIR")
    root = Path(configured).expanduser() if configured else Path.home() / "workspace" / "action-office"
    if not root.is_dir():
        raise ValueError(f"ACTION directory does not exist or is not a directory: {root}")
    if not os.access(root, os.W_OK | os.X_OK):
        raise ValueError(f"ACTION directory is not writable: {root}")
    return root.resolve()


def editorial_action_name(role: str, case_name: str) -> str:
    """Build a readable ACTION link name from an editorial role and case name."""
    role_label = role.removeprefix("AE_").removesuffix("_AE")
    role_label = re.sub(r"[_\s]+", " ", role_label).strip()
    return f"{role_label} {case_name}" if role_label else case_name


def peer_review_action_name(case_name: str) -> str:
    """Drop the generated date prefix, matching existing ACTION review links."""
    return re.sub(r"^\d{4}-\d{2}-\d{2}-", "", case_name)


def action_link_path(
    case_path: str | Path,
    link_name: str,
    action_dir: str | Path | None = None,
) -> Path:
    """Validate and return the intended ACTION link path without creating it."""
    if not link_name or link_name in {".", ".."} or Path(link_name).name != link_name:
        raise ValueError("ACTION link name must be a single, non-empty path component.")

    source = Path(case_path).expanduser().resolve(strict=False)
    if source.exists() and not source.is_dir():
        raise ValueError(f"Case link target is not a directory: {source}")

    root = action_root(action_dir)
    candidate = root / link_name
    if candidate.is_symlink():
        if candidate.resolve(strict=False) == source:
            return candidate
        raise FileExistsError(f"ACTION link already points elsewhere: {candidate}")
    if candidate.exists():
        raise FileExistsError(f"ACTION destination already exists: {candidate}")

    # Avoid adding a second shortcut if the same case is already linked under
    # another name.
    for existing in root.iterdir():
        if existing.is_symlink() and existing.resolve(strict=False) == source:
            return existing
    return candidate


def create_action_link(
    case_path: str | Path,
    link_name: str,
    action_dir: str | Path | None = None,
) -> Path:
    """Create an absolute directory symlink in ACTION, idempotently."""
    source = Path(case_path).expanduser().resolve(strict=True)
    if not source.is_dir():
        raise ValueError(f"Case link target is not a directory: {source}")
    link = action_link_path(source, link_name, action_dir)
    if link.is_symlink() and link.resolve(strict=False) == source:
        return link
    link.symlink_to(source, target_is_directory=True)
    return link
