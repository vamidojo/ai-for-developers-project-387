import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts import junie_implement_workflow as workflow
from scripts.junie_cli_policy import (
    PolicyError,
    install_readonly_allowlist,
    readonly_allowlist,
)
from scripts.junie_implement_workflow import (
    DEFAULT_MODEL,
    JUNIE_BUILD,
    JUNIE_VERSION,
    REPOSITORY,
    WorkflowError,
    _allowlist,
    _changed_paths,
    _implementation_prompt,
    _require_same_issue_context,
    _run_git,
    _untracked_paths,
    _validate_changed_paths,
    _validate_context,
    _parse_implementation_report,
    apply_implementation_patch,
    publish_implementation,
    run_implementation,
)


def implementation_context() -> dict[str, object]:
    return {
        "mode": "interactive",
        "intent": "implement_spec",
        "repository": REPOSITORY,
        "issue_number": 3,
        "trigger_comment_id": 80,
        "approval_comment_id": 50,
        "specification": {
            "number": 5,
            "title": "Спецификация: необязательная заметка",
            "state": "open",
            "labels": ["ready-for-agent"],
        },
        "tickets": [
            {
                "number": 6,
                "title": "Add a public booking note",
                "state": "open",
                "blockers": [],
            }
        ],
    }


def create_test_commit(path: Path, message: str) -> None:
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": "Test User",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test User",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
        }
    )
    subprocess.run(
        ["git", "commit", "--quiet", "-m", message],
        cwd=path,
        check=True,
        env=env,
    )


