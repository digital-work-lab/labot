from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from labot.editorial import (
    TaskConfig,
    build_vtodo_ics,
    create_case,
    editorial_root,
    list_roles,
    parse_deadline,
    validate_name,
    validate_submission_id,
)


def _unfold(text: str) -> list[str]:
    lines = text.split("\r\n")
    unfolded: list[str] = []
    for line in lines:
        if line.startswith((" ", "\t")) and unfolded:
            unfolded[-1] += line[1:]
        elif line:
            unfolded.append(line)
    return unfolded


def _components(lines: list[str]) -> dict[str, list[dict[str, list[str]]]]:
    """Parse the component/property structure needed for these ICS assertions."""
    result: dict[str, list[dict[str, list[str]]]] = {}
    stack: list[tuple[str, dict[str, list[str]]]] = []
    for line in lines:
        if line.startswith("BEGIN:"):
            name = line.split(":", 1)[1]
            component: dict[str, list[str]] = {}
            if stack:
                stack[-1][1].setdefault("components", []).append(component)  # type: ignore[arg-type]
            result.setdefault(name, []).append(component)
            stack.append((name, component))
        elif line.startswith("END:"):
            assert stack.pop()[0] == line.split(":", 1)[1]
        elif stack:
            key, value = line.split(":", 1)
            stack[-1][1].setdefault(key, []).append(value)
    assert not stack
    return result


def test_role_listing_and_case_names(tmp_path: Path):
    root = tmp_path / "editorial"
    (root / "AE_one").mkdir(parents=True)
    (root / "AE_two").mkdir()
    assert list_roles(root) == ["AE_one", "AE_two"]
    case, files = create_case(root, "AE_one", "JIN-26-0798", "R1")
    assert case == (root / "AE_one" / "JIN-26-0798.R1").resolve()
    assert {p.name for p in files} == {"README.md", "report.qmd", "reviews"}
    assert (case / "reviews").is_dir()
    assert not (case / "task.ics").exists()


