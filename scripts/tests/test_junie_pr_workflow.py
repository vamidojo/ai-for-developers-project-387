import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.junie_pr_workflow import (
    DEFAULT_MODEL,
    FIX_HISTORY_RETENTION_DAYS,
    JUNIE_BUILD,
    JUNIE_VERSION,
    REPOSITORY,
    REVIEW_WORKFLOW,
    GitHubAPI,
    SkipReview,
    WorkflowError,
    _changed_line_ranges,
    _changed_line_ranges_for_side,
    _fix_failure_status,
    _render_comment,
    _source_issue_number,
    _validate_fix_result,
    _validate_review_result,
    apply_fix_patch,
    build_fix_signal,
    count_fix_reservations,
    parse_trusted_authors,
    prepare_fix_context,
    prepare_review,
    publish_result,
    push_fix_commit,
    report_fix_status,
    reserve_fix_request,
    run_agent,
    run_fix_agent,
    verify_fix_context_current,
    verify_review_current,
)

HEAD_SHA = "a" * 40
OTHER_SHA = "b" * 40
REPOSITORY_ID = 101
PULL_NUMBER = 27
RUN_ID = 804
RUN_ATTEMPT = 1
WORKFLOW_ID = 52


class FakeGitHubAPI:
    def __init__(self) -> None:
        self.repository = {"id": REPOSITORY_ID, "full_name": REPOSITORY}
        self.workflow = {"id": WORKFLOW_ID, "path": REVIEW_WORKFLOW}
        self.run = {
            "id": RUN_ID,
            "run_attempt": RUN_ATTEMPT,
            "workflow_id": WORKFLOW_ID,
            "event": "pull_request",
            "status": "completed",
            "conclusion": "success",
            "repository": {"id": REPOSITORY_ID},
            "head_repository": {"id": REPOSITORY_ID},
            "html_url": f"https://github.com/{REPOSITORY}/actions/runs/{RUN_ID}",
            "pull_requests": [
                {"number": PULL_NUMBER, "head": {"sha": HEAD_SHA}},
            ],
        }
        self.pull = {
            "number": PULL_NUMBER,
            "state": "open",
            "title": "Booking guard",
            "body": (
                f"## Согласование человеком\nhttps://github.com/{REPOSITORY}/issues/18"
            ),
            "user": {"id": 201, "login": "vamidojo", "type": "User"},
            "base": {"ref": "main", "repo": {"id": REPOSITORY_ID}},
            "head": {
                "sha": HEAD_SHA,
                "ref": "review-branch",
                "repo": {"id": REPOSITORY_ID},
            },
            "changed_files": 1,
        }
        self.fail_get: set[str] = set()
        self.fail_paginated: set[str] = set()
        self.comments: list[dict[str, Any]] = []
        self.posted: list[dict[str, Any]] = []
        self.check_runs = {
            "total_count": 1,
            "check_runs": [
                {
                    "name": "CI",
                    "status": "completed",
                    "conclusion": "success",
                    "html_url": "https://github.com/checks/ci",
                },
            ],
        }
        self.status = {"state": "success", "statuses": []}

    def get(self, path: str) -> Any:
        if path in self.fail_get:
            raise WorkflowError("API read unavailable")
        if path == f"/repos/{REPOSITORY}":
            return self.repository
        if path == f"/repos/{REPOSITORY}/actions/runs/{RUN_ID}/attempts/{RUN_ATTEMPT}":
            return self.run
        if path in {
            f"/repos/{REPOSITORY}/actions/workflows/{WORKFLOW_ID}",
            f"/repos/{REPOSITORY}/actions/workflows/junie-review.yml",
        }:
            return self.workflow
        if path.startswith(f"/repos/{REPOSITORY}/actions/workflows/"):
            workflow_id = int(path.rsplit("/", 1)[-1])
            return {"id": workflow_id, "path": ".github/workflows/other.yml"}
        if path == f"/repos/{REPOSITORY}/pulls/{PULL_NUMBER}":
            return self.pull
        if path == f"/repos/{REPOSITORY}/pulls/{PULL_NUMBER}/files?per_page=100&page=1":
            return [
                {
                    "filename": "backend/src/backend/application/bookings.py",
                    "status": "modified",
                    "additions": 1,
                    "deletions": 1,
                    "patch": "@@ -1,2 +1,2 @@\n from datetime import datetime\n-old = False\n+new = True",
                },
            ]
        if path.startswith(f"/repos/{REPOSITORY}/contents/"):
            return {
                "encoding": "base64",
                "content": base64.b64encode(
                    b"from datetime import datetime\nnew = True\n"
                ).decode(),
            }
        if path == f"/repos/{REPOSITORY}/issues/18":
            return {
                "number": 18,
                "title": "Approved booking specification",
                "body": "Confirmed by owner.",
                "state": "open",
                "user": {"login": "vamidojo"},
                "html_url": f"https://github.com/{REPOSITORY}/issues/18",
            }
        if path.startswith(
            f"/repos/{REPOSITORY}/commits/{HEAD_SHA}/check-runs?per_page=100&page="
        ):
            return self.check_runs
        if path == f"/repos/{REPOSITORY}/commits/{HEAD_SHA}/status":
            return self.status
        raise AssertionError(f"Unexpected API path: {path}")

    def get_paginated(self, path: str) -> list[dict[str, Any]]:
        if path in self.fail_paginated:
            raise WorkflowError("API list unavailable")
        if path.startswith(f"/repos/{REPOSITORY}/pulls/{PULL_NUMBER}/files?"):
            return self.get(path)
        if (
            path
            == f"/repos/{REPOSITORY}/issues/{PULL_NUMBER}/comments?per_page=100&page=1"
        ):
            return self.comments
        return []

    def create_comment(self, pull_number: int, body: str) -> dict[str, Any]:
        comment = {"pull_number": pull_number, "body": body}
        self.posted.append(comment)
        return comment


def workflow_event(**overrides: Any) -> dict[str, Any]:
    event = {
        "action": "completed",
        "repository": {"id": REPOSITORY_ID, "full_name": REPOSITORY},
        "workflow_run": {"id": RUN_ID, "run_attempt": RUN_ATTEMPT},
    }
    event.update(overrides)
    return event


def review_context(api: FakeGitHubAPI | None = None) -> dict[str, Any]:
    api = api or FakeGitHubAPI()
    return prepare_review(
        workflow_event(),
        api,
        "Check calendar and API behavior.",
        {"vamidojo"},
    )


def finding_result(line: int = 2) -> dict[str, Any]:
    return {
        "findings": [
            {
                "path": "backend/src/backend/application/bookings.py",
                "line": line,
                "condition": "When two guests request the same interval.",
                "impact": "The owner can receive two overlapping bookings.",
            },
        ],
        "missing_evidence": [],
    }


FIX_COMMENT_ID = 501
FIX_SOURCE_RUN_ID = 900
FIX_WORKFLOW_ID = 61
FIX_COMMENT_BODY = "/junie fix update the booking confirmation"


