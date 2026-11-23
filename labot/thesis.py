#! /usr/bin/env python3
"""Command-line interface for CoLRev."""
from __future__ import annotations

import subprocess
import webbrowser
from datetime import date
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from pathlib import Path

import inquirer
import yamale
import yaml
from git import Repo
from github import Github
from mailmerge import MailMerge

import labot.utils

# flake8: noqa: E501

THESIS_DOCS_URL = "https://digital-work-lab.github.io/handbook/docs/30-teaching/30_processes/30.40.theses.html#grading"


class Thesis:
    def __init__(
        self,
        id: str,
        student: str,
        student_id: str,
        level: str,
        status: str,
        degree_program: str,
        work_time_months: str,
        industry_partner: str,
        date_of_registration: str,
        deadline_submission: str,
        date_of_actual_submission: str,
        deadline_for_the_review: str,
        date_review_created: str,
        plagiarism_check_result: str,
        supervisor: str,
        title: str,
        filename: str,
    ):
        self.student = student
        self.id = id  # [:3]
        self.student_id = student_id
        self.level = level
        self.status = status
        self.degree_program = degree_program
        self.work_time_months = work_time_months
        self.industry_partner = industry_partner
        self.date_of_registration = date_of_registration
        self.deadline_submission = deadline_submission
        self.date_of_actual_submission = date_of_actual_submission
        self.deadline_for_the_review = deadline_for_the_review
        self.date_review_created = date_review_created
        self.plagiarism_check_result = plagiarism_check_result
        self.supervisor = supervisor
        self.title = title
        self.filename = Path(filename)
        self.review_filename = self.filename.parent / Path("review.md")

    def __str__(self) -> str:
        return f"{self.student} - {self.title} - {self.status}"

    def __repr__(self) -> str:
        return self.__str__()

    def formatted_student(self) -> str:
        last, first = self.student.split(", ")
        return f"{first} {last}"

    def to_dict(self) -> dict:
        return {
            "student": self.student,
            "student_id": self.student_id,
            "degree_program": self.degree_program,
            "work_time_months": self.work_time_months,
            "industry_partner": self.industry_partner,
            "date_of_registration": self.date_of_registration,
            "deadline_submission": self.deadline_submission,
            "date_of_actual_submission": self.date_of_actual_submission,
            "deadline_for_the_review": self.deadline_for_the_review,
            "date_review_created": self.date_review_created,
            "plagiarism_check_result": self.plagiarism_check_result,
            "status": self.status,
            "supervisor": self.supervisor,
            "title": self.title,
        }

    def generate_gantt_chart_for_student(self) -> None:
        print(f"Generating Gantt chart for {self.student}")
        gantt_chart = [
            "gantt",
            f"    title Progress, {self.student}",
            "    dateFormat  YYYY-MM-DD",
        ]

        # Registration milestone
        gantt_chart.append("    section Registration")
        gantt_chart.append(f"    Registration: milestone, {self.date_of_registration},")

        work_end_date = None
        if self.deadline_submission:
            registration_date = datetime.strptime(
                self.date_of_registration, "%Y-%m-%d"
            )
            work_end_date = datetime.strptime(self.deadline_submission, "%Y-%m-%d")
            work_time_days = (work_end_date - registration_date).days
            gantt_chart.append("    section Work Progress")
            if datetime.now() > work_end_date or self.status == "submitted":
                gantt_chart.append(
                    f"    Work Time ({self.work_time_months} months): done, {self.date_of_registration}, {work_time_days}d"
                )
            else:
                gantt_chart.append(
                    f"    Work Time ({self.work_time_months} months): active, {self.date_of_registration}, {work_time_days}d"
                )
        else:
            gantt_chart.append("    %% Work duration and submission deadline are pending")

        submission_date = None
        if self.date_of_actual_submission:
            submission_date = datetime.strptime(
                self.date_of_actual_submission, "%Y-%m-%d"
            )
            gantt_chart.append(
                f"    Actual Submission: milestone, {submission_date.strftime('%Y-%m-%d')}, 1d"
            )
        elif work_end_date:
            submission_date = work_end_date
            gantt_chart.append(
                f"    Expected Submission: milestone, {submission_date.strftime('%Y-%m-%d')}, 1d"
            )

        if submission_date:
            # Review process section
            gantt_chart.append("    section Review Process")

            review_start_date = submission_date + timedelta(days=1)
            review_period_days = 90
            review_end_date = review_start_date + timedelta(days=review_period_days)

            if datetime.now() > review_end_date:
                gantt_chart.append(
                    f"    Review period: done, {review_start_date.strftime('%Y-%m-%d')}, {review_period_days}d"
                )
            else:
                gantt_chart.append(
                    f"    Review period: active, {review_start_date.strftime('%Y-%m-%d')}, {review_period_days}d"
                )

            if self.date_review_created:
                review_created_date = datetime.strptime(
                    self.date_review_created, "%Y-%m-%d"
                )
                gantt_chart.append(
                    f"    Review Created: milestone, {review_created_date.strftime('%Y-%m-%d')}, 1d"
                )
            else:
                gantt_chart.append(
                    f"    Expected Review Completion: milestone, {review_end_date.strftime('%Y-%m-%d')}, 1d"
                )

        print("\n".join(gantt_chart))
        # update gatt chart in self.filename (replace existing mermai)

        # Update Gantt chart in file
        filename = Path("theses") / self.filename
        with open(filename) as file:
            lines = file.readlines()

        # Replace existing Mermaid section
        with open(filename, "w") as file:
            in_mermaid_block = False
            for line in lines:
                if line.strip() == "```mermaid":
                    in_mermaid_block = True
                    file.write(line)
                    file.write("\n".join(gantt_chart) + "\n")
                elif line.strip() == "```" and in_mermaid_block:
                    in_mermaid_block = False
                    file.write(line)  # Add closing code block
                elif not in_mermaid_block:
                    file.write(line)

    def notify_for_inactive_students(self, github_repo: Github) -> None:
        if self.status != "registered":
            return
        print("Notification for inactive students")
        # get last modified date of the file
        filename = Path("theses") / self.filename
        commits = github_repo.get_commits(path=str(filename))
        last_commit = commits[0]
        last_modified = last_commit.commit.committer.date
        days_since_last_modified = (datetime.now(timezone.utc) - last_modified).days
        print(days_since_last_modified)
        if days_since_last_modified < 45:
            return
        print(f"Notify {self.student} for inactivity")
        issue_title = f"Thesis Inactivity: {self.student}"

        # TODO : extract the following to a method (check whether issue exists and only if it does not exist, create a new one)

        # Check if an issue with this title already exists
        existing_issues = github_repo.get_issues(state="open")
        for issue in existing_issues:
            if issue.title == issue_title:
                print("Issue already exists. Skipping creation.")
                return

        template = labot.utils.get_template("thesis_inactivity_issue.md.j2")
        github_repo.create_issue(
            title=issue_title,
            body=template.render(self.to_dict()),
            assignee="geritwagner",
        )

    def notify_close_to_submission(self, github_repo: Github) -> None:
        if self.status != "registered":
            return
        if not self.deadline_submission:
            return
        print("Notification for close to submission")

        submission_date = datetime.strptime(self.deadline_submission, "%Y-%m-%d")
        days_until_submission = (submission_date - datetime.now()).days
        print(days_until_submission)
        if days_until_submission > 14:
            return

        print(f"Notify {self.student} for close to submission")
        issue_title = f"Thesis Close to Submission: {self.student}"
        # return if an open/closed issue exists wit hthe issue_title
        for issue in github_repo.get_issues(state="all"):
            if issue.title == issue_title:
                return

        template = labot.utils.get_template("thesis_close_to_submission_issue.md.j2")

        github_repo.create_issue(
            title=issue_title,
            body=template.render(self.to_dict()),
            assignee="geritwagner",
        )


