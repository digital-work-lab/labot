from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from labot.cli import main
from labot.peer_review import (
    HANDBOOK_URL,
    build_review_markdown,
    case_path,
    create_review,
    extract_review_structure_markdown,
    fetch_template_html,
    reviews_root,
    sanitize_manuscript_id,
)


def test_reviews_root_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("REVIEWS_DIR", raising=False)
    with pytest.raises(ValueError, match="REVIEWS_DIR is not set"):
        reviews_root()
    root = tmp_path / "reviews"
    assert reviews_root(str(root)) == root.resolve()
    not_a_dir = tmp_path / "file"
    not_a_dir.write_text("x")
    with pytest.raises(ValueError, match="not a directory"):
        reviews_root(str(not_a_dir))


@pytest.mark.parametrize(
    ("manuscript_id", "expected"),
    [("ISFI-D-25-01014_R1", "ISFI-D-25-01014_R1"), ("../some id", "some-id"), ("***", None)],
)
def test_manuscript_id_path_component(manuscript_id: str, expected: str | None):
    if expected is None:
        with pytest.raises(ValueError):
            sanitize_manuscript_id(manuscript_id)
    else:
        sanitized = sanitize_manuscript_id(manuscript_id)
        assert sanitized == expected
        assert "/" not in sanitized and ".." not in sanitized


def test_case_path_uses_berlin_local_date(tmp_path: Path):
    late_utc = datetime(2026, 12, 31, 23, 30, tzinfo=ZoneInfo("UTC"))
    assert case_path(tmp_path, "MS-1", late_utc).name == "2027-01-01-MS-1"


def test_extract_review_template_removes_html_and_unescapes_entities():
    page = '''<h2 id="review-structure">Review structure</h2>
    <pre><code># Summary
<span>- Evidence &amp; clarity</span></code></pre>'''
    assert extract_review_structure_markdown(page) == "# Summary\n- Evidence & clarity\n"
    with pytest.raises(ValueError, match="Could not find section"):
        extract_review_structure_markdown("<p>not the expected page</p>")


def test_fetch_template_only_requests_public_handbook(monkeypatch: pytest.MonkeyPatch):
    import urllib.request

    class Headers:
        def get_content_charset(self):
            return "utf-8"

    class Response:
        headers = Headers()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return b"<h2 id='review-structure'></h2><pre><code>Template</code></pre>"

    requests = []

    def fake_urlopen(request, timeout):
        requests.append((request, timeout))
        return Response()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    html = fetch_template_html()
    assert "Template" in html
    assert len(requests) == 1
    request, timeout = requests[0]
    assert request.full_url == HANDBOOK_URL
    assert request.data is None
    assert timeout == 30


def test_review_metadata_quotes_ids_for_yaml():
    due = datetime(2026, 12, 15, 9, tzinfo=ZoneInfo("Europe/Berlin"))
    text = build_review_markdown('ID: "quoted"', due, "## Review\n")
    assert 'id: "ID: \\"quoted\\""' in text
    assert "date: 2026-12-15" in text
    assert "status: invited" in text and "tags: []" in text
    assert text.endswith("## Review\n")


def test_create_review_writes_local_markdown_and_vtodo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import urllib.request

    def no_network(*args, **kwargs):
        raise AssertionError("Review creation must not access the network")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=ZoneInfo("UTC"))
    due = datetime(2026, 12, 15, 9, tzinfo=ZoneInfo("Europe/Berlin"))
    folder, files = create_review(tmp_path, "ISFI-D-25-01014_R1", due, "## Review\n", 5, now)
    assert folder.name == "2026-01-02-ISFI-D-25-01014_R1"
    assert {path.name for path in files} == {"review.md", "task.ics"}
    review = (folder / "review.md").read_text()
    assert 'id: "ISFI-D-25-01014_R1"' in review and "## Review" in review
    ics = (folder / "task.ics").read_bytes().decode("utf-8")
    assert "BEGIN:VTODO\r\n" in ics and "END:VTODO\r\n" in ics
    assert "BEGIN:VALARM\r\n" in ics and "END:VALARM\r\n" in ics
    assert "SUMMARY:Peer review due: ISFI-D-25-01014_R1\r\n" in ics
    assert "TRIGGER;RELATED=END:-P5D\r\n" in ics
    assert "DUE;TZID=Europe/Berlin:20261215T090000\r\n" in ics
    assert "STATUS:NEEDS-ACTION\r\n" in ics and "PRIORITY:5\r\n" in ics


def test_duplicate_case_is_not_overwritten(tmp_path: Path):
    now = datetime(2026, 1, 2, tzinfo=ZoneInfo("Europe/Berlin"))
    due = datetime(2026, 12, 15, 9, tzinfo=ZoneInfo("Europe/Berlin"))
    create_review(tmp_path, "MS-1", due, "Template\n", now=now)
    with pytest.raises(FileExistsError):
        create_review(tmp_path, "MS-1", due, "Changed template\n", now=now)
    assert (tmp_path / "2026-01-02-MS-1" / "review.md").read_text().endswith("Template\n")


def test_peer_review_cli_noninteractive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import labot.peer_review as peer_review

    reviews_dir = tmp_path / "reviews"
    action_dir = tmp_path / "action-office"
    action_dir.mkdir()
    monkeypatch.setenv("REVIEWS_DIR", str(reviews_dir))
    monkeypatch.setenv("ACTION_DIR", str(action_dir))
    monkeypatch.setattr(peer_review, "fetch_template_html", lambda: '<h2 id="review-structure"></h2><pre><code>## Review</code></pre>')
    from click.testing import CliRunner

    result = CliRunner().invoke(
        main,
        ["peer-review", "create", "--manuscript-id", "MS-CLI", "--deadline", "2026-12-15"],
    )
    assert result.exit_code == 0, result.output
    assert "Thunderbird Tasks" in result.output
    case = next(reviews_dir.iterdir())
    assert (case / "review.md").is_file() and (case / "task.ics").is_file()
    link = action_dir / "MS-CLI"
    assert link.is_symlink() and link.resolve() == case.resolve()


def test_prompt_values_converts_reminder_days_to_int(monkeypatch: pytest.MonkeyPatch):
    import sys
    from types import ModuleType, SimpleNamespace

    import labot.peer_review as peer_review

    class NumberPrompt:
        def execute(self):
            return "7"

    inquirer = SimpleNamespace(number=lambda **kwargs: NumberPrompt())
    inquirer_module = ModuleType("InquirerPy")
    inquirer_module.inquirer = inquirer
    monkeypatch.setitem(sys.modules, "InquirerPy", inquirer_module)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))

    _, _, reminder_days = peer_review.prompt_values("MS-1", "2026-12-15", None)

    assert reminder_days == 7
    assert isinstance(reminder_days, int)