class FakeFixGitHubAPI:
    def __init__(self) -> None:
        now = datetime.now(timezone.utc)
        self.comment_created_at = (
            (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        )
        source_created_at = (
            (now - timedelta(seconds=30)).isoformat().replace("+00:00", "Z")
        )
        self.repository = {"id": REPOSITORY_ID, "full_name": REPOSITORY}
        self.issue_workflow = {
            "id": FIX_WORKFLOW_ID,
            "path": ".github/workflows/junie.yml",
        }
        self.fix_workflow = {"id": 71, "path": ".github/workflows/junie-pr-fix.yml"}
        self.run = {
            "id": FIX_SOURCE_RUN_ID,
            "run_attempt": 1,
            "workflow_id": FIX_WORKFLOW_ID,
            "event": "issue_comment",
            "status": "completed",
            "conclusion": "success",
            "head_branch": "main",
            "head_sha": HEAD_SHA,
            "actor": {"id": 201, "login": "vamidojo"},
            "triggering_actor": {"id": 201, "login": "vamidojo"},
            "repository": {"id": REPOSITORY_ID},
            "head_repository": {"id": REPOSITORY_ID},
            "created_at": source_created_at,
            "display_title": (
                f"Junie PR signal PR={PULL_NUMBER} COMMENT={FIX_COMMENT_ID} "
                "EVENT=issue_comment"
            ),
        }
        self.signal_event = {
            "action": "completed",
            "repository": {"id": REPOSITORY_ID, "full_name": REPOSITORY},
            "workflow_run": {"id": FIX_SOURCE_RUN_ID, "run_attempt": 1},
        }
        self.comment = {
            "id": FIX_COMMENT_ID,
            "body": FIX_COMMENT_BODY,
            "created_at": self.comment_created_at,
            "issue_url": f"https://api.github.com/repos/{REPOSITORY}/issues/{PULL_NUMBER}",
            "html_url": f"https://github.com/{REPOSITORY}/pull/{PULL_NUMBER}#issuecomment-{FIX_COMMENT_ID}",
            "user": {"id": 201, "login": "vamidojo", "type": "User"},
        }
        self.pull = {
            "number": PULL_NUMBER,
            "state": "open",
            "created_at": (now - timedelta(days=1)).isoformat().replace("+00:00", "Z"),
            "title": "Booking confirmation",
            "body": (f"## Исходное Issue\nhttps://github.com/{REPOSITORY}/issues/18\n"),
            "changed_files": 1,
            "base": {"ref": "main", "repo": {"id": REPOSITORY_ID}},
            "merge_commit_sha": "c" * 40,
            "head": {
                "sha": HEAD_SHA,
                "ref": "feature/confirmation",
                "repo": {"id": REPOSITORY_ID},
            },
        }
        self.inline = False
        self.source_issue = {
            "number": 18,
            "title": "Approved source issue",
            "body": "Confirmed.",
            "state": "open",
            "html_url": f"https://github.com/{REPOSITORY}/issues/18",
        }
        self.file = {
            "filename": "README.md",
            "status": "modified",
            "patch": "@@ -1,2 +1,2 @@\n existing\n-old text\n+new text",
        }
        self.current_content = "existing\nold text\n"
        self.fail_get: set[str] = set()
        self.comments: list[dict[str, Any]] = []
        self.workflow_runs: list[dict[str, Any]] = []
        self.job_reservations: dict[tuple[int, int], list[dict[str, Any]]] = {}
        self.posted: list[dict[str, Any]] = []

    def set_inline_comment(
        self, sha: str = HEAD_SHA, line: int = 2, side: str = "RIGHT"
    ) -> None:
        self.inline = True
        self.run["event"] = "pull_request_review_comment"
        self.run["display_title"] = (
            f"Junie PR signal PR={PULL_NUMBER} COMMENT={FIX_COMMENT_ID} "
            "EVENT=pull_request_review_comment"
        )
        self.comment.update(
            {
                "path": "README.md",
                "line": line,
                "side": side,
                "commit_id": sha,
                "diff_hunk": self.file["patch"],
                "in_reply_to_id": None,
                "pull_request_url": f"https://api.github.com/repos/{REPOSITORY}/pulls/{PULL_NUMBER}",
            }
        )

    def get(self, path: str) -> Any:
        if path in self.fail_get:
            raise WorkflowError("API read unavailable")
        if path == f"/repos/{REPOSITORY}":
            return self.repository
        if path == f"/repos/{REPOSITORY}/actions/runs/{FIX_SOURCE_RUN_ID}/attempts/1":
            return self.run
        if path in {
            f"/repos/{REPOSITORY}/actions/workflows/{FIX_WORKFLOW_ID}",
            f"/repos/{REPOSITORY}/actions/workflows/junie.yml",
        }:
            return self.issue_workflow
        if path == f"/repos/{REPOSITORY}/actions/workflows/junie-pr-fix.yml":
            return self.fix_workflow
        if path.startswith(
            f"/repos/{REPOSITORY}/actions/runs/{FIX_SOURCE_RUN_ID}/artifacts?"
        ):
            return {
                "total_count": 1,
                "artifacts": [
                    {
                        "id": 9001,
                        "name": "junie-pr-fix-signal",
                        "expired": False,
                        "size_in_bytes": 200,
                    },
                ],
            }
        if path == f"/repos/{REPOSITORY}/issues/comments/{FIX_COMMENT_ID}":
            return self.comment
        if path == f"/repos/{REPOSITORY}/pulls/comments/{FIX_COMMENT_ID}":
            return self.comment
        if path == f"/repos/{REPOSITORY}/pulls/{PULL_NUMBER}":
            return self.pull
        if path == f"/repos/{REPOSITORY}/issues/18":
            return self.source_issue
        if path.startswith(f"/repos/{REPOSITORY}/contents/README.md?"):
            return {
                "type": "file",
                "encoding": "base64",
                "content": base64.b64encode(self.current_content.encode()).decode(),
            }
        if f"/actions/workflows/{self.fix_workflow['id']}/runs?" in path:
            return {
                "total_count": len(self.workflow_runs),
                "workflow_runs": self.workflow_runs,
            }
        if "/actions/runs/" in path and "/jobs?" in path:
            for (run_id, attempt), jobs in self.job_reservations.items():
                if f"/actions/runs/{run_id}/attempts/{attempt}/jobs?" in path:
                    return {"total_count": len(jobs), "jobs": jobs}
            return {"total_count": 0, "jobs": []}
        raise AssertionError(f"Unexpected fix API path: {path}")

    def get_paginated(self, path: str) -> list[dict[str, Any]]:
        if path.startswith(f"/repos/{REPOSITORY}/pulls/{PULL_NUMBER}/files?"):
            return [self.file]
        if (
            path
            == f"/repos/{REPOSITORY}/issues/{PULL_NUMBER}/comments?per_page=100&page=1"
        ):
            return self.comments
        return []

    def create_comment(self, pull_number: int, body: str) -> dict[str, Any]:
        result = {"pull_number": pull_number, "body": body}
        self.posted.append(result)
        return result

    def signal_payload(self) -> dict[str, Any]:
        if self.inline:
            return {
                "pull_request": {"number": PULL_NUMBER},
                "comment": self.comment,
            }
        return {
            "issue": {"number": PULL_NUMBER, "pull_request": {"url": "present"}},
            "comment": self.comment,
        }


def prepared_fix_context(
    api: FakeFixGitHubAPI | None = None,
) -> tuple[FakeFixGitHubAPI, dict[str, Any]]:
    api = api or FakeFixGitHubAPI()
    signal = build_fix_signal(
        "pull_request_review_comment" if api.inline else "issue_comment",
        api.signal_payload(),
    )
    context = prepare_fix_context(
        api.signal_event,
        signal,
        api,
        {"vamidojo"},
    )
    return api, context


class SourceRunFilteringTests(unittest.TestCase):
    def setUp(self) -> None:
        self.api = FakeGitHubAPI()

    def prepare(self, api: FakeGitHubAPI | None = None) -> dict[str, Any]:
        return prepare_review(
            workflow_event(), api or self.api, "Review rules", {"vamidojo"}
        )

    def test_trusted_same_repository_pr_is_prepared_with_review_context(self) -> None:
        context = self.prepare()

        self.assertEqual(PULL_NUMBER, context["pull_number"])
        self.assertEqual(HEAD_SHA, context["head_sha"])
        self.assertEqual("Review rules", context["review_guidelines"])
        self.assertIn("new = True", context["files"][0]["current_source"])
        self.assertEqual([], context["evidence_gaps"])

    def test_explicitly_trusted_bot_author_is_not_rejected_by_account_type(
        self,
    ) -> None:
        self.api.pull["user"] = {"id": 303, "login": "release-bot", "type": "Bot"}

        context = prepare_review(
            workflow_event(), self.api, "Review rules", {"release-bot"}
        )

        self.assertEqual("release-bot", context["author"]["login"])

    def test_trusted_author_can_be_configured_by_stable_user_id(self) -> None:
        self.api.pull["user"] = {"id": 303, "login": "renamed-bot", "type": "Bot"}
        context = prepare_review(workflow_event(), self.api, "Review rules", {"id:303"})

        self.assertEqual(303, context["author"]["id"])

    def test_untrusted_author_is_skipped(self) -> None:
        self.api.pull["user"] = {"id": 404, "login": "stranger", "type": "User"}

        with self.assertRaises(SkipReview):
            self.prepare()

    def test_fork_pr_is_skipped(self) -> None:
        self.api.pull["head"]["repo"] = {"id": 999}
        self.api.run["head_repository"] = {"id": 999}

        with self.assertRaises(SkipReview):
            self.prepare()

    def test_non_pull_request_source_workflow_is_skipped(self) -> None:
        self.api.run["event"] = "push"

        with self.assertRaises(SkipReview):
            self.prepare()

    def test_unexpected_workflow_identity_is_skipped(self) -> None:
        self.api.run["workflow_id"] = WORKFLOW_ID + 1

        with self.assertRaises(SkipReview):
            self.prepare()

    def test_repository_identity_mismatch_is_skipped(self) -> None:
        event = workflow_event(repository={"id": 808, "full_name": REPOSITORY})

        with self.assertRaises(SkipReview):
            prepare_review(event, self.api, "Review rules", {"vamidojo"})

    def test_ambiguous_pull_request_association_is_skipped(self) -> None:
        self.api.run["pull_requests"].append(
            {"number": PULL_NUMBER + 1, "head": {"sha": HEAD_SHA}}
        )

        with self.assertRaises(SkipReview):
            self.prepare()

    def test_source_sha_mismatch_is_skipped(self) -> None:
        self.api.run["pull_requests"][0]["head"]["sha"] = OTHER_SHA

        with self.assertRaises(SkipReview):
            self.prepare()

    def test_closed_pr_and_wrong_base_branch_are_skipped(self) -> None:
        for field, value in (("state", "closed"),):
            with self.subTest(field=field):
                self.api.pull[field] = value
                with self.assertRaises(SkipReview):
                    self.prepare()
                self.api.pull[field] = "open"
        self.api.pull["base"]["ref"] = "release"

        with self.assertRaises(SkipReview):
            self.prepare()

    def test_head_change_after_preparation_is_rejected(self) -> None:
        context = self.prepare()
        self.api.pull["head"]["sha"] = OTHER_SHA
        self.api.run["pull_requests"][0]["head"]["sha"] = OTHER_SHA

        with self.assertRaises(SkipReview):
            verify_review_current(context, self.api, {"vamidojo"})

    def test_pending_checks_and_missing_approval_link_are_recorded(self) -> None:
        self.api.check_runs["check_runs"][0]["status"] = "in_progress"
        self.api.pull["body"] = "No approval evidence was included."

        context = self.prepare()

        self.assertTrue(
            any("still running" in item for item in context["evidence_gaps"])
        )
        self.assertTrue(
            any("human-approval link" in item for item in context["evidence_gaps"])
        )

    def test_unavailable_checks_and_pending_combined_status_are_recorded(self) -> None:
        self.api.fail_get.add(
            f"/repos/{REPOSITORY}/commits/{HEAD_SHA}/check-runs?per_page=100&page=1"
        )
        self.api.status = {"state": "pending", "statuses": []}

        context = self.prepare()

        self.assertTrue(
            any(
                "check-run results" in item.casefold()
                for item in context["evidence_gaps"]
            )
        )
        self.assertTrue(
            any("combined commit status" in item for item in context["evidence_gaps"])
        )

    def test_unavailable_related_issue_is_recorded_as_missing_evidence(self) -> None:
        self.api.fail_get.add(f"/repos/{REPOSITORY}/issues/18")

        context = self.prepare()

        self.assertTrue(any("Issue #18" in item for item in context["evidence_gaps"]))


class ReviewResultValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.context = review_context()

    def test_review_findings_must_point_to_diff_hunks(self) -> None:
        validated = _validate_review_result(finding_result(2), self.context)

        self.assertEqual(2, validated["findings"][0]["line"])
        with self.assertRaises(WorkflowError):
            _validate_review_result(finding_result(3), self.context)

    def test_findings_for_unmodified_paths_are_rejected(self) -> None:
        result = finding_result()
        result["findings"][0]["path"] = "README.md"

        with self.assertRaises(WorkflowError):
            _validate_review_result(result, self.context)

    def test_invalid_result_shape_and_malformed_json_are_not_accepted(self) -> None:
        with self.assertRaises(WorkflowError):
            _validate_review_result({"findings": []}, self.context)
        with self.assertRaises(json.JSONDecodeError):
            json.loads("{not valid json")

    def test_empty_findings_are_a_valid_explicit_no_defects_result(self) -> None:
        result = _validate_review_result(
            {"findings": [], "missing_evidence": []}, self.context
        )

        self.assertEqual([], result["findings"])

    def test_unified_diff_hunks_produce_new_file_line_ranges(self) -> None:
        patch = "@@ -3,2 +3,3 @@\n context\n-old\n+added\n+added again"

        self.assertEqual([[3, 5]], _changed_line_ranges(patch))


class PublicationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.api = FakeGitHubAPI()
        self.context = review_context(self.api)
        self.temp_dir = tempfile.TemporaryDirectory()
        self.context_path = Path(self.temp_dir.name) / "context.json"
        self.result_path = Path(self.temp_dir.name) / "result.json"
        self.context_path.write_text(json.dumps(self.context), encoding="utf-8")
        self.result_path.write_text(json.dumps(finding_result()), encoding="utf-8")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_comment_contains_sha_line_conditions_and_impact(self) -> None:
        publish_result(self.context_path, self.result_path, self.api, {"vamidojo"})

        self.assertEqual(1, len(self.api.posted))
        body = self.api.posted[0]["body"]
        self.assertIn(HEAD_SHA, body)
        self.assertIn("bookings.py:2", body)
        self.assertIn("When two guests request", body)
        self.assertIn("owner can receive two", body)

    def test_stale_head_is_not_published(self) -> None:
        self.api.pull["head"]["sha"] = OTHER_SHA
        self.api.run["pull_requests"][0]["head"]["sha"] = OTHER_SHA

        with self.assertRaises(SkipReview):
            publish_result(self.context_path, self.result_path, self.api, {"vamidojo"})
        self.assertEqual([], self.api.posted)

    def test_same_run_comment_from_github_actions_is_not_duplicated(self) -> None:
        marker = (
            f"<!-- junie-pr-review:run={RUN_ID};attempt={RUN_ATTEMPT};"
            f"pr={PULL_NUMBER};sha={HEAD_SHA} -->"
        )
        self.api.comments.append(
            {"body": marker, "user": {"login": "github-actions[bot]"}}
        )

        published = publish_result(
            self.context_path, self.result_path, self.api, {"vamidojo"}
        )

        self.assertFalse(published)
        self.assertEqual([], self.api.posted)

    def test_human_comment_cannot_suppress_publication(self) -> None:
        marker = (
            f"<!-- junie-pr-review:run={RUN_ID};attempt={RUN_ATTEMPT};"
            f"pr={PULL_NUMBER};sha={HEAD_SHA} -->"
        )
        self.api.comments.append({"body": marker, "user": {"login": "vamidojo"}})

        published = publish_result(
            self.context_path, self.result_path, self.api, {"vamidojo"}
        )

        self.assertTrue(published)
        self.assertEqual(1, len(self.api.posted))


class IsolatedAgentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.context = review_context()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.context_path = self.root / "context.json"
        self.result_path = self.root / "result.json"
        self.workspace = self.root / "review-workspace"
        self.context_path.write_text(json.dumps(self.context), encoding="utf-8")

    def tearDown(self) -> None:
        if self.workspace.exists():
            self.workspace.chmod(0o700)
            for path in self.workspace.iterdir():
                path.chmod(0o600)
        self.temp_dir.cleanup()

    def test_agent_has_no_github_tokens_or_pr_checkout(self) -> None:
        response = json.dumps(
            {"findings": [], "missing_evidence": []}, separators=(",", ":")
        )
        calls: list[dict[str, Any]] = []

        def fake_run(command: list[str], **kwargs: Any) -> SimpleNamespace:
            calls.append({"command": command, **kwargs})
            if command[-1] == "--version":
                return SimpleNamespace(
                    returncode=0,
                    stdout=f"Junie version: {JUNIE_VERSION} ({JUNIE_BUILD})",
                )
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps({"result": response}),
            )

        with (
            patch.dict(
                os.environ,
                {
                    "JUNIE_API_KEY": "model-key",
                    "JUNIE_CLI_VERSION": JUNIE_VERSION,
                    "JUNIE_CLI_BUILD": JUNIE_BUILD,
                    "JUNIE_MODEL": DEFAULT_MODEL,
                },
                clear=True,
            ),
            patch("scripts.junie_pr_workflow.subprocess.run", side_effect=fake_run),
            patch(
                "scripts.junie_pr_workflow._install_readonly_action_policy"
            ) as readonly_policy,
            patch(
                "scripts.junie_pr_workflow.__file__",
                str(self.root / "junie-review-input/junie_pr_workflow.py"),
            ),
        ):
            run_agent(
                self.context_path,
                self.result_path,
                self.workspace,
                FakeGitHubAPI(),
                {"vamidojo"},
            )

        self.assertEqual([], json.loads(self.result_path.read_text())["findings"])
        agent_call = calls[1]
        self.assertNotIn("GH_TOKEN", agent_call["env"])
        self.assertNotIn("GITHUB_TOKEN", agent_call["env"])
        self.assertNotIn("ACTIONS_RUNTIME_TOKEN", agent_call["env"])
        self.assertNotIn("JUNIE_API_KEY", agent_call["env"])
        self.assertNotIn("GITHUB_WORKSPACE", agent_call["env"])
        self.assertEqual(self.workspace.resolve(), agent_call["cwd"])
        self.assertFalse((self.workspace / ".git").exists())
        self.assertEqual(
            0o400, (self.workspace / "review-context.json").stat().st_mode & 0o777
        )
        self.assertEqual(0o500, self.workspace.stat().st_mode & 0o777)
        self.assertNotIn("--trust-project", agent_call["command"])
        self.assertEqual(
            "false",
            agent_call["command"][
                agent_call["command"].index("--mcp-default-locations") + 1
            ],
        )
        readonly_policy.assert_called_once()

    def test_agent_refuses_github_credentials_in_its_environment(self) -> None:
        with patch.dict(
            os.environ,
            {"GH_TOKEN": "read-token", "JUNIE_API_KEY": "model-key"},
            clear=True,
        ):
            with self.assertRaises(WorkflowError):
                run_agent(
                    self.context_path,
                    self.result_path,
                    self.workspace,
                    FakeGitHubAPI(),
                    {"vamidojo"},
                )

    def test_stale_sha_fails_preflight_before_running_the_agent(self) -> None:
        calls: list[list[str]] = []

        def fake_run(command: list[str], **kwargs: Any) -> SimpleNamespace:
            calls.append(command)
            return SimpleNamespace(
                returncode=0,
                stdout=f"Junie version: {JUNIE_VERSION} ({JUNIE_BUILD})",
            )

        api = FakeGitHubAPI()
        api.pull["head"]["sha"] = OTHER_SHA
        api.run["pull_requests"][0]["head"]["sha"] = OTHER_SHA
        with (
            patch.dict(
                os.environ,
                {
                    "JUNIE_API_KEY": "model-key",
                    "JUNIE_CLI_VERSION": JUNIE_VERSION,
                    "JUNIE_CLI_BUILD": JUNIE_BUILD,
                    "JUNIE_MODEL": DEFAULT_MODEL,
                },
                clear=True,
            ),
            patch("scripts.junie_pr_workflow.subprocess.run", side_effect=fake_run),
        ):
            with self.assertRaises(SkipReview):
                run_agent(
                    self.context_path,
                    self.result_path,
                    self.workspace,
                    api,
                    {"vamidojo"},
                )

        self.assertEqual([["junie", "--version"]], calls)


