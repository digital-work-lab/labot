#! /usr/bin/env python3
"""Thesis repository commands."""
import difflib
import json
import os
import re
from datetime import date
from datetime import datetime
from datetime import timedelta
from pathlib import Path

import git
from github import Github
from github.Issue import Issue
from PyPDF2 import PdfReader

import labot.monitor_email
import labot.thesis
import labot.utils
from labot.constants import ThesisStatus


def _normalize(s: str) -> str:
    # lowercase, collapse spaces/newlines and strip punctuation
    s = s.lower()
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"[^\w\s]", "", s)
    return s.strip()


def _similar(a: str, b: str) -> float:
    # 0..1 similarity
    return difflib.SequenceMatcher(None, _normalize(a), _normalize(b)).ratio()


class ThesisRepo:

    REPO_NAME = "digital-work-lab/theses-confidential"

    def __init__(self) -> None:

        # Tokens
        self.GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
        if not self.GITHUB_TOKEN:
            raise OSError("The GITHUB_TOKEN environment variable is not set or empty.")

        # Paths
        if Path.cwd().name != "theses-confidential":
            raise OSError("Current working directory must be 'theses-confidential'.")
        theses_path = Path.cwd()  # / "theses"
        assert theses_path.is_dir(), f"The directory {theses_path} does not exist."

        # Theses
        self.theses = labot.thesis.load_theses(theses_path=theses_path)

    # Create a pull-request with student details and word file, add issue-link in
    # When merged: notify student in comment
    # When document signed: post in issue and close?

    def _parse_issue_body(self, issue_body: str) -> dict:
        parsed_data: dict = {}

        lines = issue_body.splitlines()

        for line in lines:
            if line.startswith("### "):
                current_key = line[4:].strip()
                parsed_data[current_key] = None
            elif line.strip():
                if current_key:
                    parsed_data[current_key] = line.strip()

        return parsed_data

    def start_registration(self, issue_url: str) -> None:
        # TODO : currently, this runs in the students' repository.
        # It should copy the word file to the theses-confidential repository
        # Better: e-mail monitor: header "[digital-work-labot]: Start registration"
        # In this case, we would also have the e-mail address.

        g = Github(self.GITHUB_TOKEN)

        try:
            parts = issue_url.split("/")
            repo_name = f"{parts[3]}/{parts[4]}"
            issue_number = int(parts[-1])
        except (IndexError, ValueError):
            print("Invalid issue URL format.")
            return

        try:
            repo = g.get_repo(repo_name)
            issue = repo.get_issue(number=issue_number)
            print(f"Issue Title: {issue.title}")
            print(self._parse_issue_body(issue.body))

            comments = issue.get_comments()
            for comment in comments:
                if "started the registration" in comment.body:
                    print("Registration already started.")
                    return

            # download all docx files from the repository
            # get all files in the repository
            files = repo.get_contents("")
            for file in files:
                if file.name.endswith(".docx"):
                    print(f"Downloading file: {file.name}")
                    file_content = file.decoded_content
                    with open(file.name, "wb") as f:
                        f.write(file_content)

                    info = labot.monitor_email.append_infos_from_word(file.name)

            markdown_table = "| Key                | Value |\n"
            markdown_table += "|--------------------|-------|\n"
            for key, value in info.items():
                markdown_table += f"| {key} | {value} |\n"
            issue.create_comment(
                "Thank you. We have started the registration with the following information:\n"
                f" {markdown_table}\n\n"
                "Please check whehter the information is correct and "
                "add a comment below if there are errors. Otherwise, close the isse.\n\n"
                "Best of luck with your thesis 🎓📚🍀🤞"
            )

            # TODO : maybe post/add gantt?
            print("Comment added to the issue.")

        except Exception as e:
            print(f"An error occurred: {e}")

    def list_registration_issues(self) -> None:
        g = Github(self.GITHUB_TOKEN)

        user = g.get_user()
        repos = user.get_repos()

        registration_issues = []

        print("Scanning repositories for '[registration]' issues...\n")

        for repo in repos:
            if "thesis" not in repo.full_name.lower():
                continue
            print(f"Checking repository: {repo.full_name}")
            try:
                issues = repo.get_issues(state="open")
                for issue in issues:
                    if "[registration]" in issue.title.lower():
                        registration_issues.append(
                            {
                                "repository": repo.full_name,
                                "issue_title": issue.title,
                                "issue_url": issue.html_url,
                            }
                        )
            except Exception as e:
                print(f"Error accessing repository {repo.full_name}: {e}")

        print()
        if registration_issues:
            print(
                f"Found {len(registration_issues)} issues with '[registration]' in the title:\n"
            )
            for issue in registration_issues:
                print(f"- Repository: {issue['repository']}")
                print(f"  Title: {issue['issue_title']}")
                print(f"  URL: {issue['issue_url']}\n")

                self.start_registration(issue["issue_url"])
        else:
            print("No issues found with '[registration]' in the title.")

    def get_open_registrations(
        self,
    ) -> list:
        g = Github(self.GITHUB_TOKEN)

        user = g.get_user()
        repos = user.get_repos()

        registration_issues = []

        print("Scanning thesis repositories for word file...\n")

        for repo in repos:
            if "thesis" not in repo.full_name.lower():
                continue
            print(f"Checking repository: {repo.full_name}")
            try:
                files = repo.get_contents("")
                for file in files:
                    if file.name.endswith(".docx"):
                        print(f"Downloading file: {file.name}")
                        file_content = file.decoded_content
                        with open(file.name, "wb") as f:
                            f.write(file_content)

                        registration_issues.append(
                            {
                                "repository": repo.full_name,
                                "word_file": file.name,
                            }
                        )

                # issues = repo.get_issues(state="open")
                # for issue in issues:
                #     if "[registration]" in issue.title.lower():
                #         registration_issues.append(
                #             {
                #                 "repository": repo.full_name,
                #                 "issue_title": issue.title,
                #                 "issue_url": issue.html_url,
                #             }
                #         )
            except Exception as e:
                print(f"Error accessing repository {repo.full_name}: {e}")

        return registration_issues

    def consistency_checks(self, registration: Issue) -> None:
        # Check whether Date is after Zulassung Date
        if registration["date_of_registration"] < registration["Zulassung Date"]:
            raise ValueError("The date is before the Zulassung date.")

        # TODO : also check whether we already have a thesis (bachelor/master) for that student!

    def create_thesis_file(self, data: dict, dir_path: Path) -> Path:
        file_path = dir_path / "notes.md"
        student = data["student"]
        title = data.get("title") or "TBD"
        file_content = f"""---
student: {json.dumps(student, ensure_ascii=False)}
title: {json.dumps(title, ensure_ascii=False)}
level: {json.dumps(data['level'])}
student_id: {json.dumps(str(data['student_id']))}
status: registered
supervisor: geritwagner
degree_program: WI
industry_partner: false
date_of_registration: {json.dumps(data['date_of_registration'])}
work_time_months: ""
deadline_submission: ""
date_of_actual_submission: ""
plagiarism_check_result: ""
deadline_for_the_review: ""
date_review_created: ""
---

# {title}

```mermaid
gantt
    title Progress, {data['student']}
    dateFormat  YYYY-MM-DD
    section Registration
```"""

        with open(file_path, "w", encoding="utf-8") as file_ob:
            file_ob.write(file_content)

        print(f"File created at: {file_path}")
        return file_path

    def process_registrations(self, registrations: list) -> None:
        for registration in registrations:
            print(f"Preparing registration for {registration['student']}.")
            last_name, first_name = registration["student"].split(", ", 1)
            branch_name = re.sub(r"[^a-z0-9-]+", "_", last_name.lower()).strip("_")

            repo = git.Repo(labot.utils.get_git_dir())

            g = Github(self.GITHUB_TOKEN)
            gh_repo = g.get_repo(self.REPO_NAME)

            # check if branch_name exists on remote
            repo.remote().fetch(prune=True)
            if f"origin/{branch_name}" in [b.name for b in repo.remote().refs]:
                print(f"Branch {branch_name} already exists on remote.")
                continue

            repo.git.checkout("-b", branch_name)

            # determine next_id from thesis directories (format: 031_Uzair_Janjua)
            next_id = 1
            theses_dir = Path.cwd()
            for entry in theses_dir.iterdir():
                if entry.is_dir() and re.match(r"^\d{3}_.+", entry.name):
                    try:
                        dir_id = int(entry.name.split("_")[0])
                        if dir_id >= next_id:
                            next_id = dir_id + 1
                    except ValueError:
                        continue
            safe_name = re.sub(
                r"[^A-Za-z0-9_-]+", "_", f"{last_name}_{first_name}"
            ).strip("_")
            dir_name = f"{str(next_id).zfill(3)}_{safe_name}"
            dir_path = Path.cwd() / dir_name
            dir_path.mkdir(exist_ok=True)

            file_path = self.create_thesis_file(registration, dir_path)
            repo.git.add(file_path)
            repo.git.commit(
                "-m",
                f"Add thesis for {registration['student']}",
                "--author=Labot <noreply@github.com>",
            )

            repo.git.push("origin", branch_name)
            pr = gh_repo.create_pull(
                title=f"[registration]: {registration['student']}",
                body=(
                    f"Registration for {registration['student']}:\n\n"
                    f"**Student ID:** {registration['student_id']}\n"
                    f"**Type:** {registration['level'].capitalize()}\n"
                    f"**Registration date:** {registration['date_of_registration']}\n\n"
                    "Before merging, add the thesis title and set the work duration and "
                    "submission deadline in `notes.md`.\n\n"
                    "- [ ] Set the industry partner field (if applicable)\n"
                    f" 🚀 To accept, simply merge this pull request."
                ),
                head=branch_name,
                base="main",
            )

            pr.add_to_assignees("geritwagner")
            # Note: simultaneously creating registrations may lead to duplicate IDs
            # But this should be resolved quickly with the validation checks (when merging the second PR)

            repo.git.checkout("main")
            repo.git.branch("-D", branch_name)

            print(f"Pull request created: {pr.html_url}")

    def _extract_text_from_pdf(self, pdf_file: Path) -> str:
        try:
            reader = PdfReader(pdf_file)
            all_text = []
            for page in reader.pages:
                all_text.append(page.extract_text())

            return "\n".join(all_text)
        except FileNotFoundError:
            return "The PDF file was not found."
        except Exception as e:
            return f"An error occurred: {e}"

    def _get_new_submissions(self, repo: Github) -> list:
        issues = repo.get_issues(state="open")
        submissions = []
        for issue in issues:
            if not issue.title.startswith("[Thesis Submission]"):
                continue
            if len(list(issue.get_comments())) == 0:
                submissions.append(issue)
        return submissions

    def _questionnaire_select_thesis(self, text: str, top_n: int = 5):
        """
        Ask the user to choose a thesis when no exact match was found.
        Returns the chosen Thesis object or None.
        """
        norm_text = _normalize(text)

        # Score candidates by (title similarity + student name presence/similarity)
        scored = []
        for t in self.theses:
            if t.status != ThesisStatus.REGISTERED:
                continue

            title_score = _similar(t.title, norm_text)
            # Use only the "Lastname" part before comma, as in your original code
            student_last = t.student.split(",")[0] if t.student else ""
            student_in_text = 1.0 if _normalize(student_last) in norm_text else 0.0
            student_score = max(student_in_text, _similar(student_last, norm_text))

            # Weighted score: tweak weights if you like
            score = 0.7 * title_score + 0.3 * student_score
            scored.append((score, t))

        if not scored:
            print("No registered theses to choose from.")
            return None

        scored.sort(key=lambda x: x[0], reverse=True)
        candidates = scored[:top_n]

        print("\nNo exact thesis match found. Please choose the best match:")
        for i, (score, t) in enumerate(candidates, start=1):
            print(
                f"[{i}] {t.student} — {t.title}  (score: {score:.2f})  [status: {t.status}]"
            )
        print("[0] None of the above")

        while True:
            choice = input("Enter number: ").strip()
            if choice.isdigit():
                idx = int(choice)
                if idx == 0:
                    return None
                if 1 <= idx <= len(candidates):
                    return candidates[idx - 1][1]
            print(f"Please enter a number between 0 and {len(candidates)}.")

    def find_thesis_with_fallback(self, text: str):
        """
        Your original matching, plus a questionnaire fallback if nothing matches.
        Returns Thesis or None.
        """
        thesis = None
        for current_thesis in self.theses:
            if current_thesis.status != ThesisStatus.REGISTERED:
                continue

            if current_thesis.student.split(",")[
                0
            ].lower() in text.lower() and current_thesis.title.lower().replace(
                " ", ""
            ) in text.lower().replace(
                " ", ""
            ).replace(
                "\n", ""
            ):
                print(f"Found thesis: {current_thesis.to_dict()}")
                thesis = current_thesis
                break

        if thesis is None:
            thesis = self._questionnaire_select_thesis(text)

        return thesis

    def _handle_submissions(self, new_submission: Issue) -> None:

        print(new_submission)
        comments = list(new_submission.get_comments())

        if len(comments) == 0:
            attachment_url = None
            markdown_link_pattern = r"\[.*?\]\((.*?)\)"

            match = re.search(markdown_link_pattern, new_submission.body)
            if match and match.group(1).endswith(".pdf"):
                attachment_url = match.group(1)

            if not attachment_url:
                for comment in comments:
                    match = re.search(markdown_link_pattern, comment.body)
                    if match and match.group(1).endswith(".pdf"):
                        attachment_url = match.group(1)
                        break

            if attachment_url:
                print(f"Download PDF from: {attachment_url}")

                # Download of attachments problematic:
                # https://github.com/cli/cli/issues/9046

            input("save as submission.pdf")
            submission_pdf = Path.cwd() / "submission.pdf"
            # submission_pdf = Path(
            #     "/home/gerit/ownCloud/data/teaching/theses-confidential/submissions/028_Klarmann_Jessica_Petra.pdf"
            # )

            text = self._extract_text_from_pdf(submission_pdf)

            # match date "DD.MM.YYYY" from text
            date_match = re.search(r"\d{2}\.\d{2}\.20\d{2}", text)

            if date_match:
                submission_date = re.sub(
                    r"(\d{2})\.(\d{2})\.(\d{4})", r"\3-\2-\1", date_match.group(0)
                )
            else:
                print("Did not find submission date - using today as a fallback.")
                submission_date = str(date.today())

            if len(text) < 1000:
                print("No text extracted from the PDF.")
                return

            thesis = None
            for current_thesis in self.theses:
                if current_thesis.status != ThesisStatus.REGISTERED:
                    continue

                if current_thesis.student.split(",")[
                    0
                ].lower() in text.lower() and current_thesis.title.lower().replace(
                    " ", ""
                ) in text.lower().replace(
                    " ", ""
                ).replace(
                    "\n", ""
                ):
                    print(f"Found thesis: {current_thesis.to_dict()}")
                    thesis = current_thesis
                    break

            thesis = self.find_thesis_with_fallback(text)

            if thesis is None:
                print("No matching thesis found.")
                return

            if "y" != input("Confirm the thesis? [y/n]"):
                return

            print("- Add file to repository")
            # rename submission.pdf to submissions/XXX_student.pdf

            new_path = thesis.filename.parent / Path("submission.pdf")
            submission_pdf.rename(new_path)
            # update status in the thesis file
            thesis.status = ThesisStatus.SUBMITTED
            thesis.date_of_actual_submission = str(submission_date)
            labot.thesis.update_thesis_metadata(thesis)

            try:
                # add new_file and thesis.filename to git using gitpython
                print("- Add commit and push")
                repo = git.Repo(Path.cwd())
                repo.git.add(new_path)
                repo.git.add(Path("theses") / thesis.filename)
                repo.git.commit("-m", f"Add submission for {thesis.student}")
                repo.git.push()
            except Exception as exc:
                print(exc)

            pdf_file_path = (
                f"https://github.com/{self.REPO_NAME}/blob/main/submissions/"
                + f"{str(thesis.filename).replace('.md', '.pdf')}"
            )
            notes_file_path = f"https://github.com/{self.REPO_NAME}/blob/main/theses/{thesis.filename}"

            date_format = "%Y-%m-%d"
            date_of_actual_submission = datetime.strptime(
                thesis.date_of_actual_submission, date_format
            )

            # thesis.date_of_actual_submission + 3 months
            greading_target = date_of_actual_submission + timedelta(days=14)
            grading_deadline = date_of_actual_submission + timedelta(days=90)

            # TODO : -> jinja
            print("- Respond to issue")
            reply_body = (
                f"Thesis matched successfully!\n\n"
                f"**Student:** {thesis.student}\n"
                f"**Title:** {thesis.title}\n"
                f"**Notes:** [file]({notes_file_path})\n\n"
                f"**PDF:** [file]({pdf_file_path})\n\n"
                f"Supervisor: @{thesis.supervisor}\n"
                f"Please do your best to complete the review by {greading_target.strftime('%Y-%m-%d')} "
                f"(official deadline: {grading_deadline.strftime("%Y-%m-%d")})\n\n"
                f"- [ ] Plagiarism check with [Turnitin](https://www.uni-bamberg.de/its/turnitin)\n"
                # TODO automatically mark XY_thesis.md?
                "- [handbook: process](https://digital-work-lab.github.io/handbook/docs/30-teaching/"
                "30_processes/30.52.plagiarism.html#resources)\n"
                f"- [ ] Create the review, using `labot thesis --grade`\n"
                f"- [ ] Print/sign/submit the review\n"
                f"- [ ] Invite student to the feedback session\n"
            )
            new_submission.create_comment(reply_body)

    @staticmethod
    def _prompt_registration() -> dict:
        while True:
            student = input("Student name (Last, First): ").strip()
            name_parts = [part.strip() for part in student.split(",")]
            if len(name_parts) == 2 and all(name_parts):
                student = f"{name_parts[0]}, {name_parts[1]}"
                break
            print("Enter the name as 'Last, First'.")

        while True:
            student_id = input("Student ID: ").strip()
            if student_id:
                break
            print("Student ID cannot be empty.")

        while True:
            registration_date = input("Registration date (YYYY-MM-DD): ").strip()
            try:
                parsed_date = datetime.strptime(registration_date, "%Y-%m-%d")
                if parsed_date.strftime("%Y-%m-%d") == registration_date:
                    break
            except ValueError:
                pass
            print("Enter a valid date in YYYY-MM-DD format.")

        while True:
            level = input("Thesis type (bachelor/master): ").strip().lower()
            if level in {"bachelor", "master"}:
                break
            print("Thesis type must be 'bachelor' or 'master'.")

        return {
            "student": student,
            "student_id": student_id,
            "date_of_registration": registration_date,
            "level": level,
            "title": "TBD",
        }

    def registrations(self) -> None:
        registration = self._prompt_registration()
        self.process_registrations([registration])

        # list_registration_issues(self.GITHUB_TOKEN)

    def submissions(self) -> None:
        print(
            f"Check thesis submissions (issues in https://github.com/{self.REPO_NAME}/issues)"
        )

        g = Github(self.GITHUB_TOKEN)
        repo = g.get_repo(self.REPO_NAME)

        # TODO : instead of scanning new/open issues, we should scan the submissions directory, compare to issues (and create new issues if necessary)
        new_submissions = self._get_new_submissions(repo)
        print(f"Found {len(new_submissions)} new submissions.\n\n")
        if new_submissions:
            for new_submission in new_submissions:

                self._handle_submissions(new_submission)

                # TODO : add files to git
                print("Temporary:")
                break

            # TODO : if len(comments) == 1...