def get_thesis() -> Thesis:
    # Load theses from YAML files

    THESES_PATH = Path("/home/gerit/repos/theses-confidential")
    if not THESES_PATH.is_dir():
        raise Exception(f"{THESES_PATH} does not exist")

    theses_data = load_theses(theses_path=THESES_PATH)

    print(
        "\nCollecting students with date_of_actual_submission != '' and status != 'archived\n"
    )
    student_choices = {
        f"{thesis.student} ({thesis.student_id})": thesis.student_id
        for thesis in theses_data
        if thesis.date_of_actual_submission != "" and thesis.status != "archived"
    }

    questions = [
        inquirer.List(
            "student",
            message="Select a student:",
            choices=student_choices.keys(),
        )
    ]
    answers = inquirer.prompt(questions)
    selected_student_id = student_choices[answers["student"]]
    selected_thesis = [
        thesis for thesis in theses_data if thesis.student_id == selected_student_id
    ][0]
    return selected_thesis


def create_review_file(thesis: Thesis) -> None:
    print("Creating review file...")
    # Add logic to create the review file here
    review_content = f"""---
subject: "Review: {thesis.level.capitalize()}'s Thesis"
candidate: "{thesis.student}"
student_id: {int(thesis.student_id)}
thesis_id: 35.{thesis.id}
title: "{thesis.title}"
---

<!--
https://digital-work-lab.github.io/handbook/docs/30-teaching/30_processes/30.40.theses.html#grading
-->

<!-- Summary paragraph -->

The thesis, "{thesis.title}" by {thesis.formatted_student()}, ...

<!-- Formal requirements summary -->

<!-- Main criteria summary: process -->

<!-- Main criteria summary: contribution -->

<!-- Summary of main strengths and shortcomings -->

The main strengths are ...
The main shortcomings are ...

Overall, I therefore recommend a grade of XXXXX for {thesis.formatted_student()}'s {thesis.level.capitalize()}'s thesis.
"""

    with open(thesis.review_filename, "w") as review_file:
        review_file.write(review_content)

    webbrowser.open_new_tab(THESIS_DOCS_URL)
    # open the thesis.review_filename in the default editor
    subprocess.run(["code", thesis.review_filename])