class TrustedAuthorConfigurationTests(unittest.TestCase):
    def test_trusted_author_names_and_ids_are_normalized(self) -> None:
        self.assertEqual(
            {"vamidojo", "id:42", "release-bot"},
            parse_trusted_authors("Vamidojo, id:42, release-bot"),
        )


class WorkflowDefinitionTests(unittest.TestCase):
    def test_signal_workflow_has_only_the_three_requested_pr_triggers(self) -> None:
        workflow = (ROOT / ".github/workflows/junie-review.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("types: [opened, synchronize, reopened]", workflow)
        self.assertIn("permissions: {}", workflow)
        self.assertNotIn("secrets.", workflow)

    def test_privileged_workflow_uses_workflow_run_and_splits_agent_permissions(
        self,
    ) -> None:
        workflow = (ROOT / ".github/workflows/junie-review-run.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("workflow_run:", workflow)
        self.assertIn("types: [completed]", workflow)
        self.assertIn("permissions: {}", workflow)
        self.assertIn("pull-requests: write", workflow)
        self.assertIn("JUNIE_REVIEW_TRUSTED_AUTHORS", workflow)
        agent_job = workflow.split("\n  review:\n", 1)[1].split("\n  publish:\n", 1)[0]
        self.assertNotIn("GITHUB_TOKEN", agent_job)
        self.assertNotIn("actions/checkout", agent_job)

    def test_anonymous_preflight_does_not_send_an_authorization_header(self) -> None:
        request_headers: dict[str, str] = {}

        class FakeResponse:
            status = 200
            headers: dict[str, str] = {}

            def __enter__(self) -> "FakeResponse":
                return self

            def __exit__(self, *args: Any) -> None:
                return None

            def read(self) -> bytes:
                return b"{}"

        def fake_urlopen(request: Any, timeout: int) -> FakeResponse:
            request_headers.update(
                {key.casefold(): value for key, value in request.header_items()}
            )
            return FakeResponse()

        with patch("scripts.junie_pr_workflow.urlopen", side_effect=fake_urlopen):
            GitHubAPI("").get(f"/repos/{REPOSITORY}")

        self.assertNotIn("authorization", request_headers)

    def test_interactive_fix_router_and_privileged_workflow_keep_write_secrets_separate(
        self,
    ) -> None:
        issue_workflow = (ROOT / ".github/workflows/junie.yml").read_text(
            encoding="utf-8"
        )
        fix_workflow = (ROOT / ".github/workflows/junie-pr-fix.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("pull_request_review_comment:", issue_workflow)
        self.assertIn("issue_comment:", issue_workflow)
        signal_job = issue_workflow.split("\n  pr-fix-signal:\n", 1)[1]
        self.assertIn(
            "github.event_name == 'pull_request_review_comment'", signal_job
        )
        self.assertIn(
            "github.event_name == 'issue_comment' && github.event.issue.pull_request",
            signal_job,
        )
        self.assertIn("workflow_run:", fix_workflow)
        self.assertIn("Record PR fix reservation", fix_workflow)
        self.assertIn("cancel-in-progress: false", fix_workflow)
        self.assertNotIn("\n  admit:", fix_workflow)
        fix_job = fix_workflow.split("\n  analyze:\n", 1)[1].split("\n  apply:\n", 1)[0]
        self.assertIn("concurrency:", fix_job)
        self.assertIn("reserve-fix", fix_job)
        self.assertIn("run-fix", fix_job)
        self.assertIn("github.run_attempt", fix_job)
        self.assertIn("run_attempt: ${{ steps.budget.outputs.run_attempt }}", fix_job)
        self.assertIn(
            "name: junie-pr-fix-result-${{ needs.analyze.outputs.run_attempt }}",
            fix_workflow,
        )
        self.assertIn(
            "name: junie-pr-fix-status-${{ needs.analyze.outputs.run_attempt }}",
            fix_workflow,
        )
        self.assertNotIn("contents: write", fix_workflow)
        self.assertNotIn("actions: write", fix_workflow)
        self.assertEqual(
            2,
            fix_workflow.count("ref: ${{ needs.validate.outputs.head_sha }}"),
        )
        self.assertEqual(1, fix_workflow.count("secrets.AGENT_GITHUB_TOKEN"))
        model_step = fix_job.split("- name: Generate a constrained patch\n", 1)[
            1
        ].split("\n      - name:", 1)[0]
        self.assertNotIn("GH_TOKEN:", model_step)
        self.assertNotIn("GITHUB_TOKEN", model_step)
        self.assertNotIn("AGENT_GITHUB_TOKEN", model_step)
        self.assertIn("junie-pr-fix-status-${{ github.run_attempt }}", fix_job)
        self.assertIn("if: steps.budget.outputs.eligible == 'true'", model_step)

    def test_fix_status_links_to_the_exact_run_attempt_and_records_sha(self) -> None:
        api, context = prepared_fix_context()

        published = report_fix_status(context, api, "timeout", 912, 2)

        self.assertTrue(published)
        body = api.posted[0]["body"]
        self.assertIn(context["head_sha"], body)
        self.assertIn(f"/actions/runs/912/attempts/2", body)
        self.assertIn("run=912;attempt=2;", body)

    def test_browser_workflow_checks_exact_head_and_always_uploads_evidence(
        self,
    ) -> None:
        workflow = (ROOT / ".github/workflows/pr-browser-check.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("ref: ${{ github.event.pull_request.head.sha }}", workflow)
        self.assertIn("persist-credentials: false", workflow)
        self.assertIn("git rev-parse HEAD", workflow)
        self.assertIn(
            "npm run test:e2e --prefix frontend -- --trace on --reporter=html", workflow
        )
        self.assertIn("if: always()", workflow)
        self.assertIn("frontend/playwright-report/", workflow)
        self.assertIn("frontend/test-results/", workflow)
        self.assertIn("expected_head_sha", workflow)
        self.assertIn("actual_head_sha", workflow)
        self.assertNotIn("secrets.", workflow)
        self.assertNotIn("actions/cache", workflow)


class CommentRenderingTests(unittest.TestCase):
    def test_empty_findings_are_reported_as_no_confirmed_defects(self) -> None:
        context = review_context()

        comment = _render_comment(context, {"findings": [], "missing_evidence": []})

        self.assertIn("Подтверждённых дефектов", comment)
        self.assertIn(HEAD_SHA, comment)

    def test_pr_text_is_escaped_before_it_is_published(self) -> None:
        context = review_context()
        result = {
            "findings": [
                {
                    "path": "backend/src/example.py",
                    "line": 2,
                    "condition": "[open this](https://example.invalid)",
                    "impact": "<img src=x>",
                },
            ],
            "missing_evidence": [],
        }

        comment = _render_comment(context, result)

        self.assertNotIn("[open this](https://example.invalid)", comment)
        self.assertNotIn("<img", comment)


class PRFixRequestTests(unittest.TestCase):
    def test_builds_signal_for_pr_issue_comment_and_inline_comment(self) -> None:
        api = FakeFixGitHubAPI()

        common_signal = build_fix_signal("issue_comment", api.signal_payload())
        self.assertEqual(PULL_NUMBER, common_signal["pull_number"])
        self.assertEqual(FIX_COMMENT_ID, common_signal["comment_id"])
        self.assertEqual(api.comment_created_at, common_signal["comment_created_at"])

        api.set_inline_comment()
        inline_signal = build_fix_signal(
            "pull_request_review_comment", api.signal_payload()
        )
        self.assertEqual("pull_request_review_comment", inline_signal["event_name"])

    def test_issue_comment_on_regular_issue_is_not_a_pr_fix_signal(self) -> None:
        event = {
            "issue": {"number": 18},
            "comment": {"id": 19, "body": FIX_COMMENT_BODY},
        }

        with self.assertRaises(SkipReview):
            build_fix_signal("issue_comment", event)

    def test_source_issue_is_taken_from_template_or_closing_reference(self) -> None:
        self.assertEqual(
            18,
            _source_issue_number(
                f"## Исходное Issue\nhttps://github.com/{REPOSITORY}/issues/18\n"
            ),
        )
        self.assertEqual(19, _source_issue_number("Closes #19"))
        self.assertIsNone(_source_issue_number("No source Issue"))

    def test_common_comment_is_rechecked_and_prepared_as_data(self) -> None:
        api, context = prepared_fix_context()

        self.assertEqual(
            FIX_COMMENT_BODY.removeprefix("/junie fix "), context["instruction"]
        )
        self.assertEqual(18, context["source_issue_number"])
        self.assertEqual(HEAD_SHA, context["head_sha"])
        self.assertEqual("README.md", context["files"][0]["path"])
        self.assertEqual("existing\nold text\n", context["files"][0]["current_content"])
        verify_fix_context_current(context, api, {"vamidojo"})

    def test_inline_comment_is_bound_to_current_sha_path_side_and_diff_line(
        self,
    ) -> None:
        api = FakeFixGitHubAPI()
        api.set_inline_comment()
        api.run["head_branch"] = api.pull["head"]["ref"]
        api.run["head_sha"] = api.pull["head"]["sha"]
        _, context = prepared_fix_context(api)

        self.assertEqual(
            {
                "path": "README.md",
                "line": 2,
                "side": "RIGHT",
                "commit_id": HEAD_SHA,
                "diff_hunk": api.file["patch"],
            },
            context["inline"],
        )

    def test_inline_signal_accepts_pr_merge_ref_and_merge_sha(self) -> None:
        api = FakeFixGitHubAPI()
        api.set_inline_comment()
        api.run["head_branch"] = f"{PULL_NUMBER}/merge"
        api.run["head_sha"] = api.pull["merge_commit_sha"]

        _, context = prepared_fix_context(api)

        self.assertEqual(HEAD_SHA, context["head_sha"])

    def test_inline_signal_rejects_mismatched_ref_sha_and_actor(self) -> None:
        for field, value in (
            ("head_branch", "unrelated-branch"),
            ("head_sha", "d" * 40),
            ("triggering_actor", {"id": 404, "login": "stranger"}),
        ):
            with self.subTest(field=field):
                api = FakeFixGitHubAPI()
                api.set_inline_comment()
                api.run["head_branch"] = api.pull["head"]["ref"]
                api.run["head_sha"] = api.pull["head"]["sha"]
                api.run[field] = value

                with self.assertRaises(SkipReview):
                    prepared_fix_context(api)

    def test_signal_comment_id_hash_author_and_timestamp_are_verified(self) -> None:
        api = FakeFixGitHubAPI()
        signal = build_fix_signal("issue_comment", api.signal_payload())
        signal["comment_id"] = FIX_COMMENT_ID + 1
        with self.assertRaises(SkipReview):
            prepare_fix_context(api.signal_event, signal, api, {"vamidojo"})

        api = FakeFixGitHubAPI()
        signal = build_fix_signal("issue_comment", api.signal_payload())
        signal["comment_sha256"] = "0" * 64
        with self.assertRaises(SkipReview):
            prepare_fix_context(api.signal_event, signal, api, {"vamidojo"})

        api = FakeFixGitHubAPI()
        api.comment["user"] = {"id": 303, "login": "renovate[bot]", "type": "Bot"}
        signal = build_fix_signal("issue_comment", api.signal_payload())
        with self.assertRaises(SkipReview):
            prepare_fix_context(
                api.signal_event, signal, api, {"vamidojo", "renovate[bot]"}
            )

    def test_untrusted_human_author_is_rejected(self) -> None:
        api = FakeFixGitHubAPI()
        api.comment["user"] = {"id": 404, "login": "stranger", "type": "User"}
        signal = build_fix_signal("issue_comment", api.signal_payload())

        with self.assertRaises(SkipReview):
            prepare_fix_context(api.signal_event, signal, api, {"vamidojo"})

    def test_edited_comment_and_closed_or_fork_pr_are_rejected_after_acceptance(
        self,
    ) -> None:
        api, context = prepared_fix_context()
        api.comment["body"] += " edited"
        with self.assertRaises(SkipReview):
            verify_fix_context_current(context, api, {"vamidojo"})

        for field, value in (("state", "closed"),):
            api = FakeFixGitHubAPI()
            api.pull[field] = value
            signal = build_fix_signal("issue_comment", api.signal_payload())
            with self.assertRaises(SkipReview):
                prepare_fix_context(api.signal_event, signal, api, {"vamidojo"})

        api = FakeFixGitHubAPI()
        api.pull["head"]["repo"] = {"id": REPOSITORY_ID + 1}
        signal = build_fix_signal("issue_comment", api.signal_payload())
        with self.assertRaises(SkipReview):
            prepare_fix_context(api.signal_event, signal, api, {"vamidojo"})

    def test_stale_inline_sha_position_and_delayed_signal_are_rejected(self) -> None:
        api = FakeFixGitHubAPI()
        api.set_inline_comment(sha=OTHER_SHA)
        signal = build_fix_signal("pull_request_review_comment", api.signal_payload())
        with self.assertRaises(SkipReview):
            prepare_fix_context(api.signal_event, signal, api, {"vamidojo"})

        api = FakeFixGitHubAPI()
        api.set_inline_comment(line=99)
        signal = build_fix_signal("pull_request_review_comment", api.signal_payload())
        with self.assertRaises(SkipReview):
            prepare_fix_context(api.signal_event, signal, api, {"vamidojo"})

        api = FakeFixGitHubAPI()
        api.run["created_at"] = (
            (datetime.now(timezone.utc) + timedelta(minutes=20))
            .isoformat()
            .replace("+00:00", "Z")
        )
        signal = build_fix_signal("issue_comment", api.signal_payload())
        with self.assertRaises(SkipReview):
            prepare_fix_context(api.signal_event, signal, api, {"vamidojo"})

    def test_source_signal_must_come_from_the_trusted_default_branch(self) -> None:
        api = FakeFixGitHubAPI()
        api.run["head_branch"] = "untrusted-branch"
        signal = build_fix_signal("issue_comment", api.signal_payload())

        with self.assertRaises(SkipReview):
            prepare_fix_context(api.signal_event, signal, api, {"vamidojo"})

    def test_line_ranges_validate_both_sides_of_a_hunk(self) -> None:
        patch = "@@ -3,2 +3,3 @@\n context\n-old\n+new\n+extra"

        self.assertEqual([[3, 5]], _changed_line_ranges_for_side(patch, "RIGHT"))
        self.assertEqual([[3, 4]], _changed_line_ranges_for_side(patch, "LEFT"))


class PRFixBudgetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.api, self.context = prepared_fix_context()

    def add_reservation(
        self,
        run_id: int,
        source_run_id: int,
        source_attempt: int = 1,
        attempt: int = 1,
        comment_id: int = FIX_COMMENT_ID,
        event_name: str = "issue_comment",
    ) -> None:
        signal_title = (
            f"Junie PR signal PR={PULL_NUMBER} COMMENT={comment_id} EVENT={event_name}"
        )
        run_name = (
            f"Junie PR fix | {signal_title} | source_run={source_run_id} "
            f"source_attempt={source_attempt}"
        )
        self.api.workflow_runs.append(
            {
                "id": run_id,
                "run_attempt": attempt,
                "created_at": datetime.now(timezone.utc)
                .isoformat()
                .replace("+00:00", "Z"),
                "display_title": run_name,
            }
        )
        for run_attempt in range(1, attempt + 1):
            self.api.job_reservations[(run_id, run_attempt)] = [
                {
                    "name": f"Run PR fix #{PULL_NUMBER} comment {comment_id}",
                    "steps": [
                        {
                            "name": "Record PR fix reservation",
                            "started_at": "2026-12-20T12:00:00Z",
                        },
                    ],
                },
            ]

    def test_counts_only_workflow_attempts_with_a_started_reservation_step(
        self,
    ) -> None:
        self.add_reservation(601, 1001)
        self.add_reservation(602, 1002)
        self.api.job_reservations[(602, 1)][0]["steps"][0]["conclusion"] = "cancelled"
        self.api.job_reservations[(603, 1)] = [
            {
                "name": f"Run PR fix #{PULL_NUMBER} comment {FIX_COMMENT_ID}",
                "steps": [{"name": "Record PR fix reservation", "started_at": None}],
            },
        ]
        self.api.workflow_runs.append(
            {
                "id": 603,
                "run_attempt": 1,
                "created_at": datetime.now(timezone.utc)
                .isoformat()
                .replace("+00:00", "Z"),
                "display_title": (
                    f"Junie PR fix | Junie PR signal PR={PULL_NUMBER} COMMENT={FIX_COMMENT_ID} "
                    "EVENT=issue_comment | source_run=1003 source_attempt=1"
                ),
            }
        )

        count, duplicate = count_fix_reservations(self.context, self.api, 700, 1)

        self.assertEqual(2, count)
        self.assertFalse(duplicate)

    def test_duplicate_delivery_is_deduplicated_but_explicit_rerun_counts(self) -> None:
        self.add_reservation(601, FIX_SOURCE_RUN_ID)
        count, duplicate = count_fix_reservations(self.context, self.api, 700, 1)
        self.assertEqual(1, count)
        self.assertTrue(duplicate)

        rerun_api, rerun_context = prepared_fix_context()
        history = PRFixBudgetTests()
        history.api = rerun_api
        history.context = rerun_context
        history.add_reservation(700, FIX_SOURCE_RUN_ID, attempt=2)
        count, duplicate = count_fix_reservations(rerun_context, rerun_api, 700, 2)
        self.assertEqual(1, count)
        self.assertFalse(duplicate)

    def test_fourth_allowed_attempt_is_refused_without_model_admission(self) -> None:
        self.add_reservation(601, 1001)
        self.add_reservation(602, 1002)
        self.add_reservation(603, 1003)

        decision = reserve_fix_request(self.context, self.api, {"vamidojo"}, 700, 1)

        self.assertFalse(decision["eligible"])
        self.assertEqual("limit_exhausted", decision["status"])

    def test_common_and_inline_comments_share_the_same_budget(self) -> None:
        inline_api = FakeFixGitHubAPI()
        inline_api.set_inline_comment()
        inline_api.run["head_branch"] = inline_api.pull["head"]["ref"]
        inline_api.run["head_sha"] = inline_api.pull["head"]["sha"]
        _, inline_context = prepared_fix_context(inline_api)

        self.add_reservation(601, 1001, comment_id=501)
        self.add_reservation(
            602,
            1002,
            comment_id=502,
            event_name="pull_request_review_comment",
        )
        count, duplicate = count_fix_reservations(inline_context, self.api, 700, 1)

        self.assertEqual(2, count)
        self.assertFalse(duplicate)

    def test_cancelled_and_rerun_attempts_share_the_pr_budget(self) -> None:
        self.add_reservation(700, FIX_SOURCE_RUN_ID, attempt=3)
        for attempt, conclusion in enumerate(
            ("cancelled", "timed_out", "failure"), start=1
        ):
            self.api.job_reservations[(700, attempt)][0]["conclusion"] = conclusion
            self.api.job_reservations[(700, attempt)][0]["steps"][0]["conclusion"] = (
                conclusion
            )

        count, duplicate = count_fix_reservations(self.context, self.api, 700, 4)
        decision = reserve_fix_request(self.context, self.api, {"vamidojo"}, 700, 4)

        self.assertEqual(3, count)
        self.assertFalse(duplicate)
        self.assertFalse(decision["eligible"])
        self.assertEqual("limit_exhausted", decision["status"])

    def test_unavailable_history_and_expired_retention_fail_closed(self) -> None:
        self.api.fail_get.add(
            f"/repos/{REPOSITORY}/actions/workflows/{self.api.fix_workflow['id']}/runs?per_page=100&page=1"
        )
        with self.assertRaises(WorkflowError):
            count_fix_reservations(self.context, self.api, 700, 1)

        expired_context = dict(self.context)
        expired_context["created_at"] = (
            (
                datetime.now(timezone.utc)
                - timedelta(days=FIX_HISTORY_RETENTION_DAYS + 1)
            )
            .isoformat()
            .replace("+00:00", "Z")
        )
        with self.assertRaises(WorkflowError):
            count_fix_reservations(expired_context, FakeFixGitHubAPI(), 700, 1)

    def test_failure_statuses_are_mapped_without_reporting_duplicates(self) -> None:
        self.assertEqual(
            "timeout", _fix_failure_status("admitted", "cancelled", "skipped", "infra")
        )
        self.assertEqual(
            "agent_failed",
            _fix_failure_status("admitted", "failure", "skipped", "agent_failed"),
        )
        self.assertEqual(
            "infra", _fix_failure_status("admitted", "failure", "skipped", "infra")
        )
        self.assertEqual(
            "limit_exhausted",
            _fix_failure_status("limit_exhausted", "skipped", "skipped", "infra"),
        )
        self.assertIsNone(
            _fix_failure_status("duplicate_delivery", "skipped", "skipped", "infra")
        )


class PRFixPatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.api, self.context = prepared_fix_context()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp_dir.name) / "target"
        self.repo.mkdir()
        (self.repo / "README.md").write_text(self.api.current_content, encoding="utf-8")
        self.git(["init", "-q", "-b", "feature/confirmation"])
        self.git(["config", "user.name", "Test Owner"])
        self.git(["config", "user.email", "owner@example.invalid"])
        self.git(["add", "README.md"])
        self.git(["commit", "-qm", "test: create target branch"])
        self.head_sha = self.git(["rev-parse", "HEAD"])
        self.context["head_sha"] = self.head_sha
        self.api.pull["head"]["sha"] = self.head_sha
        self.context_path = Path(self.temp_dir.name) / "context.json"
        self.result_path = Path(self.temp_dir.name) / "result.json"
        self.context_path.write_text(json.dumps(self.context), encoding="utf-8")
        self.result_path.write_text(
            json.dumps(
                {"changes": [{"path": "README.md", "content": "existing\nnew text\n"}]}
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def git(self, arguments: list[str]) -> str:
        process = subprocess.run(
            ["git", "-C", str(self.repo), *arguments],
            capture_output=True,
            text=True,
            check=False,
        )
        if process.returncode != 0:
            raise AssertionError(process.stderr)
        return process.stdout.strip()

    def test_fix_result_only_allows_existing_changed_unprotected_files(self) -> None:
        result = _validate_fix_result(
            {"changes": [{"path": "README.md", "content": "new text\n"}]},
            self.context,
        )
        self.assertEqual("README.md", result["changes"][0]["path"])
        with self.assertRaises(WorkflowError):
            _validate_fix_result(
                {"changes": [{"path": "../README.md", "content": "new\n"}]},
                self.context,
            )
        with self.assertRaises(WorkflowError):
            _validate_fix_result({"changes": []}, self.context)

    def test_patch_is_applied_as_one_conventional_commit_with_issue_number(
        self,
    ) -> None:
        new_sha = apply_fix_patch(
            self.context_path,
            self.result_path,
            self.repo,
            self.api,
            {"vamidojo"},
        )

        self.assertEqual(self.head_sha, self.git(["rev-parse", "HEAD^"]))
        self.assertIn(
            "fix: apply requested PR change (#18)",
            self.git(["log", "-1", "--pretty=%s"]),
        )
        self.assertIn(
            "Co-authored-by: Junie <junie@jetbrains.com>",
            self.git(["log", "-1", "--pretty=%B"]),
        )
        self.assertEqual("existing\nnew text\n", (self.repo / "README.md").read_text())
        self.assertEqual("", self.git(["status", "--porcelain"]))
        self.assertRegex(new_sha, r"^[0-9a-f]{40}$")

    def test_stale_head_or_protected_workflow_patch_is_not_applied(self) -> None:
        self.api.pull["head"]["sha"] = OTHER_SHA
        with self.assertRaises(SkipReview):
            apply_fix_patch(
                self.context_path,
                self.result_path,
                self.repo,
                self.api,
                {"vamidojo"},
            )
        self.api.pull["head"]["sha"] = self.head_sha
        protected = dict(self.context)
        protected["files"] = [
            {"path": ".github/workflows/ci.yml", "current_content": "name: CI\n"},
        ]
        self.result_path.write_text(
            json.dumps(
                {
                    "changes": [
                        {
                            "path": ".github/workflows/ci.yml",
                            "content": "name: changed\n",
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(WorkflowError):
            _validate_fix_result(json.loads(self.result_path.read_text()), protected)
        self.assertEqual(self.head_sha, self.git(["rev-parse", "HEAD"]))

    def test_push_refuses_a_head_that_changed_after_patch_application(self) -> None:
        apply_fix_patch(
            self.context_path,
            self.result_path,
            self.repo,
            self.api,
            {"vamidojo"},
        )
        self.api.pull["head"]["sha"] = OTHER_SHA

        with self.assertRaises(SkipReview):
            push_fix_commit(
                self.context_path,
                self.repo,
                self.api,
                {"vamidojo"},
                "fine-grained-write-token",
            )

    def test_push_is_non_force_and_uses_only_the_separate_write_token(self) -> None:
        apply_fix_patch(
            self.context_path,
            self.result_path,
            self.repo,
            self.api,
            {"vamidojo"},
        )
        self.git(["remote", "add", "origin", f"https://github.com/{REPOSITORY}.git"])
        actual_run = subprocess.run
        push_commands: list[list[str]] = []

        def fake_run(command: list[str], **kwargs: Any) -> Any:
            if command[0] == "git":
                self.assertNotIn("GH_TOKEN", kwargs.get("env", {}))
                self.assertNotIn("GITHUB_TOKEN", kwargs.get("env", {}))
                self.assertNotIn("AGENT_GITHUB_TOKEN", kwargs.get("env", {}))
            if command[0] == "git" and "push" in command:
                push_commands.append(command)
                return subprocess.CompletedProcess(command, 0, "", "")
            return actual_run(command, **kwargs)

        with patch("scripts.junie_pr_workflow.subprocess.run", side_effect=fake_run):
            new_sha = push_fix_commit(
                self.context_path,
                self.repo,
                self.api,
                {"vamidojo"},
                "fine-grained-write-token",
            )

        self.assertEqual(1, len(push_commands))
        self.assertNotIn("--force", push_commands[0])
        self.assertNotIn("fine-grained-write-token", " ".join(push_commands[0]))
        self.assertTrue(
            push_commands[0][-1].endswith("refs/heads/feature/confirmation")
        )
        self.assertEqual(self.git(["rev-parse", "HEAD"]), new_sha)


class IsolatedFixAgentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.api, self.context = prepared_fix_context()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.context_path = self.root / "context.json"
        self.result_path = self.root / "result.json"
        self.status_path = self.root / "status.json"
        self.workspace = self.root / "fix-workspace"
        self.context_path.write_text(json.dumps(self.context), encoding="utf-8")

    def tearDown(self) -> None:
        if self.workspace.exists():
            self.workspace.chmod(0o700)
            for path in self.workspace.iterdir():
                path.chmod(0o600)
        self.temp_dir.cleanup()

    def test_fix_agent_has_no_github_tokens_and_returns_only_patch_data(self) -> None:
        result = {"changes": [{"path": "README.md", "content": "existing\nnew text\n"}]}
        calls: list[dict[str, Any]] = []

        def fake_run(command: list[str], **kwargs: Any) -> SimpleNamespace:
            calls.append({"command": command, **kwargs})
            if command[-1] == "--version":
                return SimpleNamespace(
                    returncode=0,
                    stdout=f"Junie version: {JUNIE_VERSION} ({JUNIE_BUILD})",
                )
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps({"result": json.dumps(result)}),
            )

        with (
            patch.dict(
                os.environ,
                {
                    "JUNIE_API_KEY": "model-key",
                    "JUNIE_CLI_VERSION": JUNIE_VERSION,
                    "JUNIE_CLI_BUILD": JUNIE_BUILD,
                    "JUNIE_MODEL": DEFAULT_MODEL,
                    "GITHUB_RUN_ID": "912",
                    "GITHUB_RUN_ATTEMPT": "2",
                },
                clear=True,
            ),
            patch("scripts.junie_pr_workflow.subprocess.run", side_effect=fake_run),
            patch("scripts.junie_pr_workflow._install_readonly_action_policy"),
            patch(
                "scripts.junie_pr_workflow.__file__",
                str(self.root / "junie-pr-fix-context/junie_pr_workflow.py"),
            ),
        ):
            run_fix_agent(
                self.context_path,
                self.result_path,
                self.status_path,
                self.workspace,
                {"vamidojo"},
                self.api,
            )

        self.assertEqual("success", json.loads(self.status_path.read_text())["status"])
        status_data = json.loads(self.status_path.read_text())
        self.assertEqual(912, status_data["run_id"])
        self.assertEqual(2, status_data["run_attempt"])
        self.assertEqual(self.context["head_sha"], status_data["head_sha"])
        self.assertEqual(
            "README.md", json.loads(self.result_path.read_text())["changes"][0]["path"]
        )
        agent_call = calls[1]
        self.assertNotIn("GH_TOKEN", agent_call["env"])
        self.assertNotIn("GITHUB_TOKEN", agent_call["env"])
        self.assertNotIn("AGENT_GITHUB_TOKEN", agent_call["env"])
        self.assertNotIn("ACTIONS_RUNTIME_TOKEN", agent_call["env"])
        self.assertNotIn("JUNIE_API_KEY", agent_call["env"])
        self.assertNotIn("GITHUB_WORKSPACE", agent_call["env"])
        self.assertEqual(
            "false",
            agent_call["command"][
                agent_call["command"].index("--mcp-default-locations") + 1
            ],
        )
        self.assertFalse((self.workspace / ".git").exists())

    def test_changed_head_blocks_model_call_and_records_infrastructure_status(
        self,
    ) -> None:
        calls: list[list[str]] = []

        def fake_run(command: list[str], **kwargs: Any) -> SimpleNamespace:
            calls.append(command)
            return SimpleNamespace(
                returncode=0,
                stdout=f"Junie version: {JUNIE_VERSION} ({JUNIE_BUILD})",
            )

        self.api.pull["head"]["sha"] = OTHER_SHA
        with (
            patch.dict(
                os.environ,
                {
                    "JUNIE_API_KEY": "model-key",
                    "JUNIE_CLI_VERSION": JUNIE_VERSION,
                    "JUNIE_CLI_BUILD": JUNIE_BUILD,
                    "JUNIE_MODEL": DEFAULT_MODEL,
                },
                clear=True,
            ),
            patch("scripts.junie_pr_workflow.subprocess.run", side_effect=fake_run),
            patch("scripts.junie_pr_workflow._install_readonly_action_policy"),
            self.assertRaises(SkipReview),
        ):
            run_fix_agent(
                self.context_path,
                self.result_path,
                self.status_path,
                self.workspace,
                {"vamidojo"},
                self.api,
            )

        self.assertEqual([["junie", "--version"]], calls)
        self.assertEqual("infra", json.loads(self.status_path.read_text())["status"])

    def test_agent_timeout_is_recorded_and_reportable(self) -> None:
        def fake_run(command: list[str], **kwargs: Any) -> SimpleNamespace:
            if command[-1] == "--version":
                return SimpleNamespace(
                    returncode=0,
                    stdout=f"Junie version: {JUNIE_VERSION} ({JUNIE_BUILD})",
                )
            raise subprocess.TimeoutExpired(command, timeout=360)

        with (
            patch.dict(
                os.environ,
                {
                    "JUNIE_API_KEY": "model-key",
                    "JUNIE_CLI_VERSION": JUNIE_VERSION,
                    "JUNIE_CLI_BUILD": JUNIE_BUILD,
                    "JUNIE_MODEL": DEFAULT_MODEL,
                },
                clear=True,
            ),
            patch("scripts.junie_pr_workflow.subprocess.run", side_effect=fake_run),
            patch("scripts.junie_pr_workflow._install_readonly_action_policy"),
            self.assertRaises(WorkflowError),
        ):
            run_fix_agent(
                self.context_path,
                self.result_path,
                self.status_path,
                self.workspace,
                {"vamidojo"},
                self.api,
            )

        self.assertEqual("timeout", json.loads(self.status_path.read_text())["status"])


if __name__ == "__main__":
    unittest.main()
