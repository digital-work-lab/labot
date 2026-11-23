"""Initialize confidential local editorial case workspaces."""
from __future__ import annotations

import os
import re
import shutil
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Europe/Berlin"
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
SAFE_SUBMISSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


@dataclass(frozen=True)
class TaskConfig:
    submission_id: str
    case_path: Path
    due: datetime
    reminder_days: int = 7
    timezone_name: str = DEFAULT_TIMEZONE
    now: datetime | None = None


def validate_name(value: str, label: str) -> str:
    """Validate one path component supplied by a user."""
    value = value.strip()
    if not SAFE_NAME.fullmatch(value) or value in {".", ".."}:
        raise ValueError(f"Invalid {label}: use letters, numbers, underscores, or hyphens.")
    return value


def validate_submission_id(value: str) -> str:
    """Validate a submission identifier used as part of a case directory name."""
    value = value.strip()
    if not SAFE_SUBMISSION_ID.fullmatch(value):
        raise ValueError(
            "Invalid submission ID: use letters, numbers, underscores, hyphens, or periods."
        )
    return value


def editorial_root(value: str | None = None) -> Path:
    """Resolve and validate EDITORIAL_DIR."""
    configured = value if value is not None else os.environ.get("EDITORIAL_DIR")
    if not configured:
        raise ValueError("EDITORIAL_DIR is not set. Set it to your local editorial workspace.")
    root = Path(configured).expanduser()
    if root.exists() and not root.is_dir():
        raise ValueError(f"EDITORIAL_DIR is not a directory: {root}")
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ValueError(f"EDITORIAL_DIR cannot be created or accessed: {root}: {exc}") from exc
    if not os.access(root, os.W_OK | os.X_OK):
        raise ValueError(f"EDITORIAL_DIR is not writable: {root}")
    return root.resolve()


def list_roles(root: Path) -> list[str]:
    return sorted(p.name for p in root.iterdir() if p.is_dir())


def parse_deadline(value: str, timezone_name: str = DEFAULT_TIMEZONE) -> datetime:
    """Parse date or local date-time, defaulting date-only values to 09:00."""
    zone = ZoneInfo(timezone_name)
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip()):
            local = datetime.combine(date.fromisoformat(value.strip()), time(9, 0))
            return _localize(local, zone)
        parsed = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValueError("Deadline must be YYYY-MM-DD or YYYY-MM-DD HH:MM.") from exc
    if parsed.tzinfo is not None:
        return parsed.astimezone(zone)
    return _localize(parsed, zone)


def _localize(value: datetime, zone: ZoneInfo) -> datetime:
    localized = value.replace(tzinfo=zone)
    if localized.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) != value:
        raise ValueError(f"Deadline time does not exist in {zone.key} because of a daylight-saving transition.")
    return localized


def _escape_ical(value: str) -> str:
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n").replace("\r", "")


def _fold_ical_line(line: str) -> str:
    """Fold UTF-8 lines at 75 octets, including the continuation space."""
    result: list[str] = []
    current = ""
    size = 0
    limit = 75
    for char in line:
        encoded_size = len(char.encode("utf-8"))
        if size + encoded_size > limit:
            result.append(current)
            current = " "
            size = 1
            limit = 75
        current += char
        size += encoded_size
    result.append(current)
    return "\r\n".join(result)


def _vtimezone(timezone_name: str) -> list[str]:
    if timezone_name != DEFAULT_TIMEZONE:
        raise ValueError("Only Europe/Berlin is currently supported for generated reminders.")
    # EU daylight-saving transitions: last Sunday in March and October.
    return [
        "BEGIN:VTIMEZONE", "TZID:Europe/Berlin", "X-LIC-LOCATION:Europe/Berlin",
        "BEGIN:DAYLIGHT", "TZOFFSETFROM:+0100", "TZOFFSETTO:+0200",
        "TZNAME:CEST", "DTSTART:19700329T020000", "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU", "END:DAYLIGHT",
        "BEGIN:STANDARD", "TZOFFSETFROM:+0200", "TZOFFSETTO:+0100",
        "TZNAME:CET", "DTSTART:19701025T030000", "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU", "END:STANDARD",
        "END:VTIMEZONE",
    ]


