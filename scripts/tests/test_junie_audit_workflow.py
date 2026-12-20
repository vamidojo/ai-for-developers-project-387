import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.junie_audit_workflow import (
    AUDIT_IDS,
    EXPECTED_RUNS,
    GitHubAPI,
    WorkflowError,
    _junie_json_result,
    build_collection_summary,
    build_issue_marker,
    normalize_app_url,
    prepare_publication,
    publish_findings,
    run_analysis,
    validate_analysis_result,
    validate_collection_input,
)

APP_URL = "https://calendar.example.com"
REPOSITORY = "vamidojo/ai-for-developers-project-387"
RUN_URL = f"https://github.com/{REPOSITORY}/actions/runs/42/attempts/1"


def report(
    page: str,
    scores: dict[str, int | None],
    *,
    run: int,
    final_url: str | None = None,
    runtime_error: dict[str, str] | None = None,
) -> dict[str, Any]:
    page_url = f"https://calendar.example.com{page}"
    return {
        "requestedUrl": page_url,
        "finalDisplayedUrl": final_url or page_url,
        "runtimeError": runtime_error,
        "audits": {
            audit_id: {
                "score": score,
                "scoreDisplayMode": "notApplicable" if score is None else "binary",
            }
            for audit_id, score in scores.items()
        }
        | {"http-status-code": {"score": 1, "scoreDisplayMode": "binary"}},
        "run": run,
    }