def generate_review(thesis: Thesis) -> None:
    # Read the Markdown file
    with open(thesis.review_filename) as file:
        content = file.read()

    # Separate frontmatter and body
    if content.startswith("---"):
        parts = content.split("---", 2)
        metadata = yaml.safe_load(parts[1])
        body = parts[2].strip()
    else:
        raise ValueError("No frontmatter found in the Markdown file.")

    # Process the body to remove comments
    lines = body.split("\n")
    lines_wo_comments = []
    skipping_comment = False
    for line in lines:
        if line.startswith("<!--"):
            skipping_comment = True
        if "-->" in line:
            skipping_comment = False
            continue
        if skipping_comment:
            continue
        lines_wo_comments.append(line)

    metadata["body"] = "\n".join(lines_wo_comments)
    metadata["review"] = metadata["body"]
    metadata["Date"] = str(date.today())

    # Populate the template
    template_1 = "/home/gerit/repos/labot/labot/review_template.docx"
    document_1 = MailMerge(template_1)

    # Add required fields for the merge
    metadata["thesis_id"] = str(metadata["thesis_id"])
    metadata["candidate"] = str(metadata["candidate"])
    metadata["title"] = str(metadata["title"])
    metadata["student_id"] = str(metadata["student_id"])

    document_1.merge(**metadata)
    document_1.write(
        f'{str(date.today())}-{metadata["thesis_id"]}-{metadata["candidate"].replace(" ", "_").replace(",","")}_Gutachten.docx'
    )


def grade() -> None:
    # assert that the current dir is .../theses-confidential/reviews
    assert (
        Path.cwd().parent.name == "theses-confidential"
    ), "Please run this command from a theses-confidential/student_name directory."

    thesis = get_thesis()

    if not Path(thesis.review_filename).exists():
        print(thesis)
        create_review_file(thesis)
        print(f"Created review file: {thesis.review_filename}")
        return

    if "y" == input("Grading completed? (y/n)"):
        print("Grading completed.")
        print(f"Selected review file: {thesis.review_filename}")
        generate_review(thesis)
        # TODO : set status to archived


def load_theses(theses_path: Path = Path("theses")) -> list:
    # iterate over all md files in the theses directory
    theses = []
    for thesis_file in Path(theses_path).rglob("*/notes.md"):
        try:
            # Extract YAML header and validate
            yaml_header = thesis_file.read_text().split("---")[1]
            data = yamale.make_data(content=yaml_header)
            data[0][0]["id"] = thesis_file.parent.name
            theses.append(Thesis(**data[0][0], filename=thesis_file))
        except TypeError as exc:
            print(exc)
            raise Exception(f"TypeError in {thesis_file}") from exc
    return theses