def build_vtodo_ics(
    config: TaskConfig,
    *,
    summary: str | None = None,
    description: str | None = None,
    alarm_description: str | None = None,
) -> str:
    """Build a standalone, RFC 5545 VTODO with an alarm relative to DUE."""
    zone = ZoneInfo(config.timezone_name)
    due = config.due.astimezone(zone) if config.due.tzinfo else config.due.replace(tzinfo=zone)
    if config.reminder_days < 0:
        raise ValueError("Reminder days must be zero or greater.")
    stamp = config.now or datetime.now(timezone.utc)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    stamp = stamp.astimezone(timezone.utc)
    summary = summary or f"Editorial decision due: {config.submission_id}"
    description = description or (
        f"Editorial deadline for {config.submission_id}. Local case: {config.case_path.resolve()}"
    )
    alarm_description = alarm_description or f"Editorial deadline: {config.submission_id}"
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//LaBot//Editorial Task//EN", "CALSCALE:GREGORIAN",
        *_vtimezone(config.timezone_name), "BEGIN:VTODO", f"UID:{uuid.uuid4()}@labot",
        f"DTSTAMP:{stamp.strftime('%Y%m%dT%H%M%SZ')}", f"DUE;TZID={config.timezone_name}:{due.strftime('%Y%m%dT%H%M%S')}",
        f"SUMMARY:{_escape_ical(summary)}",
        f"DESCRIPTION:{_escape_ical(description)}", "STATUS:NEEDS-ACTION", "PRIORITY:5", "BEGIN:VALARM",
        f"TRIGGER;RELATED=END:-P{config.reminder_days}D", "ACTION:DISPLAY",
        f"DESCRIPTION:{_escape_ical(alarm_description)}", "END:VALARM",
        "END:VTODO", "END:VCALENDAR",
    ]
    return "\r\n".join(_fold_ical_line(line) for line in lines) + "\r\n"


def _readme(role: str, submission_id: str, round_name: str | None, deadline: datetime | None) -> str:
    lines = ["# Editorial case", "", f"- **Editorial role:** {role}", f"- **Submission ID:** {submission_id}",
             f"- **Review round:** {round_name or 'Initial submission'}", f"- **Created:** {date.today().isoformat()}"]
    if deadline:
        lines.append(f"- **Deadline:** {deadline.strftime('%Y-%m-%d %H:%M %Z')}")
    lines += ["- **Status:** Open", "- **Decision/outcome:**", "- **Notes:**", ""]
    return "\n".join(lines)