def init_repository(path: Path) -> str:
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "--quiet"], cwd=path, check=True)
    (path / "README.md").write_text("base\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True)
    create_test_commit(path, "test base")
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def patch_artifacts(
    workspace: Path, temp_dir: Path, context: dict[str, object], base_sha: str
) -> tuple[Path, Path, Path]:
    (workspace / "README.md").write_text("updated\n", encoding="utf-8")
    new_file = workspace / "src" / "booking.py"
    new_file.parent.mkdir(parents=True)
    new_file.write_text("def create_booking():\n    return True\n", encoding="utf-8")
    paths = _changed_paths(workspace)
    paths = _validate_changed_paths(paths, workspace)
    untracked = _untracked_paths(workspace)
    if untracked:
        _run_git(workspace, "add", "--intent-to-add", "--", *untracked)
    patch = _run_git(
        workspace, "diff", "--binary", "--full-index", "--no-ext-diff", "HEAD", "--"
    )
    patch_file = temp_dir / "implementation.patch"
    metadata_file = temp_dir / "metadata.json"
    context_file = temp_dir / "context.json"
    patch_file.write_bytes(patch)
    context_file.write_text(json.dumps(context), encoding="utf-8")
    metadata = {
        "schema_version": 1,
        "repository": REPOSITORY,
        "base_sha": base_sha,
        "run_id": 912,
        "branch_name": "junie/implement-spec-5-run-912",
        "source_issue_number": 3,
        "specification_number": 5,
        "ticket_numbers": [6],
        "approval_comment_id": 50,
        "trigger_comment_id": 80,
        "changed_paths": paths,
        "patch_sha256": hashlib.sha256(patch).hexdigest(),
        "summary": "Add the approved note behavior.",
        "risk": "Booking creation and owner display are affected.",
        "rollback": "Revert the commit and verify booking creation and display.",
    }
    metadata_file.write_text(json.dumps(metadata), encoding="utf-8")
    return context_file, patch_file, metadata_file


class ContextAndPromptTests(unittest.TestCase):
    def test_only_a_prevalidated_implement_spec_context_is_accepted(self) -> None:
        accepted = _validate_context(implementation_context())
        self.assertEqual("implement_spec", accepted["intent"])

        invalid = implementation_context()
        invalid["intent"] = "general"
        with self.assertRaises(WorkflowError):
            _validate_context(invalid)

    def test_issue_context_must_remain_identical_before_publication(self) -> None:
        expected = implementation_context()
        expected.update(
            {
                "comment": {"id": 80, "body": "/junie /implement-spec #5"},
                "issue": {"number": 3, "body": "Original request"},
                "comments": [{"id": 50, "body": "Approved"}],
            }
        )
        current = json.loads(json.dumps(expected))

        _require_same_issue_context(expected, current)
        current["tickets"][0]["body"] = "Changed after Junie ran"
        with self.assertRaises(WorkflowError):
            _require_same_issue_context(expected, current)

    def test_prompt_grants_project_edits_but_not_publication_or_external_tools(
        self,
    ) -> None:
        context = implementation_context()
        prompt = _implementation_prompt(
            Path("/tmp/issue-context.json"),
            Path("/tmp/implementation-report/report.json"),
            context,
        )

        self.assertIn("implement-spec skill", prompt)
        self.assertIn("follow TDD", prompt)
        self.assertIn("/tmp/implementation-report/report.json", prompt)
        self.assertIn("not your final response or stdout", prompt)
        self.assertIn("Do not commit, push, create a PR", prompt)
        self.assertIn("GitHub APIs", prompt)
        self.assertNotIn("Use the repository code read-only", prompt)

    def test_action_allowlist_is_scoped_and_has_no_mcp_or_write_commands(self) -> None:
        allowlist = _allowlist(Path("/tmp/issue-context.json"))
        rules = allowlist["rules"]
        editing = rules["fileEditing"]["rules"]
        executables = [rule["prefix"] for rule in rules["executables"]["rules"]]

        self.assertFalse(allowlist["allowReadonlyCommands"])
        self.assertEqual([], rules["mcpTools"]["rules"])
        self.assertEqual("ask", editing[0]["action"])
        self.assertIn({"prefix": "mise.toml", "action": "ask"}, editing)
        self.assertEqual({"pattern": "**", "action": "allow"}, editing[-1])
        self.assertIn("mise run check", executables)
        self.assertIn("mise run test:backend", executables)
        self.assertNotIn("git commit", executables)
        self.assertNotIn("git push", executables)
        self.assertNotIn("curl", executables)

    def test_readonly_policy_requires_approval_for_edits_and_restricts_external_reads(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp:
            context_file = Path(temp) / "issue-context.json"
            context_file.write_text("{}", encoding="utf-8")
            policy = readonly_allowlist([context_file])
            rules = policy["rules"]

            self.assertFalse(policy["allowReadonlyCommands"])
            self.assertEqual(
                [{"pattern": "**", "action": "ask"}],
                rules["fileEditing"]["rules"],
            )
            self.assertEqual(
                [{"pattern": "**", "action": "ask"}],
                rules["executables"]["rules"],
            )
            self.assertEqual([], rules["mcpTools"]["rules"])
            self.assertEqual(
                [{"prefix": str(context_file.resolve()), "action": "allow"}],
                rules["readOutsideProject"]["rules"],
            )

            home = Path(temp) / "home"
            with patch.dict(os.environ, {"HOME": str(home)}, clear=True):
                allowlist_path = install_readonly_allowlist([context_file])
                with self.assertRaises(PolicyError):
                    install_readonly_allowlist([context_file])

            self.assertTrue(allowlist_path.is_file())
            self.assertEqual(0o600, allowlist_path.stat().st_mode & 0o777)


class PatchValidationTests(unittest.TestCase):
    def test_verified_patch_applies_only_to_the_captured_base_sha(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            base_sha = init_repository(source)
            context_file, patch_file, metadata_file = patch_artifacts(
                source, root, implementation_context(), base_sha
            )
            target = root / "target"
            subprocess.run(
                ["git", "clone", "--quiet", str(source), str(target)], check=True
            )

            metadata = apply_implementation_patch(
                context_file, patch_file, metadata_file, target
            )

            self.assertEqual(base_sha, metadata["base_sha"])
            self.assertEqual("updated\n", (target / "README.md").read_text())
            self.assertTrue((target / "src" / "booking.py").is_file())

    def test_protected_paths_and_stale_base_shas_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            base_sha = init_repository(source)
            context_file, patch_file, metadata_file = patch_artifacts(
                source, root, implementation_context(), base_sha
            )
            target = root / "target"
            subprocess.run(
                ["git", "clone", "--quiet", str(source), str(target)], check=True
            )

            metadata = json.loads(metadata_file.read_text())
            metadata["changed_paths"] = [".github/workflows/ci.yml"]
            metadata_file.write_text(json.dumps(metadata), encoding="utf-8")
            with self.assertRaises(WorkflowError):
                apply_implementation_patch(
                    context_file, patch_file, metadata_file, target
                )

            metadata["changed_paths"] = ["README.md", "src/booking.py"]
            metadata_file.write_text(json.dumps(metadata), encoding="utf-8")
            (target / "README.md").write_text("new base\n", encoding="utf-8")
            subprocess.run(["git", "add", "README.md"], cwd=target, check=True)
            create_test_commit(target, "advanced base")
            with self.assertRaisesRegex(
                WorkflowError, "Patch target does not match its captured base SHA"
            ):
                apply_implementation_patch(
                    context_file, patch_file, metadata_file, target
                )

    def test_path_validator_rejects_workflows_secrets_and_escape_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            root.mkdir(exist_ok=True)
            for path in (
                ".github/workflows/junie.yml",
                ".env.production",
                "../outside.txt",
                "AGENTS.md",
                "scripts/junie_cli_policy.py",
            ):
                with self.subTest(path=path), self.assertRaises(WorkflowError):
                    _validate_changed_paths([path], root)

    def test_publisher_commits_and_pushes_only_after_the_patch_is_verified(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            base_sha = init_repository(source)
            subprocess.run(["git", "branch", "-M", "main"], cwd=source, check=True)
            bare = root / "remote.git"
            subprocess.run(["git", "init", "--bare", "--quiet", str(bare)], check=True)
            subprocess.run(
                ["git", "remote", "add", "origin", str(bare)], cwd=source, check=True
            )
            subprocess.run(
                ["git", "push", "--quiet", "-u", "origin", "main"],
                cwd=source,
                check=True,
            )
            context_file, patch_file, metadata_file = patch_artifacts(
                source, root, implementation_context(), base_sha
            )
            publisher = root / "publisher"
            subprocess.run(
                [
                    "git",
                    "clone",
                    "--quiet",
                    "--branch",
                    "main",
                    str(bare),
                    str(publisher),
                ],
                check=True,
            )
            body_file = root / "pull-request.md"

            with patch.dict(
                os.environ, {"AGENT_GITHUB_TOKEN": "test-only-token"}, clear=True
            ):
                branch, commit_sha = publish_implementation(
                    context_file, patch_file, metadata_file, publisher, body_file
                )

            remote_sha = subprocess.run(
                ["git", "--git-dir", str(bare), "rev-parse", f"refs/heads/{branch}"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            subject = subprocess.run(
                ["git", "-C", str(publisher), "show", "-s", "--format=%s", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            commit_body = subprocess.run(
                ["git", "-C", str(publisher), "show", "-s", "--format=%B", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout
            pr_body = body_file.read_text(encoding="utf-8")

            self.assertEqual(commit_sha, remote_sha)
            self.assertEqual(
                base_sha,
                subprocess.run(
                    ["git", "-C", str(publisher), "rev-parse", "HEAD^"],
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout.strip(),
            )
            self.assertEqual("feat: implement approved specification #5 (#6)", subject)
            self.assertIn("Co-authored-by: Junie <junie@jetbrains.com>", commit_body)
            self.assertIn("Closes #6", pr_body)
            self.assertNotIn("Closes #3", pr_body)
            self.assertIn("git revert", pr_body)
            self.assertIn("Booking creation and owner display", pr_body)


class ImplementationReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.result = {
            "summary": "Изменён согласованный сценарий записи.",
            "risk": "The booking flow changes.",
            "rollback": "Revert the commit and recheck booking.",
        }

    def test_report_file_accepts_utf8_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            report_file = Path(temp) / "report.json"
            report_file.write_text(
                json.dumps(self.result, ensure_ascii=False), encoding="utf-8"
            )

            self.assertEqual(self.result, _parse_implementation_report(report_file))

    def test_report_file_rejects_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            outside_file = root / "outside.json"
            outside_file.write_text(json.dumps(self.result), encoding="utf-8")
            report_file = root / "report.json"
            report_file.symlink_to(outside_file)

            with self.assertRaisesRegex(
                WorkflowError, "Junie implementation report is not a regular file"
            ):
                _parse_implementation_report(report_file)

    def test_report_file_rejects_missing_unreadable_and_invalid_content(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            report_file = root / "report.json"
            invalid_files = (
                ("missing", "Junie implementation report is missing or unreadable"),
                ("invalid-utf8", "Junie implementation report is not valid UTF-8"),
                ("invalid-json", "Junie implementation report is invalid JSON"),
                ("non-object", "Junie implementation report is not a JSON object"),
                (
                    "oversized",
                    "Junie implementation report exceeds the maximum size",
                ),
            )

            for content, expected_message in invalid_files:
                with self.subTest(expected_message=expected_message):
                    if content == "missing":
                        report_file.unlink(missing_ok=True)
                    elif content == "invalid-utf8":
                        report_file.write_bytes(b"\xff")
                    elif content == "invalid-json":
                        report_file.write_text("private report text", encoding="utf-8")
                    elif content == "non-object":
                        report_file.write_text("[]", encoding="utf-8")
                    else:
                        report_file.write_bytes(
                            b" " * (workflow.MAX_RESULT_FILE_BYTES + 1)
                        )
                    with self.assertRaises(WorkflowError) as raised:
                        _parse_implementation_report(report_file)
                    self.assertEqual(expected_message, str(raised.exception))
                    self.assertNotIn("private report text", str(raised.exception))

    def test_report_file_reports_schema_errors_without_values(self) -> None:
        invalid_payloads = (
            (
                {"summary": "Summary", "token": "field-secret"},
                "Junie implementation report is missing required fields: risk, rollback",
            ),
            (
                {**self.result, "token": "field-secret"},
                "Junie implementation report contains unexpected fields",
            ),
            (
                {**self.result, "summary": ""},
                "Junie implementation report field 'summary' is empty",
            ),
            (
                {**self.result, "summary": "x" * (workflow.MAX_RESULT_FIELD + 1)},
                "Junie implementation report field 'summary' exceeds the maximum length",
            ),
        )

        with tempfile.TemporaryDirectory() as temp:
            report_file = Path(temp) / "report.json"
            for payload, expected_message in invalid_payloads:
                with self.subTest(expected_message=expected_message):
                    report_file.write_text(json.dumps(payload), encoding="utf-8")
                    with self.assertRaises(WorkflowError) as raised:
                        _parse_implementation_report(report_file)
                    self.assertEqual(expected_message, str(raised.exception))
                    self.assertNotIn("field-secret", str(raised.exception))
                    self.assertNotIn("x" * 32, str(raised.exception))

    def test_report_file_reports_invalid_field_types_without_values(self) -> None:
        invalid_values = (
            (None, "null"),
            (False, "boolean"),
            (12, "number"),
            (["field-secret"], "array"),
            ({"value": "field-secret"}, "object"),
        )

        with tempfile.TemporaryDirectory() as temp:
            report_file = Path(temp) / "report.json"
            for value, type_name in invalid_values:
                with self.subTest(type_name=type_name):
                    payload = {**self.result, "summary": value}
                    report_file.write_text(json.dumps(payload), encoding="utf-8")
                    expected_message = (
                        "Junie implementation report field 'summary' is not a string "
                        f"(got {type_name})"
                    )
                    with self.assertRaises(WorkflowError) as raised:
                        _parse_implementation_report(report_file)
                    self.assertEqual(expected_message, str(raised.exception))
                    self.assertNotIn("field-secret", str(raised.exception))


class JunieExecutionTests(unittest.TestCase):
    def _fixture(self, root: Path):
        workspace = root / "repo"
        init_repository(workspace)
        context_file = root / "context.json"
        context_file.write_text(
            json.dumps(implementation_context()), encoding="utf-8"
        )
        patch_file = root / "implementation.patch"
        metadata_file = root / "metadata.json"
        home = root / "home"
        home.mkdir()
        environment = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(home),
            "JUNIE_API_KEY": "test-only-api-key",
            "JUNIE_CLI_VERSION": JUNIE_VERSION,
            "JUNIE_CLI_BUILD": JUNIE_BUILD,
            "JUNIE_MODEL": DEFAULT_MODEL,
            "GITHUB_RUN_ID": "912",
        }
        return workspace, context_file, patch_file, metadata_file, environment

    def _agent_stub(self, report_mode: str, stage_report: bool = False):
        calls: list[dict[str, object]] = []
        prompts: list[str] = []
        original_run = subprocess.run

        def fake_run(command, **kwargs):
            if command[0] != "junie":
                return original_run(command, **kwargs)
            calls.append({"command": command, "env": kwargs.get("env")})
            if command[1] == "--version":
                return subprocess.CompletedProcess(
                    command,
                    0,
                    stdout=f"Junie version: {JUNIE_VERSION} ({JUNIE_BUILD})",
                )
            agent_workspace = Path(kwargs["cwd"])
            (agent_workspace / "src").mkdir(exist_ok=True)
            (agent_workspace / "src" / "booking.py").write_text(
                "def create_booking():\n    return True\n", encoding="utf-8"
            )
            task = command[command.index("--task") + 1]
            prompts.append(task)
            marker = "Write the implementation report to this exact file: "
            report_path = Path(task.split(marker, 1)[1].splitlines()[0])
            self.assertTrue(report_path.is_relative_to(agent_workspace))
            if report_mode == "valid":
                report_path.write_text(
                    json.dumps(
                        {
                            "summary": "Add an approved booking behavior.",
                            "risk": "The booking flow changes.",
                            "rollback": "Revert the commit and recheck booking.",
                        }
                    ),
                    encoding="utf-8",
                )
                if stage_report:
                    original_run(
                        [
                            "git",
                            "-C",
                            str(agent_workspace),
                            "add",
                            "--",
                            str(report_path.relative_to(agent_workspace)),
                        ],
                        check=True,
                    )
            return subprocess.CompletedProcess(
                command,
                0,
                stdout="final response is deliberately not JSON",
            )

        return fake_run, calls, prompts

    def test_agent_reads_report_file_and_ignores_stdout(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            workspace, context_file, patch_file, metadata_file, environment = (
                self._fixture(root)
            )
            fake_run, calls, prompts = self._agent_stub("valid")
            environment["GITHUB_TOKEN"] = "must-not-reach-agent"
            with (
                patch.dict(os.environ, environment, clear=True),
                patch.object(workflow.subprocess, "run", side_effect=fake_run),
                patch.object(workflow, "_install_allowlist"),
                self.assertRaises(WorkflowError),
            ):
                run_implementation(context_file, patch_file, metadata_file, workspace)

            environment.pop("GITHUB_TOKEN")
            with (
                patch.dict(os.environ, environment, clear=True),
                patch.object(workflow.subprocess, "run", side_effect=fake_run),
                patch.object(workflow, "_install_allowlist"),
            ):
                metadata = run_implementation(
                    context_file, patch_file, metadata_file, workspace
                )

            self.assertEqual("912", str(metadata["run_id"]))
            self.assertEqual(["src/booking.py"], metadata["changed_paths"])
            self.assertTrue(patch_file.is_file())
            self.assertTrue(metadata_file.is_file())
            self.assertNotIn(b"report.json", patch_file.read_bytes())
            self.assertEqual([], list(workspace.glob("junie-implementation-report-*")))
            agent_calls = [call for call in calls if call["command"][1] != "--version"]
            self.assertEqual(1, len(agent_calls))
            command = agent_calls[0]["command"]
            self.assertNotIn("--output-format", command)
            self.assertIn("report.json", prompts[0])
            agent_environment = agent_calls[0]["env"]
            self.assertIn("--mcp-default-locations", command)
            self.assertEqual(
                "false", command[command.index("--mcp-default-locations") + 1]
            )
            for key in (
                "GH_TOKEN",
                "GITHUB_TOKEN",
                "AGENT_GITHUB_TOKEN",
                "JUNIE_API_KEY",
                "ACTIONS_RUNTIME_TOKEN",
                "GITHUB_WORKSPACE",
            ):
                self.assertNotIn(key, agent_environment)

    def test_missing_report_does_not_export_patch_or_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            workspace, context_file, patch_file, metadata_file, environment = (
                self._fixture(root)
            )
            fake_run, _, _ = self._agent_stub("missing")
            with (
                patch.dict(os.environ, environment, clear=True),
                patch.object(workflow.subprocess, "run", side_effect=fake_run),
                patch.object(workflow, "_install_allowlist"),
                self.assertRaisesRegex(
                    WorkflowError,
                    "Junie implementation report is missing or unreadable",
                ),
            ):
                run_implementation(context_file, patch_file, metadata_file, workspace)

            self.assertFalse(patch_file.exists())
            self.assertFalse(metadata_file.exists())
            self.assertEqual([], list(workspace.glob("junie-implementation-report-*")))

    def test_report_in_git_index_is_rejected_before_patch_export(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            workspace, context_file, patch_file, metadata_file, environment = (
                self._fixture(root)
            )
            fake_run, _, _ = self._agent_stub("valid", stage_report=True)
            with (
                patch.dict(os.environ, environment, clear=True),
                patch.object(workflow.subprocess, "run", side_effect=fake_run),
                patch.object(workflow, "_install_allowlist"),
                self.assertRaisesRegex(
                    WorkflowError, "Junie must not add its report file to the Git index"
                ),
            ):
                run_implementation(context_file, patch_file, metadata_file, workspace)

            self.assertFalse(patch_file.exists())
            self.assertFalse(metadata_file.exists())
            self.assertEqual([], list(workspace.glob("junie-implementation-report-*")))


class WorkflowRoutingTests(unittest.TestCase):
    def test_issue_workflow_separates_analyze_implement_verify_and_publish_tokens(
        self,
    ) -> None:
        workflow_text = (ROOT / ".github/workflows/junie.yml").read_text(
            encoding="utf-8"
        )
        implement_job = workflow_text.split("\n  implement:\n", 1)[1].split(
            "\n  verify-implementation:", 1
        )[0]
        verify_job = workflow_text.split("\n  verify-implementation:\n", 1)[1].split(
            "\n  publish-implementation:", 1
        )[0]
        publish_job = workflow_text.split("\n  publish-implementation:\n", 1)[1].split(
            "\n  report-implementation:", 1
        )[0]
        revalidation_step = publish_job.split(
            "      - name: Revalidate the live Issue", 1
        )[1].split("      - name: Commit and push", 1)[0]
        publishing_steps = publish_job.split("      - name: Commit and push", 1)[1]
        report_job = workflow_text.split("\n  report-implementation:\n", 1)[1].split(
            "\n  pr-fix-signal:", 1
        )[0]

        self.assertIn("intent != 'implement_spec'", workflow_text)
        self.assertIn("needs.prepare.outputs.intent == 'implement_spec'", implement_job)
        self.assertIn("JUNIE_API_KEY", implement_job)
        self.assertNotIn("GITHUB_TOKEN", implement_job)
        self.assertNotIn("AGENT_GITHUB_TOKEN", implement_job)
        self.assertNotIn("AGENT_GITHUB_TOKEN", verify_job)
        self.assertIn("mise run check", verify_job)
        self.assertIn("persist-credentials: false", verify_job)
        self.assertIn("secrets.AGENT_GITHUB_TOKEN", publish_job)
        self.assertIn("secrets.GITHUB_TOKEN", revalidation_step)
        self.assertNotIn("AGENT_GITHUB_TOKEN", revalidation_step)
        self.assertNotIn("secrets.GITHUB_TOKEN", publishing_steps)
        self.assertIn("issues: read", publish_job)
        self.assertIn("gh pr create", publish_job)
        self.assertIn("secrets.GITHUB_TOKEN", report_job)
        self.assertNotIn("AGENT_GITHUB_TOKEN", report_job)
        self.assertIn("junie-context-${{ github.run_attempt }}", workflow_text)
        fix_workflow = (ROOT / ".github/workflows/junie-pr-fix.yml").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("actions: write", fix_workflow)
        self.assertNotIn("workflows: write", fix_workflow)

    def test_project_mcp_config_contains_no_credential_headers(self) -> None:
        config = json.loads((ROOT / ".junie/mcp/mcp.json").read_text(encoding="utf-8"))
        server = config["mcpServers"]["render"]

        self.assertEqual("https://mcp.render.com/mcp", server["url"])
        self.assertNotIn("headers", server)

    def test_issue_agent_remains_read_only_and_refuses_implementation_fallback(
        self,
    ) -> None:
        issue_source = (ROOT / "scripts/junie_issue_workflow.py").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            "implement-spec requires the isolated implementation workflow", issue_source
        )
        self.assertIn("Do not modify files", issue_source)
        self.assertIn('"--mcp-default-locations"', issue_source)


if __name__ == "__main__":
    unittest.main()
