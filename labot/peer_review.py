"""Create local peer-review workspaces and deadline tasks."""
from __future__ import annotations

import json
import os
import re
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

from labot.editorial import (
    DEFAULT_TIMEZONE,
    TaskConfig,
    build_vtodo_ics,
    parse_deadline,
)

HANDBOOK_URL = "https://fs-ise.github.io/handbook/research/peer_review.html"
DEFAULT_REMINDER_DAYS = 7
SAFE_ID_CHARS = re.compile(r"[^A-Za-z0-9._-]+")


def reviews_root(value: str | None = None) -> Path:
    """Resolve and validate the local REVIEWS_DIR workspace."""
    configured = value if value is not None else os.environ.get("REVIEWS_DIR")
    if not configured:
        raise ValueError("REVIEWS_DIR is not set. Set it to your local peer-review workspace.")
    root = Path(configured).expanduser()
    if root.exists() and not root.is_dir():
        raise ValueError(f"REVIEWS_DIR is not a directory: {root}")
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ValueError(f"REVIEWS_DIR cannot be created or accessed: {root}: {exc}") from exc
    if not os.access(root, os.W_OK | os.X_OK):
        raise ValueError(f"REVIEWS_DIR is not writable: {root}")
    return root.resolve()


def sanitize_manuscript_id(manuscript_id: str) -> str:
    """Convert an identifier into one safe directory-name component."""
    safe = SAFE_ID_CHARS.sub("-", manuscript_id.strip())
    safe = re.sub(r"-+", "-", safe).strip("-._")
    if not safe:
        raise ValueError("Manuscript ID must contain at least one letter or number.")
    return safe


def case_path(root: Path, manuscript_id: str, now: datetime | None = None) -> Path:
    zone = ZoneInfo(DEFAULT_TIMEZONE)
    created = now or datetime.now(zone)
    if created.tzinfo is None:
        created = created.replace(tzinfo=zone)
    today = created.astimezone(zone).strftime("%Y-%m-%d")
    return root / f"{today}-{sanitize_manuscript_id(manuscript_id)}"


def fetch_template_html(url: str = HANDBOOK_URL) -> str:
    """Fetch the public review template; no review or manuscript data is sent."""
    request = urllib.request.Request(url, headers={"User-Agent": "LaBot/peer-review"})
    with urllib.request.urlopen(request, timeout=30) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def extract_review_structure_markdown(html: str) -> str:
    """Extract the first code block following the review-structure anchor."""
    anchor = re.search(r'id=["\']review-structure["\']', html, flags=re.IGNORECASE)
    if not anchor:
        raise ValueError('Could not find section id="review-structure" on the handbook page.')
    tail = html[anchor.start():]
    code = re.search(
        r"<pre\b[^>]*>\s*<code\b[^>]*>(.*?)</code>\s*</pre>",
        tail,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not code:
        raise ValueError("Could not find a <pre><code> template after #review-structure.")
    extractor = _TextExtractor()
    extractor.feed(code.group(1))
    markdown = "".join(extractor.parts).replace("\r\n", "\n").replace("\r", "\n")
    return markdown.strip("\n") + "\n"


def build_review_markdown(manuscript_id: str, due: datetime, template: str) -> str:
    """Render YAML front matter and the handbook's review template."""
    metadata = (
        "---\n"
        f"id: {json.dumps(manuscript_id, ensure_ascii=False)}\n"
        f"date: {due.strftime('%Y-%m-%d')}\n"
        "status: invited\n"
        "tags: []\n"
        "---\n\n"
    )
    return metadata + template


def create_review(
    root: Path,
    manuscript_id: str,
    deadline: datetime,
    template: str,
    reminder_days: int = DEFAULT_REMINDER_DAYS,
    now: datetime | None = None,
) -> tuple[Path, list[Path]]:
    """Create review.md and task.ics without overwriting an existing case."""
    manuscript_id = manuscript_id.strip()
    if not manuscript_id:
        raise ValueError("Manuscript ID must not be empty.")
    if reminder_days < 0:
        raise ValueError("Reminder days must be zero or greater.")
    if not template.strip():
        raise ValueError("Review template is empty.")
    folder = case_path(root, manuscript_id, now)
    folder.mkdir()  # atomic refusal if the generated case already exists
    review_file = folder / "review.md"
    task_file = folder / "task.ics"
    try:
        review_file.write_text(build_review_markdown(manuscript_id, deadline, template), encoding="utf-8", newline="\n")
        task_config = TaskConfig(
            submission_id=manuscript_id,
            case_path=folder,
            due=deadline,
            reminder_days=reminder_days,
            now=now,
        )
        task_file.write_text(
            build_vtodo_ics(
                task_config,
                summary=f"Peer review due: {manuscript_id}",
                description=f"Peer review task for manuscript {manuscript_id}. Local case: {folder.resolve()}",
                alarm_description=f"Reminder: peer review due for {manuscript_id}",
            ),
            encoding="utf-8",
            newline="",
        )
    except Exception:
        import shutil

        shutil.rmtree(folder)
        raise
    return folder.resolve(), [review_file.resolve(), task_file.resolve()]


def prompt_values(
    manuscript_id: str | None,
    deadline: str | None,
    reminder_days: int | None,
) -> tuple[str, datetime, int]:
    """Prompt for missing values in interactive sessions."""
    import sys

    interactive = sys.stdin.isatty()
    inquirer = None

    def prompt():
        nonlocal inquirer
        if inquirer is None:
            from InquirerPy import inquirer as loaded_inquirer

            inquirer = loaded_inquirer
        return inquirer

    if manuscript_id is None:
        if not interactive:
            raise ValueError("Provide --manuscript-id when running non-interactively.")
        manuscript_id = prompt().text(message="Manuscript ID:").execute().strip()
    manuscript_id = manuscript_id.strip()
    if not manuscript_id:
        raise ValueError("Manuscript ID must not be empty.")
    if deadline is None:
        if not interactive:
            raise ValueError("Provide --deadline when running non-interactively.")
        deadline = prompt().text(message="Deadline (YYYY-MM-DD or YYYY-MM-DD HH:MM):").execute().strip()
    due = parse_deadline(deadline)
    if reminder_days is None:
        if interactive:
            prompted_days = prompt().number(
                message="Reminder days before deadline:", default=DEFAULT_REMINDER_DAYS, min_allowed=0
            ).execute()
            reminder_days = int(prompted_days)
        else:
            reminder_days = DEFAULT_REMINDER_DAYS
    return manuscript_id, due, reminder_days