def update_thesis_metadata(thesis: Thesis) -> None:

    # Update the yaml metadata of the thesis

    # Load the file
    thesis_file = Path(thesis.filename)
    thesis_content = thesis_file.read_text()

    # Generate yaml header
    yaml_header = f"""---
student: {thesis.student}
title: "{thesis.title}"
level: {thesis.level}
student_id: {thesis.student_id}
status: {thesis.status}
supervisor: {thesis.supervisor}
degree_program: {thesis.degree_program}
industry_partner: {thesis.industry_partner}
date_of_registration: '{thesis.date_of_registration}'
work_time_months: {thesis.work_time_months}
deadline_submission: '{thesis.deadline_submission}'
date_of_actual_submission: '{thesis.date_of_actual_submission}'
plagiarism_check_result: '{thesis.plagiarism_check_result}'
deadline_for_the_review: '{thesis.deadline_for_the_review}'
date_review_created: '{thesis.date_review_created}'
---"""
    # replace existing yaml header
    thesis_content = thesis_content.split("---", 2)[2]

    # Update the file
    thesis_file.write_text(yaml_header + thesis_content)


def generate_gantt(theses: list, local_repo: Repo) -> None:
    """Generate a Gantt chart for all active theses."""

    print("Generating Gantt chart...")

    active_theses = [thesis for thesis in theses if thesis.status != "archived"]
    sorted_theses = sorted(
        active_theses,
        key=lambda x: datetime.strptime(x.date_of_registration, "%Y-%m-%d"),
    )
    gantt_chart = ["gantt", "    title Active Theses", "    dateFormat  YYYY-MM-DD"]

    for thesis in sorted_theses:
        gantt_chart.append(f"    section {thesis.student} ({thesis.student_id})")

        if not thesis.deadline_submission:
            gantt_chart.append("    %% Work duration and submission deadline are pending")
            continue

        registration_date = datetime.strptime(thesis.date_of_registration, "%Y-%m-%d")
        work_end_date = datetime.strptime(thesis.deadline_submission, "%Y-%m-%d")
        work_time_days = (work_end_date - registration_date).days

        if datetime.now() > work_end_date or thesis.status == "submitted":
            gantt_chart.append(
                f"    {thesis.work_time_months} months: done, {thesis.date_of_registration}, {work_time_days}d"
            )
        else:
            gantt_chart.append(
                f"    {thesis.work_time_months} months: active, {thesis.date_of_registration}, {work_time_days}d"
            )

        if thesis.date_of_actual_submission:
            submission_date = datetime.strptime(
                thesis.date_of_actual_submission, "%Y-%m-%d"
            )
            # grading_end_date = submission_date + timedelta(days=90)
            gantt_chart.append(
                f"    Grading: crit, {submission_date.strftime('%Y-%m-%d')}, 90d"
            )

    print("\n".join(gantt_chart))
    file_path = "gantt_chart.md"
    with open(file_path, "w") as file:
        file.write("# Gantt Chart\n")
        file.write("```mermaid\n")
        file.write("\n".join(gantt_chart))
        file.write("\n```\n")

    print("Gantt chart generated and saved as gantt_chart.md")

    # add, commit and push the gantt_chart.md file
    local_repo.git.add(file_path)
    local_repo.index.commit("Update availability chart")
    origin = local_repo.remotes.origin
    origin.push("main")


def previous_bimonth_date() -> datetime:
    today = datetime.today()
    current_year = today.year
    current_month = today.month

    # Define bi-monthly start dates
    bi_months = [2, 4, 6, 8, 10, 12]  # Feb, Apr, Jun, Aug, Oct, Dec
    if current_month in bi_months:
        prev_month = current_month
    else:
        prev_month = next(
            (m for m in reversed(bi_months) if m < current_month), bi_months[-1]
        )

    # If we wrapped around to the previous year
    prev_year = current_year if prev_month < current_month else current_year - 1

    return datetime(prev_year, prev_month, 1)


def create_issue_accept_thesis_supervision(github_repo: Github) -> None:

    next_month = previous_bimonth_date()

    issue_title = f"[thesis-supervision-decisions]: {next_month.strftime('%Y-%m')}"
    print(f"Check for issue: {issue_title}")
    for issue in github_repo.get_issues(state="all"):
        if issue.title == issue_title:
            return

    # create issue
    # template = labot.utils.get_template("thesis_inactivity_issue.md.j2")

    github_repo.create_issue(
        title=issue_title,
        body="Confirm theses",  # template.render(self.to_dict())
        assignee="geritwagner",
    )
