from pathlib import Path

import yaml

from labot.thesis import Thesis
from labot.thesis_repo import ThesisRepo


def test_prompt_registration_retries_invalid_values(monkeypatch):
    answers = iter(
        [
            "Ada Lovelace",
            "Lovelace, Ada",
            "",
            "000123",
            "2026-02-30",
            "2026-02-28",
            "doctoral",
            "MASTER",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))

    registration = ThesisRepo._prompt_registration()

    assert registration == {
        "student": "Lovelace, Ada",
        "student_id": "000123",
        "date_of_registration": "2026-02-28",
        "level": "master",
        "title": "TBD",
    }


def test_registrations_processes_interactive_details(monkeypatch):
    registration = {
        "student": "Lovelace, Ada",
        "student_id": "000123",
        "date_of_registration": "2026-02-28",
        "level": "master",
        "title": "TBD",
    }
    repo = ThesisRepo.__new__(ThesisRepo)
    processed = []
    monkeypatch.setattr(repo, "_prompt_registration", lambda: registration)
    monkeypatch.setattr(repo, "process_registrations", processed.append)

    repo.registrations()

    assert processed == [[registration]]


def test_create_thesis_file_writes_compatible_metadata(tmp_path: Path):
    registration = {
        "student": 'O\'Neil, Ada',
        "student_id": "000123",
        "date_of_registration": "2026-02-28",
        "level": "master",
        "title": "TBD",
    }

    file_path = ThesisRepo.__new__(ThesisRepo).create_thesis_file(
        registration, tmp_path
    )
    contents = file_path.read_text(encoding="utf-8")
    metadata = yaml.safe_load(contents.split("---", 2)[1])

    assert file_path.name == "notes.md"
    assert metadata["student"] == "O'Neil, Ada"
    assert metadata["student_id"] == "000123"
    assert metadata["date_of_registration"] == "2026-02-28"
    assert metadata["level"] == "master"
    assert metadata["title"] == "TBD"
    assert metadata["work_time_months"] == ""
    assert metadata["deadline_submission"] == ""
    assert not list(tmp_path.glob("*.docx"))


def test_thesis_gantt_handles_pending_submission_deadline(tmp_path: Path):
    registration = {
        "student": "Lovelace, Ada",
        "student_id": "000123",
        "date_of_registration": "2026-02-28",
        "level": "master",
    }
    note_path = ThesisRepo.__new__(ThesisRepo).create_thesis_file(
        registration, tmp_path
    )
    metadata = yaml.safe_load(
        note_path.read_text(encoding="utf-8").split("---", 2)[1]
    )
    thesis = Thesis(id="001", filename=note_path, **metadata)

    thesis.generate_gantt_chart_for_student()

    contents = note_path.read_text(encoding="utf-8")
    assert "Work duration and submission deadline are pending" in contents
    assert "Expected Submission" not in contents