def write_reports(directory: Path, reports: list[dict[str, Any]]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for index, value in enumerate(reports):
        (directory / f"lhr-{index}.json").write_text(
            json.dumps(value), encoding="utf-8"
        )


def reports_for(
    home_scores: dict[str, list[int | None]] | None = None,
    booking_scores: dict[str, list[int | None]] | None = None,
) -> list[dict[str, Any]]:
    home_scores = home_scores or {audit_id: [1, 1, 1] for audit_id in AUDIT_IDS}
    booking_scores = booking_scores or {audit_id: [1, 1, 1] for audit_id in AUDIT_IDS}
    return [
        report(
            page,
            {audit_id: scores[run] for audit_id, scores in page_scores.items()},
            run=run,
        )
        for page, page_scores in (
            ("/", home_scores),
            ("/booking", booking_scores),
        )
        for run in range(EXPECTED_RUNS)
    ]


class AppUrlValidationTests(unittest.TestCase):
    def test_normalizes_public_https_origin(self) -> None:
        self.assertEqual("https://calendar.example.com", normalize_app_url(APP_URL))
        self.assertEqual(
            "https://calendar.example.com:8443",
            normalize_app_url("https://Calendar.Example.com:8443/"),
        )

    def test_rejects_non_public_or_non_origin_urls(self) -> None:
        invalid_urls = (
            "",
            "http://calendar.example.com",
            "https://user:password@calendar.example.com",
            "https://calendar.example.com/booking",
            "https://calendar.example.com?token=secret",
            "https://calendar.example.com#section",
            "https://localhost",
            "https://127.0.0.1",
            "https://127.1",
            "https://calendar.local",
            "https://calendar.example.com:",
            "https://calendar.example.com:0",
        )
        for value in invalid_urls:
            with self.subTest(value=value), self.assertRaises(WorkflowError):
                normalize_app_url(value)


class CollectionNormalizationTests(unittest.TestCase):
    def summarize(
        self,
        reports: list[dict[str, Any]],
        *,
        outcome: str = "success",
    ) -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as temporary_directory:
            report_directory = Path(temporary_directory) / "reports"
            write_reports(report_directory, reports)
            return build_collection_summary(
                mode="live",
                app_url=APP_URL,
                report_directory=report_directory,
                collection_outcome=outcome,
            )

    def test_valid_reports_without_confirmed_findings_are_ready(self) -> None:
        summary = self.summarize(reports_for())

        self.assertEqual("ready", summary["status"])
        self.assertEqual("live", summary["mode"])
        self.assertEqual("https://calendar.example.com", summary["environment"])
        self.assertEqual([], summary["candidates"])
        self.assertEqual(6, len(summary["measurements"]))

    def test_two_failures_of_three_confirm_a_stable_candidate(self) -> None:
        scores = {audit_id: [1, 1, 1] for audit_id in AUDIT_IDS}
        scores["image-alt"] = [0, 0, 1]
        summary = self.summarize(reports_for(home_scores=scores))

        self.assertEqual("ready", summary["status"])
        self.assertEqual(
            [
                {
                    "candidate_id": "home:image-alt",
                    "page": "/",
                    "audit_id": "image-alt",
                    "scores": [0, 0, 1],
                    "run_count": 3,
                    "failure_count": 2,
                }
            ],
            summary["candidates"],
        )

    def test_one_failure_of_three_is_not_a_confirmed_candidate(self) -> None:
        scores = {audit_id: [1, 1, 1] for audit_id in AUDIT_IDS}
        scores["button-name"] = [0, 1, 1]
        summary = self.summarize(reports_for(home_scores=scores))

        self.assertEqual([], summary["candidates"])
        measurement = next(
            item
            for item in summary["measurements"]
            if item["audit_id"] == "button-name" and item["page"] == "/"
        )
        self.assertEqual([0, 1, 1], measurement["scores"])
        self.assertEqual(3, measurement["run_count"])

    def test_not_applicable_scores_do_not_confirm_a_candidate(self) -> None:
        scores = {audit_id: [1, 1, 1] for audit_id in AUDIT_IDS}
        scores["link-name"] = [None, None, None]
        summary = self.summarize(reports_for(home_scores=scores))

        self.assertEqual([], summary["candidates"])
        measurement = next(
            item
            for item in summary["measurements"]
            if item["audit_id"] == "link-name" and item["page"] == "/"
        )
        self.assertEqual([None, None, None], measurement["scores"])

    def test_invalid_json_marks_collection_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            report_directory = Path(temporary_directory) / "reports"
            report_directory.mkdir()
            (report_directory / "lhr-broken.json").write_text("{", encoding="utf-8")

            summary = build_collection_summary(
                mode="live",
                app_url=APP_URL,
                report_directory=report_directory,
                collection_outcome="success",
            )

        self.assertEqual("unavailable", summary["status"])
        self.assertIn("invalid_report_json", summary["diagnostics"])
        self.assertEqual([], summary["candidates"])

    def test_unexpected_final_url_blocks_a_clean_result(self) -> None:
        reports = reports_for()
        reports[0]["finalDisplayedUrl"] = "https://calendar.example.com/login"

        summary = self.summarize(reports)

        self.assertEqual("unavailable", summary["status"])
        self.assertIn("unexpected_final_url", summary["diagnostics"])
        self.assertEqual([], summary["candidates"])

    def test_runtime_error_blocks_a_clean_result(self) -> None:
        reports = reports_for()
        reports[0]["runtimeError"] = {"code": "ERRORED_DOCUMENT_REQUEST"}

        summary = self.summarize(reports)

        self.assertEqual("unavailable", summary["status"])
        self.assertIn("lighthouse_runtime_error", summary["diagnostics"])

    def test_non_success_http_status_blocks_a_clean_result(self) -> None:
        reports = reports_for()
        reports[0]["audits"]["http-status-code"]["score"] = 0

        summary = self.summarize(reports)

        self.assertEqual("unavailable", summary["status"])
        self.assertIn("http_status_error", summary["diagnostics"])

    def test_incomplete_report_set_is_unavailable(self) -> None:
        summary = self.summarize(reports_for()[:-1])

        self.assertEqual("unavailable", summary["status"])
        self.assertIn("incomplete_report_set", summary["diagnostics"])

    def test_missing_reports_are_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            summary = build_collection_summary(
                mode="live",
                app_url=APP_URL,
                report_directory=Path(temporary_directory) / "missing",
            )

        self.assertEqual("unavailable", summary["status"])
        self.assertIn("no_lighthouse_reports", summary["diagnostics"])

    def test_cli_writes_failure_summary_before_returning_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_file = Path(temporary_directory) / "collection.json"
            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/junie_audit_workflow.py"),
                    "normalize",
                    "--mode",
                    "live",
                    "--app-url",
                    APP_URL,
                    "--report-directory",
                    str(Path(temporary_directory) / "missing"),
                    "--output-file",
                    str(output_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(1, result.returncode)
            summary = json.loads(output_file.read_text(encoding="utf-8"))
            self.assertEqual("unavailable", summary["status"])

    def test_collection_failure_cannot_be_reported_as_ready(self) -> None:
        summary = self.summarize(reports_for(), outcome="failure")

        self.assertEqual("unavailable", summary["status"])
        self.assertIn("lighthouse_collection_failed", summary["diagnostics"])
        self.assertEqual([], summary["candidates"])

    def test_demo_fixture_is_offline_and_contains_one_confirmed_candidate(self) -> None:
        summary = build_collection_summary(
            mode="demo",
            app_url="",
            report_directory=ROOT / "missing-reports",
            fixture_path=ROOT / "scripts/audit/fixtures/hexlet-demo.json",
            collection_outcome="skipped",
        )

        self.assertEqual("ready", summary["status"])
        self.assertEqual("hexlet-demo", summary["environment"])
        self.assertEqual(1, len(summary["candidates"]))
        self.assertEqual("home:image-alt", summary["candidates"][0]["candidate_id"])


class AnalysisValidationTests(unittest.TestCase):
    def demo_collection(self) -> dict[str, Any]:
        summary = build_collection_summary(
            mode="demo",
            app_url="",
            report_directory=ROOT / "missing-reports",
            fixture_path=ROOT / "scripts/audit/fixtures/hexlet-demo.json",
            collection_outcome="skipped",
        )
        return validate_collection_input(summary)

    def valid_result(self) -> dict[str, Any]:
        return {
            "summary": "The image-alt audit failed in two of three measurements.",
            "findings": [
                {
                    "candidate_id": "home:image-alt",
                    "rationale": "Two of three runs failed this accessibility audit.",
                    "action": "Review the images on the home page and provide text alternatives.",
                }
            ],
        }

    def test_collection_candidates_are_recomputed_from_measurements(self) -> None:
        collection = self.demo_collection()

        self.assertEqual(
            ["home:image-alt"],
            [item["candidate_id"] for item in collection["candidates"]],
        )

    def test_fabricated_collection_candidate_is_rejected(self) -> None:
        collection = self.demo_collection()
        collection["candidates"].append(
            {
                "candidate_id": "booking:button-name",
                "page": "/booking",
                "audit_id": "button-name",
                "scores": [1, 1, 1],
                "run_count": 3,
                "failure_count": 0,
            }
        )

        with self.assertRaises(WorkflowError):
            validate_collection_input(collection)

    def test_analysis_must_reference_every_confirmed_candidate(self) -> None:
        result = self.valid_result()
        result["findings"] = []

        with self.assertRaises(WorkflowError):
            validate_analysis_result(result, self.demo_collection())

    def test_analysis_rejects_unknown_candidate_ids(self) -> None:
        result = self.valid_result()
        result["findings"][0]["candidate_id"] = "home:unmeasured-audit"

        with self.assertRaises(WorkflowError):
            validate_analysis_result(result, self.demo_collection())

    def test_analysis_accepts_only_safe_plain_text(self) -> None:
        result = validate_analysis_result(self.valid_result(), self.demo_collection())

        self.assertEqual("home:image-alt", result["findings"][0]["candidate_id"])

    def test_analysis_rejects_mentions_html_links_and_commands(self) -> None:
        unsafe_values = (
            "Notify @owner",
            "<img src=x>",
            "Open https://example.com now",
            "[fix](https://example.com)",
            "/junie fix this",
            "Please run /junie fix this",
        )
        for value in unsafe_values:
            with self.subTest(value=value):
                result = self.valid_result()
                result["findings"][0]["action"] = value
                with self.assertRaises(WorkflowError):
                    validate_analysis_result(result, self.demo_collection())

    def test_no_candidates_complete_without_running_junie(self) -> None:
        collection = self.demo_collection()
        for measurement in collection["measurements"]:
            measurement.update(
                {"scores": [1, 1, 1], "failure_count": 0, "confirmed": False}
            )
        collection["candidates"] = []

        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            collection_file = root / "collection.json"
            result_file = root / "analysis.json"
            collection_file.write_text(json.dumps(collection), encoding="utf-8")
            with patch("scripts.junie_audit_workflow._junie_json_result") as agent:
                succeeded = run_analysis(
                    collection_path=collection_file,
                    prompt_path=root / "missing-prompt.md",
                    result_path=result_file,
                    workspace_directory=root / "workspace",
                    cache_directory=root / "cache",
                    extension_directory=root / "extensions",
                )
            outcome = json.loads(result_file.read_text(encoding="utf-8"))

        self.assertTrue(succeeded)
        agent.assert_not_called()
        self.assertEqual("complete", outcome["status"])
        self.assertEqual([], outcome["findings"])

    def test_junie_child_process_does_not_inherit_runtime_credentials(self) -> None:
        collection = self.demo_collection()
        model_response = json.dumps({"result": json.dumps(self.valid_result())})
        completed = SimpleNamespace(returncode=0, stdout=model_response, stderr="")
        version = SimpleNamespace(
            returncode=0,
            stdout="Junie version: 26.12.2 (4327.8)",
            stderr="",
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            with (
                patch.dict(
                    "os.environ",
                    {
                        "JUNIE_API_KEY": "junie-secret",
                        "JUNIE_CLI_VERSION": "26.12.2",
                        "JUNIE_CLI_BUILD": "4327.8",
                        "JUNIE_MODEL": "gpt-6.1-terra",
                        "GITHUB_RUN_ID": "321",
                        "ACTIONS_RUNTIME_TOKEN": "runtime-secret",
                        "GITHUB_WORKSPACE": str(ROOT),
                    },
                ),
                patch(
                    "scripts.junie_audit_workflow.subprocess.run",
                    side_effect=[version, completed],
                ) as run_process,
                patch("scripts.junie_audit_workflow.install_readonly_allowlist"),
            ):
                result = _junie_json_result(
                    prompt="Fixed prompt with validated collection data.",
                    collection=collection,
                    workspace_directory=root / "workspace",
                    cache_directory=root / "cache",
                    extension_directory=root / "extensions",
                )

        self.assertEqual("home:image-alt", result["findings"][0]["candidate_id"])
        agent_call = run_process.call_args_list[1]
        agent_environment = agent_call.kwargs["env"]
        self.assertNotIn("JUNIE_API_KEY", agent_environment)
        self.assertNotIn("ACTIONS_RUNTIME_TOKEN", agent_environment)
        self.assertNotIn("GITHUB_RUN_ID", agent_environment)
        self.assertNotIn("GITHUB_WORKSPACE", agent_environment)
        command = agent_call.args[0]
        self.assertIn("--agent-mode=chat", command)
        self.assertIn("--mcp-default-locations=false", command)
        self.assertIn("junie-secret", command)

    def test_analysis_failure_writes_only_safe_diagnostic(self) -> None:
        collection = self.demo_collection()

        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            collection_file = root / "collection.json"
            prompt_file = root / "prompt.md"
            result_file = root / "analysis.json"
            collection_file.write_text(json.dumps(collection), encoding="utf-8")
            prompt_file.write_text("{{COLLECTION_JSON}}", encoding="utf-8")
            with patch(
                "scripts.junie_audit_workflow._junie_json_result",
                side_effect=WorkflowError("junie_analysis_timeout"),
            ):
                succeeded = run_analysis(
                    collection_path=collection_file,
                    prompt_path=prompt_file,
                    result_path=result_file,
                    workspace_directory=root / "workspace",
                    cache_directory=root / "cache",
                    extension_directory=root / "extensions",
                )
            outcome = json.loads(result_file.read_text(encoding="utf-8"))
            analysis_text = result_file.read_text(encoding="utf-8")

        self.assertFalse(succeeded)
        self.assertEqual("error", outcome["status"])
        self.assertEqual(["junie_analysis_timeout"], outcome["diagnostics"])
        self.assertNotIn("junie-secret", analysis_text)

    def test_workflow_isolates_collection_analysis_and_permissions(self) -> None:
        workflow = (ROOT / ".github/workflows/junie-audit.yml").read_text(
            encoding="utf-8"
        )
        collect_job, jobs_after_collect = workflow.split("\n  analyze:\n", 1)
        analyze_job, publisher_job = jobs_after_collect.split("\n  publish:\n", 1)

        self.assertIn("ref: ${{ github.sha }}", collect_job)
        self.assertIn("persist-credentials: false", collect_job)
        self.assertIn("contents: read", collect_job)
        self.assertIn("include-hidden-files: true", collect_job)
        self.assertNotIn("secrets.", collect_job)
        self.assertIn("permissions: {}", analyze_job)
        self.assertIn("environment: junie-audit", analyze_job)
        self.assertNotIn("actions/checkout@", analyze_job)
        self.assertIn("contents: read", publisher_job)
        self.assertIn("issues: write", publisher_job)
        self.assertIn("GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}", publisher_job)
        self.assertNotIn("AGENT_GITHUB_TOKEN", publisher_job)
        self.assertEqual(1, workflow.count("secrets.JUNIE_API_KEY"))
        for line in workflow.splitlines():
            if line.strip().startswith("uses:"):
                reference = line.split("@", 1)[1].split()[0]
                self.assertRegex(reference, r"^[0-9a-f]{40}$")


def collection_with_findings(
    home_audit: str | None = None,
    booking_audit: str | None = None,
    *,
    mode: str = "live",
) -> dict[str, Any]:
    if mode == "demo":
        return build_collection_summary(
            mode="demo",
            app_url="",
            report_directory=ROOT / "missing-reports",
            fixture_path=ROOT / "scripts/audit/fixtures/hexlet-demo.json",
            collection_outcome="skipped",
        )

    home_scores = {audit_id: [1, 1, 1] for audit_id in AUDIT_IDS}
    booking_scores = {audit_id: [1, 1, 1] for audit_id in AUDIT_IDS}
    if home_audit:
        home_scores[home_audit] = [0, 0, 1]
    if booking_audit:
        booking_scores[booking_audit] = [0, 0, 1]
    with tempfile.TemporaryDirectory() as temporary_directory:
        report_directory = Path(temporary_directory) / "reports"
        write_reports(
            report_directory,
            reports_for(home_scores=home_scores, booking_scores=booking_scores),
        )
        return build_collection_summary(
            mode="live",
            app_url=APP_URL,
            report_directory=report_directory,
        )


def analysis_for(collection: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "status": "complete",
        "summary": "Обнаружены повторяемые проблемы доступности.",
        "findings": [
            {
                "candidate_id": candidate["candidate_id"],
                "rationale": "Проверка завершилась неуспешно в двух из трёх запусков.",
                "action": "Проверьте соответствующие элементы и внесите доступное имя.",
            }
            for candidate in collection["candidates"]
        ],
        "diagnostics": [],
    }


class FakeIssuesAPI:
    def __init__(
        self,
        issues: list[dict[str, Any]] | None = None,
        *,
        list_error: str | None = None,
        create_error: str | None = None,
    ) -> None:
        self.issues = issues or []
        self.list_error = list_error
        self.create_error = create_error
        self.list_calls = 0
        self.created: list[dict[str, str]] = []

    def list_issues(self) -> list[dict[str, Any]]:
        self.list_calls += 1
        if self.list_error:
            raise WorkflowError(self.list_error)
        return self.issues

    def create_issue(self, title: str, body: str) -> dict[str, Any]:
        self.created.append({"title": title, "body": body})
        if self.create_error:
            raise WorkflowError(self.create_error)
        number = 200 + len(self.created)
        return {
            "number": number,
            "html_url": f"https://github.com/{REPOSITORY}/issues/{number}",
        }


class PaginatedIssuesAPI(GitHubAPI):
    def __init__(self, second_page: list[dict[str, Any]], next_url: str | None = None):
        super().__init__("test-token")
        self.second_page = second_page
        self.next_url = next_url or (
            "https://api.github.com/repos/"
            f"{REPOSITORY}/issues?state=all&per_page=100&page=2"
        )
        self.requests: list[tuple[str, str]] = []
        self.created: list[dict[str, str]] = []

    def request(
        self,
        method: str,
        path_or_url: str,
        payload: dict[str, Any] | None = None,
    ) -> tuple[Any, dict[str, str], int]:
        self.requests.append((method, path_or_url))
        if method == "GET" and len(self.requests) == 1:
            return (
                [],
                {"Link": f'<{self.next_url}>; rel="next"'},
                200,
            )
        if method == "GET":
            return self.second_page, {}, 200
        assert payload is not None
        self.created.append(payload)
        number = 300 + len(self.created)
        return (
            {
                "number": number,
                "html_url": f"https://github.com/{REPOSITORY}/issues/{number}",
            },
            {},
            201,
        )


class IssuePublicationTests(unittest.TestCase):
    def analysis(
        self,
        home_audit: str | None = None,
        booking_audit: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        collection = collection_with_findings(home_audit, booking_audit)
        return collection, analysis_for(collection)

    def test_two_different_findings_create_separate_issues(self) -> None:
        collection, analysis = self.analysis("image-alt", "button-name")
        api = FakeIssuesAPI()

        outcome = publish_findings(
            collection,
            analysis,
            "https://github.com/vamidojo/ai-for-developers-project-387/actions/runs/42/attempts/1",
            api,
        )

        self.assertEqual("issues_created", outcome["status"])
        self.assertEqual(2, len(api.created))
        self.assertNotEqual(
            build_issue_marker("live", APP_URL, "/", "image-alt"),
            build_issue_marker("live", APP_URL, "/booking", "button-name"),
        )

    def test_closed_duplicate_on_later_page_is_not_recreated(self) -> None:
        collection, analysis = self.analysis("image-alt")
        marker = build_issue_marker("live", APP_URL, "/", "image-alt")
        api = PaginatedIssuesAPI(
            [
                {
                    "number": 17,
                    "state": "closed",
                    "title": "Renamed after triage",
                    "body": f"Issue details\n{marker}\n",
                    "html_url": f"https://github.com/{REPOSITORY}/issues/17",
                }
            ]
        )

        outcome = publish_findings(collection, analysis, RUN_URL, api)

        self.assertEqual("known_findings", outcome["status"])
        self.assertEqual([], api.created)
        self.assertEqual(2, len(api.requests))
        self.assertIn("state=all", api.requests[0][1])
        self.assertIn("page=2", api.requests[1][1])
        self.assertEqual(17, outcome["issues"][0]["number"])

    def test_closed_duplicate_on_github_repository_id_cursor_page_is_not_recreated(
        self,
    ) -> None:
        collection, analysis = self.analysis("image-alt")
        marker = build_issue_marker("live", APP_URL, "/", "image-alt")
        api = PaginatedIssuesAPI(
            [
                {
                    "number": 17,
                    "state": "closed",
                    "title": "Renamed after triage",
                    "body": f"Issue details\n{marker}\n",
                    "html_url": f"https://github.com/{REPOSITORY}/issues/17",
                }
            ],
            next_url=(
                "https://api.github.com/repositories/1503743277/issues"
                "?state=all&per_page=100&after=cursor%3D%3D&page=2"
            ),
        )

        outcome = publish_findings(collection, analysis, RUN_URL, api)

        self.assertEqual("known_findings", outcome["status"])
        self.assertEqual([], api.created)
        self.assertEqual(2, len(api.requests))
        self.assertEqual(api.next_url, api.requests[1][1])
        self.assertEqual(17, outcome["issues"][0]["number"])

    def test_repository_id_cursor_without_page_number_is_accepted(self) -> None:
        collection, analysis = self.analysis("image-alt")
        marker = build_issue_marker("live", APP_URL, "/", "image-alt")
        api = PaginatedIssuesAPI(
            [
                {
                    "number": 17,
                    "state": "closed",
                    "title": "Renamed after triage",
                    "body": f"Issue details\n{marker}\n",
                    "html_url": f"https://github.com/{REPOSITORY}/issues/17",
                }
            ],
            next_url=(
                "https://api.github.com/repositories/1503743277/issues"
                "?state=all&per_page=100&after=cursor%3D%3D"
            ),
        )

        outcome = publish_findings(collection, analysis, RUN_URL, api)

        self.assertEqual("known_findings", outcome["status"])
        self.assertEqual([], api.created)
        self.assertEqual(17, outcome["issues"][0]["number"])

    def test_matching_title_without_marker_does_not_prevent_creation(self) -> None:
        collection, analysis = self.analysis("image-alt")
        api = FakeIssuesAPI(
            [
                {
                    "number": 17,
                    "state": "open",
                    "title": "Lighthouse: Изображения без альтернативного текста — Главная",
                    "body": "This title is not a stable issue key.",
                }
            ]
        )

        outcome = publish_findings(collection, analysis, RUN_URL, api)

        self.assertEqual("issues_created", outcome["status"])
        self.assertEqual(1, len(api.created))

    def test_pull_request_marker_is_not_a_duplicate_issue(self) -> None:
        collection, analysis = self.analysis("image-alt")
        marker = build_issue_marker("live", APP_URL, "/", "image-alt")
        api = FakeIssuesAPI(
            [{"number": 17, "pull_request": {}, "body": marker, "state": "open"}]
        )

        outcome = publish_findings(collection, analysis, RUN_URL, api)

        self.assertEqual("issues_created", outcome["status"])
        self.assertEqual(1, len(api.created))

    def test_demo_findings_are_marked_in_title_and_body(self) -> None:
        collection = collection_with_findings(mode="demo")
        analysis = analysis_for(collection)
        api = FakeIssuesAPI()

        publish_findings(collection, analysis, RUN_URL, api)

        self.assertIn("[УЧЕБНОЕ]", api.created[0]["title"])
        self.assertIn("[УЧЕБНОЕ]", api.created[0]["body"])
        self.assertIn("hexlet-demo", api.created[0]["body"])

    def test_issue_body_escapes_markdown_from_agent_text(self) -> None:
        collection, analysis = self.analysis("image-alt")
        analysis["findings"][0]["rationale"] = "# Untrusted heading"
        api = FakeIssuesAPI()

        publish_findings(collection, analysis, RUN_URL, api)

        self.assertIn(r"\# Untrusted heading", api.created[0]["body"])

    def test_marker_separates_mode_environment_page_and_audit(self) -> None:
        markers = {
            build_issue_marker("live", APP_URL, "/", "image-alt"),
            build_issue_marker("demo", "hexlet-demo", "/", "image-alt"),
            build_issue_marker("live", "https://other.example.org", "/", "image-alt"),
            build_issue_marker("live", APP_URL, "/booking", "image-alt"),
            build_issue_marker("live", APP_URL, "/", "button-name"),
        }

        self.assertEqual(5, len(markers))

    def test_issue_read_failure_stops_before_post(self) -> None:
        collection, analysis = self.analysis("image-alt")
        api = FakeIssuesAPI(list_error="github_issue_read_failed")

        outcome = publish_findings(collection, analysis, RUN_URL, api)

        self.assertEqual("publication_error", outcome["status"])
        self.assertEqual([], api.created)

    def test_clean_or_failed_analysis_never_calls_github_api(self) -> None:
        clean_collection = collection_with_findings()
        clean_analysis = analysis_for(clean_collection)
        failed_collection, failed_analysis = self.analysis("image-alt")
        failed_analysis["status"] = "error"
        failed_analysis["diagnostics"] = ["junie_analysis_timeout"]

        clean_api = FakeIssuesAPI(list_error="unexpected_api_call")
        failed_api = FakeIssuesAPI(list_error="unexpected_api_call")

        clean_outcome = publish_findings(
            clean_collection, clean_analysis, RUN_URL, clean_api
        )
        failed_outcome = publish_findings(
            failed_collection, failed_analysis, RUN_URL, failed_api
        )

        self.assertEqual("clean", clean_outcome["status"])
        self.assertEqual("analysis_failed", failed_outcome["status"])
        self.assertEqual(0, clean_api.list_calls)
        self.assertEqual(0, failed_api.list_calls)

    def test_prepare_cli_writes_readiness_without_a_github_token(self) -> None:
        collection, analysis = self.analysis("image-alt")
        expected_outcome, should_publish = prepare_publication(
            collection, analysis, RUN_URL
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            collection_file = root / "collection.json"
            analysis_file = root / "analysis.json"
            outcome_file = root / "outcome.json"
            github_output_file = root / "github-output"
            collection_file.write_text(json.dumps(collection), encoding="utf-8")
            analysis_file.write_text(json.dumps(analysis), encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/junie_audit_workflow.py"),
                    "prepare-publication",
                    "--collection-file",
                    str(collection_file),
                    "--analysis-file",
                    str(analysis_file),
                    "--outcome-file",
                    str(outcome_file),
                    "--run-id",
                    "42",
                    "--run-attempt",
                    "1",
                    "--github-output-file",
                    str(github_output_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            outcome = json.loads(outcome_file.read_text(encoding="utf-8"))
            github_output = github_output_file.read_text(encoding="utf-8")

        self.assertEqual(0, result.returncode)
        self.assertEqual("prepared", outcome["status"])
        self.assertEqual(expected_outcome["status"], outcome["status"])
        self.assertTrue(should_publish)
        self.assertEqual("should_publish=true\n", github_output)

    def test_incomplete_publisher_outcome_is_failed_and_summary_lists_issue(
        self,
    ) -> None:
        collection, analysis = self.analysis("image-alt")
        api = FakeIssuesAPI()
        outcome = publish_findings(collection, analysis, RUN_URL, api)

        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            outcome_file = root / "outcome.json"
            summary_file = root / "step-summary.md"
            outcome_file.write_text(
                json.dumps(
                    {
                        **outcome,
                        "status": "prepared",
                        "summary": "Publication step has not completed.",
                        "issues": [],
                    }
                ),
                encoding="utf-8",
            )
            ensured = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/junie_audit_workflow.py"),
                    "ensure-publication-outcome",
                    "--outcome-file",
                    str(outcome_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            failed_outcome = json.loads(outcome_file.read_text(encoding="utf-8"))
            outcome_file.write_text(json.dumps(outcome), encoding="utf-8")
            rendered = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/junie_audit_workflow.py"),
                    "render-summary",
                    "--outcome-file",
                    str(outcome_file),
                    "--summary-file",
                    str(summary_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            summary = summary_file.read_text(encoding="utf-8")

        self.assertEqual(0, ensured.returncode)
        self.assertEqual("publication_error", failed_outcome["status"])
        self.assertEqual(["publisher_step_incomplete"], failed_outcome["diagnostics"])
        self.assertEqual(0, rendered.returncode)
        self.assertIn("Issue [201]", summary)
        self.assertIn("home:image-alt", summary)

    def test_uncertain_create_result_stops_without_blind_retry(self) -> None:
        collection, analysis = self.analysis("image-alt", "button-name")
        api = FakeIssuesAPI(create_error="github_create_result_unknown")

        outcome = publish_findings(collection, analysis, RUN_URL, api)

        self.assertEqual("create_result_unknown", outcome["status"])
        self.assertEqual(1, len(api.created))
        self.assertEqual([], outcome["issues"])

    def test_invalid_pagination_url_stops_before_post(self) -> None:
        collection, analysis = self.analysis("image-alt")
        api = PaginatedIssuesAPI(
            [], next_url="https://attacker.example.org/repos/issues?page=2"
        )

        outcome = publish_findings(collection, analysis, RUN_URL, api)

        self.assertEqual("publication_error", outcome["status"])
        self.assertEqual([], api.created)

    def test_invalid_repository_id_cursor_parameters_stop_before_post(self) -> None:
        invalid_urls = (
            "https://api.github.com/repositories/123/issues"
            "?state=all&per_page=100&after=cursor&page=2",
            "https://api.github.com/repositories/1503743277/issues"
            "?state=all&per_page=100&page=3",
            "https://api.github.com/repositories/1503743277/issues"
            "?state=all&per_page=100",
            "https://api.github.com/repositories/1503743277/issues"
            "?state=all&per_page=100&after=&page=2",
            "https://api.github.com/repositories/1503743277/issues"
            "?state=all&per_page=100&after=first&after=second&page=2",
        )

        for next_url in invalid_urls:
            with self.subTest(next_url=next_url):
                collection, analysis = self.analysis("image-alt")
                api = PaginatedIssuesAPI([], next_url=next_url)

                outcome = publish_findings(collection, analysis, RUN_URL, api)

                self.assertEqual("publication_error", outcome["status"])
                self.assertEqual([], api.created)

    def test_incomplete_pagination_response_stops_before_post(self) -> None:
        collection, analysis = self.analysis("image-alt")
        api = PaginatedIssuesAPI({"error": "malformed page"})

        outcome = publish_findings(collection, analysis, RUN_URL, api)

        self.assertEqual("publication_error", outcome["status"])
        self.assertEqual([], api.created)


if __name__ == "__main__":
    unittest.main()