def test_prompt_role_selects_existing_or_creates_new(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import sys
    import types

    from labot.editorial import prompt_role

    root = tmp_path / "editorial"
    root.mkdir()
    (root / "AE_existing").mkdir()
    answers = iter(["AE_existing", "Create new editorial role", "AE_new"])

    class Prompt:
        def __init__(self, **kwargs):
            pass

        def execute(self):
            return next(answers)

    fake_inquirer = types.SimpleNamespace(select=lambda **kwargs: Prompt(**kwargs), text=lambda **kwargs: Prompt(**kwargs))
    monkeypatch.setitem(sys.modules, "InquirerPy", types.SimpleNamespace(inquirer=fake_inquirer))
    assert prompt_role(root) == "AE_existing"
    assert prompt_role(root) == "AE_new"
    assert (root / "AE_new").is_dir()


def test_initial_case_omits_round_suffix(tmp_path: Path):
    root = tmp_path / "editorial"
    (root / "AE").mkdir(parents=True)
    case, _ = create_case(root, "AE", "JIN-26-0798")
    assert case.name == "JIN-26-0798"


def test_case_preserves_period_in_submission_id(tmp_path: Path):
    root = tmp_path / "editorial"
    (root / "AE").mkdir(parents=True)
    case, _ = create_case(root, "AE", "RA-26-054.R2")
    assert case.name == "RA-26-054.R2"


def test_environment_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("EDITORIAL_DIR", raising=False)
    with pytest.raises(ValueError, match="EDITORIAL_DIR is not set"):
        editorial_root()
    file = tmp_path / "not-a-dir"
    file.write_text("x")
    with pytest.raises(ValueError, match="not a directory"):
        editorial_root(str(file))


@pytest.mark.parametrize("name", ["../escape", "a/b", "..", "has spaces", "a\\b", "A.B"])
def test_invalid_names(name: str):
    with pytest.raises(ValueError):
        validate_name(name, "role")


@pytest.mark.parametrize("submission_id", ["RA-26-054.R2", "A.B", "S-1"])
def test_submission_ids_allow_periods(submission_id: str):
    assert validate_submission_id(submission_id) == submission_id


@pytest.mark.parametrize("submission_id", ["../escape", "a/b", "has spaces", ".hidden", ""])
def test_invalid_submission_ids(submission_id: str):
    with pytest.raises(ValueError, match="Invalid submission ID"):
        validate_submission_id(submission_id)


def test_review_round_still_rejects_periods(tmp_path: Path):
    root = tmp_path / "editorial"
    (root / "AE").mkdir(parents=True)
    with pytest.raises(ValueError, match="Invalid review round"):
        create_case(root, "AE", "RA-26-054", "R.2")


def test_duplicate_case_is_refused(tmp_path: Path):
    root = tmp_path / "editorial"
    (root / "AE").mkdir(parents=True)
    create_case(root, "AE", "S-1")
    with pytest.raises(FileExistsError):
        create_case(root, "AE", "S-1")


def test_deadline_date_only_and_custom_time_dst():
    date_only = parse_deadline("2026-12-15")
    assert date_only.hour == 9 and date_only.minute == 0
    assert date_only.tzinfo == ZoneInfo("Europe/Berlin")
    custom = parse_deadline("2026-07-15 16:45")
    assert custom.hour == 16 and custom.utcoffset().total_seconds() == 7200
    with pytest.raises(ValueError, match="does not exist"):
        parse_deadline("2026-03-29 02:30")


def test_vtodo_alarm_and_escape_and_rfc_lines(tmp_path: Path):
    due = parse_deadline("2026-12-15 09:00")
    config = TaskConfig(
        "JIN,26;\\0798", tmp_path / "case,one", due, 5,
        now=datetime(2026, 1, 2, 3, 4, 5, tzinfo=ZoneInfo("UTC")),
    )
    content = build_vtodo_ics(config)
    assert "\n" not in content.replace("\r\n", "")
    assert all(len(line.encode("utf-8")) <= 75 for line in content.split("\r\n") if line)
    lines = _unfold(content)
    parsed = _components(lines)
    todo = parsed["VTODO"][0]
    assert todo["STATUS"] == ["NEEDS-ACTION"] and todo["PRIORITY"] == ["5"]
    assert todo["DUE;TZID=Europe/Berlin"] == ["20261215T090000"]
    assert todo["DTSTAMP"] == ["20260102T030405Z"]
    assert todo["SUMMARY"] == ["Editorial decision due: JIN\\,26\\;\\\\0798"]
    assert "Local case: " in todo["DESCRIPTION"][0]
    alarm = parsed["VALARM"][0]
    assert alarm["TRIGGER;RELATED=END"] == ["-P5D"]
    assert alarm["ACTION"] == ["DISPLAY"]


def test_case_with_deadline_creates_task_and_copies_locally(tmp_path: Path):
    root = tmp_path / "editorial"
    (root / "AE").mkdir(parents=True)
    manuscript = tmp_path / "manuscript.pdf"
    manuscript.write_bytes(b"pdf")
    reviewer_files = tmp_path / "reviewer-files"
    reviewer_files.mkdir()
    (reviewer_files / "review.txt").write_text("private")
    case, generated = create_case(
        root, "AE", "S-1", manuscript=manuscript, reviews_dir=reviewer_files,
        deadline=parse_deadline("2026-03-29 09:00"), now=datetime(2026, 1, 1, tzinfo=ZoneInfo("UTC")),
    )
    assert (case / "manuscript.pdf").read_bytes() == b"pdf"
    assert (case / "reviews" / "review.txt").read_text() == "private"
    assert (case / "task.ics").is_file()
    assert any(path.name == "task.ics" for path in generated)
    content = (case / "task.ics").read_bytes().decode("utf-8")
    parsed = _components(_unfold(content))
    due = datetime.strptime(parsed["VTODO"][0]["DUE;TZID=Europe/Berlin"][0], "%Y%m%dT%H%M%S")
    assert due.replace(tzinfo=ZoneInfo("Europe/Berlin")).utcoffset().total_seconds() == 7200


def test_editorial_cli_links_case_into_action(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import sys
    import types

    from click.testing import CliRunner

    from labot.cli import main

    editorial_dir = tmp_path / "editorial"
    (editorial_dir / "CAIS_AE").mkdir(parents=True)
    action_dir = tmp_path / "action-office"
    action_dir.mkdir()
    monkeypatch.setenv("EDITORIAL_DIR", str(editorial_dir))
    monkeypatch.setenv("ACTION_DIR", str(action_dir))
    monkeypatch.setitem(sys.modules, "InquirerPy", types.SimpleNamespace(inquirer=object()))

    result = CliRunner().invoke(
        main,
        ["editorial", "create", "--role", "CAIS_AE", "--submission-id", "S-CLI", "--round", "R1"],
    )

    assert result.exit_code == 0, result.output
    case = editorial_dir / "CAIS_AE" / "S-CLI.R1"
    link = action_dir / "CAIS S-CLI.R1"
    assert case.is_dir()
    assert link.is_symlink() and link.resolve() == case.resolve()
