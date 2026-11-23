from pathlib import Path

import pytest

from labot.case_links import (
    action_link_path,
    create_action_link,
    editorial_action_name,
    peer_review_action_name,
)


def test_action_link_names_match_existing_conventions():
    assert editorial_action_name("CAIS_AE", "RA-26-054.R2.R2") == "CAIS RA-26-054.R2.R2"
    assert editorial_action_name("AE_EICS2026", "1752") == "EICS2026 1752"
    assert peer_review_action_name("2026-11-01-TSRM-2026-0112.R1") == "TSRM-2026-0112.R1"


def test_create_action_link_is_absolute_and_idempotent(tmp_path: Path):
    action_dir = tmp_path / "action"
    action_dir.mkdir()
    case = tmp_path / "case"
    case.mkdir()

    first = create_action_link(case, "case-link", action_dir)
    second = create_action_link(case, "case-link", action_dir)

    assert first == second
    assert first.is_symlink()
    assert Path(first.readlink()).is_absolute()
    assert first.resolve() == case.resolve()


def test_action_link_refuses_to_replace_an_existing_path(tmp_path: Path):
    action_dir = tmp_path / "action"
    action_dir.mkdir()
    case = tmp_path / "case"
    case.mkdir()
    occupied = action_dir / "case-link"
    occupied.write_text("keep", encoding="utf-8")

    with pytest.raises(FileExistsError):
        action_link_path(case, "case-link", action_dir)

    assert occupied.read_text(encoding="utf-8") == "keep"


def test_action_link_reuses_an_existing_alias_to_the_same_case(tmp_path: Path):
    action_dir = tmp_path / "action"
    action_dir.mkdir()
    case = tmp_path / "case"
    case.mkdir()
    existing = action_dir / "existing-name"
    existing.symlink_to(case, target_is_directory=True)

    assert action_link_path(case, "preferred-name", action_dir) == existing


def test_action_directory_must_already_exist(tmp_path: Path):
    with pytest.raises(ValueError, match="does not exist"):
        action_link_path(tmp_path / "case", "case-link", tmp_path / "missing")