def create_case(
    root: Path, role: str, submission_id: str, round_name: str | None = None,
    manuscript: Path | None = None, reviews_dir: Path | None = None,
    deadline: datetime | None = None, reminder_days: int = 7,
    now: datetime | None = None,
) -> tuple[Path, list[Path]]:
    """Create a case and its local files without overwriting existing data."""
    role = validate_name(role, "editorial role")
    submission_id = validate_submission_id(submission_id)
    if round_name:
        round_name = validate_name(round_name, "review round")
    role_path = root / role
    if not role_path.is_dir():
        raise ValueError(f"Editorial role directory does not exist: {role_path}")
    case_path = role_path / (submission_id + (f".{round_name}" if round_name else ""))
    if case_path.exists():
        raise FileExistsError(f"Editorial case already exists: {case_path}")
    if manuscript is not None and (not manuscript.is_file() or manuscript.suffix.lower() != ".pdf"):
        raise ValueError(f"Manuscript must be an existing PDF file: {manuscript}")
    if reviews_dir is not None and not reviews_dir.is_dir():
        raise ValueError(f"Reviewer files directory does not exist: {reviews_dir}")
    if reminder_days < 0:
        raise ValueError("Reminder days must be zero or greater.")
    case_path.mkdir()
    generated: list[Path] = []
    try:
        readme = case_path / "README.md"
        readme.write_text(_readme(role, submission_id, round_name, deadline), encoding="utf-8", newline="\n")
        generated.append(readme)
        report = case_path / "report.qmd"
        report.write_text("""---\ntitle: Editorial assessment\nformat: html\n---\n\n## Manuscript summary\n\n## Reviewer assessments\n\n## Editorial evaluation\n\n## Decision recommendation\n\n""", encoding="utf-8", newline="\n")
        generated.append(report)
        reviews = case_path / "reviews"
        reviews.mkdir()
        generated.append(reviews)
        if manuscript:
            destination = case_path / manuscript.name
            if destination.exists():
                raise FileExistsError(f"File already exists: {destination}")
            shutil.copy2(manuscript, destination)
            generated.append(destination)
        if reviews_dir:
            for source in reviews_dir.iterdir():
                destination = reviews / source.name
                if destination.exists():
                    raise FileExistsError(f"File already exists: {destination}")
                if source.is_dir():
                    shutil.copytree(source, destination)
                else:
                    shutil.copy2(source, destination)
                generated.append(destination)
        if deadline:
            task = case_path / "task.ics"
            task.write_text(build_vtodo_ics(TaskConfig(submission_id, case_path, deadline, reminder_days, now=now)), encoding="utf-8", newline="")
            generated.append(task)
    except Exception:
        shutil.rmtree(case_path)
        raise
    return case_path.resolve(), [path.resolve() for path in generated]


def prompt_role(root: Path) -> str:
    """Choose an existing role or create a new role interactively."""
    from InquirerPy import inquirer

    roles = list_roles(root)
    choice = inquirer.select(message="Editorial role:", choices=roles + ["Create new editorial role"]).execute()
    if choice == "Create new editorial role":
        name = validate_name(inquirer.text(message="New editorial role name:").execute(), "editorial role")
        (root / name).mkdir()
        return name
    return choice


def prompt_optional_path(message: str) -> Path | None:
    from InquirerPy import inquirer

    value = inquirer.text(message=f"{message} (leave blank to skip):").execute().strip()
    return Path(value).expanduser() if value else None


def prompt_editorial_values(root: Path, role: str | None, submission_id: str | None, round_name: str | None,
                            manuscript: Path | None, reviews_dir: Path | None, deadline: str | None,
                            reminder_days: int | None) -> tuple[str, str, str | None, Path | None, Path | None, datetime | None, int]:
    from InquirerPy import inquirer

    if role is None:
        role = prompt_role(root)
    else:
        role = validate_name(role, "editorial role")
        if not (root / role).is_dir():
            raise ValueError(f"Editorial role directory does not exist: {root / role}")
    if submission_id is None:
        submission_id = inquirer.text(message="Submission ID:").execute().strip()
    submission_id = validate_submission_id(submission_id)
    if round_name is None and not click_noninteractive():
        round_name = inquirer.text(message="Review round (optional, e.g. R1):").execute().strip() or None
    if manuscript is None and not click_noninteractive():
        manuscript = prompt_optional_path("Manuscript PDF")
    if reviews_dir is None and not click_noninteractive():
        reviews_dir = prompt_optional_path("Reviewer files directory")
    if deadline is None and not click_noninteractive():
        deadline = inquirer.text(message="Deadline YYYY-MM-DD[ HH:MM] (optional):").execute().strip() or None
    due = parse_deadline(deadline) if deadline else None
    if due and reminder_days is None and not click_noninteractive():
        reminder_days = inquirer.number(message="Reminder days before deadline:", default=7, min_allowed=0).execute()
    return role, submission_id, round_name, manuscript, reviews_dir, due, reminder_days if reminder_days is not None else 7


def click_noninteractive() -> bool:
    """Return whether Click is executing without an interactive terminal."""
    import sys
    return not sys.stdin.isatty()
