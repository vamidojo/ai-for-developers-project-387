#!/usr/bin/env python3
"""Collect and validate Lighthouse measurements for the scheduled audit."""

from __future__ import annotations

import argparse
import base64
import ipaddress
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SCRIPT_DIRECTORY = Path(__file__).resolve().parent
if str(SCRIPT_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIRECTORY))

from junie_cli_policy import PolicyError, install_readonly_allowlist

AUDIT_IDS = ("image-alt", "button-name", "link-name")
HTTP_STATUS_AUDIT_ID = "http-status-code"
EXPECTED_PAGES = ("/", "/booking")
EXPECTED_RUNS = 3
DEMO_ORIGIN = "https://hexlet-demo.invalid"
SCHEMA_VERSION = 1
ANALYSIS_SCHEMA_VERSION = 1
MAX_ANALYSIS_TEXT_LENGTH = 500
MAX_JUNIE_OUTPUT_LENGTH = 50_000
JUNIE_CLI_VERSION = "26.12.2"
JUNIE_CLI_BUILD = "4327.8"
JUNIE_MODEL = "gpt-6.1-terra"
REPOSITORY = "vamidojo/ai-for-developers-project-387"
GITHUB_REPOSITORY_ID = "1503743277"
GITHUB_API_ROOT = "https://api.github.com"
MAX_GITHUB_PAGES = 1_000
MAX_GITHUB_RESPONSE_BYTES = 2_000_000
PUBLISH_SCHEMA_VERSION = 1
AUDIT_LABELS = {
    "image-alt": "Изображения без альтернативного текста",
    "button-name": "Кнопки без доступного имени",
    "link-name": "Ссылки без доступного имени",
}
COLLECTION_DIAGNOSTICS = {
    "invalid_mode",
    "invalid_app_url",
    "lighthouse_collection_failed",
    "no_lighthouse_reports",
    "invalid_report_json",
    "demo_fixture_missing",
    "demo_fixture_invalid",
    "incomplete_report_set",
    "invalid_report_schema",
    "lighthouse_runtime_error",
    "invalid_report_url",
    "unexpected_requested_url",
    "unexpected_final_url",
    "incomplete_audit_data",
    "http_status_error",
    "invalid_binary_score",
}
ANALYSIS_DIAGNOSTICS = {
    "invalid_collection_json",
    "invalid_collection_schema",
    "invalid_collection_status",
    "invalid_collection_environment",
    "invalid_collection_mode",
    "invalid_collection_measurements",
    "invalid_collection_candidate",
    "invalid_collection_measurement",
    "incomplete_collection_measurements",
    "collection_candidates_do_not_match_measurements",
    "invalid_analysis_schema",
    "invalid_analysis_summary",
    "invalid_analysis_findings",
    "invalid_analysis_finding",
    "invalid_analysis_rationale",
    "invalid_analysis_action",
    "unknown_analysis_candidate",
    "incomplete_analysis_candidates",
    "analysis_prompt_unavailable",
    "invalid_analysis_prompt",
    "github_credentials_available_to_junie",
    "junie_api_key_missing",
    "junie_pin_mismatch",
    "junie_workspace_inside_checkout",
    "junie_workspace_already_exists",
    "junie_workspace_setup_failed",
    "junie_temp_path_exists",
    "junie_cli_unavailable",
    "junie_cli_version_mismatch",
    "junie_readonly_policy_failed",
    "junie_analysis_timeout",
    "junie_analysis_failed",
    "junie_output_exceeds_limit",
    "invalid_junie_output",
}


class WorkflowError(Exception):
    """Collection inputs do not satisfy the trusted audit contract."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def normalize_app_url(value: str) -> str:
    if (
        not value
        or value != value.strip()
        or any(character.isspace() for character in value)
    ):
        raise WorkflowError("invalid_app_url")
    if "?" in value or "#" in value or "\\" in value:
        raise WorkflowError("invalid_app_url")

    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as error:
        raise WorkflowError("invalid_app_url") from error

    hostname = parsed.hostname
    if (
        parsed.scheme.casefold() != "https"
        or not parsed.netloc
        or parsed.netloc.endswith(":")
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or not hostname
        or port == 0
    ):
        raise WorkflowError("invalid_app_url")

    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        try:
            ascii_hostname = hostname.encode("idna").decode("ascii").casefold()
        except UnicodeError as error:
            raise WorkflowError("invalid_app_url") from error
        if (
            hostname.endswith(".")
            or not re.fullmatch(
                r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
                r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",
                ascii_hostname,
            )
            or ascii_hostname.split(".")[-1]
            in {"example", "invalid", "localhost", "local", "test"}
            or not any(
                character.isalpha() for character in ascii_hostname.split(".")[-1]
            )
        ):
            raise WorkflowError("invalid_app_url")
        normalized_host = ascii_hostname
    else:
        if not address.is_global:
            raise WorkflowError("invalid_app_url")
        normalized_host = (
            f"[{address.compressed}]" if address.version == 6 else str(address)
        )

    normalized_port = f":{port}" if port is not None and port != 443 else ""
    return f"https://{normalized_host}{normalized_port}"


def _canonical_report_url(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise WorkflowError("invalid_report_url")
    if "?" in value or "#" in value or "\\" in value:
        raise WorkflowError("invalid_report_url")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as error:
        raise WorkflowError("invalid_report_url") from error
    if (
        parsed.scheme.casefold() != "https"
        or not parsed.hostname
        or parsed.netloc.endswith(":")
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or port == 0
    ):
        raise WorkflowError("invalid_report_url")
    try:
        hostname = parsed.hostname.encode("idna").decode("ascii").casefold()
    except UnicodeError as error:
        raise WorkflowError("invalid_report_url") from error
    host = f"[{hostname}]" if ":" in hostname else hostname
    normalized_port = f":{port}" if port is not None and port != 443 else ""
    path = parsed.path or "/"
    return f"https://{host}{normalized_port}{path}"


def _read_json(path: Path, diagnostic: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise WorkflowError(diagnostic) from error


def _load_reports(
    mode: str,
    report_directory: Path,
    fixture_path: Path | None,
) -> list[Any]:
    if mode == "demo":
        if fixture_path is None:
            raise WorkflowError("demo_fixture_missing")
        fixture = _read_json(fixture_path, "demo_fixture_invalid")
        if not isinstance(fixture, dict) or fixture.get("fixture_version") != 1:
            raise WorkflowError("demo_fixture_invalid")
        reports = fixture.get("reports")
        if not isinstance(reports, list):
            raise WorkflowError("demo_fixture_invalid")
        return reports

    if not report_directory.is_dir():
        raise WorkflowError("no_lighthouse_reports")
    report_files = sorted(report_directory.glob("lhr-*.json"))
    if not report_files:
        raise WorkflowError("no_lighthouse_reports")
    reports = [_read_json(path, "invalid_report_json") for path in report_files]
    if len(report_files) != len(EXPECTED_PAGES) * EXPECTED_RUNS:
        raise WorkflowError("incomplete_report_set")
    return reports


def _audit_score(audits: Any, audit_id: str) -> int | None:
    if not isinstance(audits, dict):
        raise WorkflowError("incomplete_audit_data")
    audit = audits.get(audit_id)
    if not isinstance(audit, dict) or "score" not in audit:
        raise WorkflowError("incomplete_audit_data")

    score = audit.get("score")
    display_mode = audit.get("scoreDisplayMode")
    if display_mode == "notApplicable" or score is None or display_mode != "binary":
        return None
    if (
        isinstance(score, bool)
        or not isinstance(score, (int, float))
        or (isinstance(score, float) and not math.isfinite(score))
        or score not in (0, 1)
    ):
        raise WorkflowError("invalid_binary_score")
    return int(score)


def _normalize_reports(
    reports: list[Any],
    origin: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    expected_urls = {f"{origin}{page}": page for page in EXPECTED_PAGES}
    scores_by_page = {
        page: {audit_id: [] for audit_id in AUDIT_IDS} for page in EXPECTED_PAGES
    }
    counts = dict.fromkeys(EXPECTED_PAGES, 0)

    for report in reports:
        if not isinstance(report, dict):
            raise WorkflowError("invalid_report_schema")
        if report.get("runtimeError"):
            raise WorkflowError("lighthouse_runtime_error")

        requested_url = _canonical_report_url(report.get("requestedUrl"))
        page = expected_urls.get(requested_url)
        if page is None:
            raise WorkflowError("unexpected_requested_url")
        if _canonical_report_url(report.get("finalDisplayedUrl")) != requested_url:
            raise WorkflowError("unexpected_final_url")

        counts[page] += 1
        if counts[page] > EXPECTED_RUNS:
            raise WorkflowError("incomplete_report_set")
        status_score = _audit_score(report.get("audits"), HTTP_STATUS_AUDIT_ID)
        if status_score != 1:
            raise WorkflowError("http_status_error")
        for audit_id in AUDIT_IDS:
            scores_by_page[page][audit_id].append(
                _audit_score(report.get("audits"), audit_id)
            )

    if any(count != EXPECTED_RUNS for count in counts.values()):
        raise WorkflowError("incomplete_report_set")

    measurements = []
    candidates = []
    for page in EXPECTED_PAGES:
        page_name = "home" if page == "/" else page.strip("/").replace("/", "-")
        for audit_id in AUDIT_IDS:
            scores = sorted(
                scores_by_page[page][audit_id],
                key=lambda score: 2 if score is None else score,
            )
            failure_count = scores.count(0)
            measurement = {
                "candidate_id": f"{page_name}:{audit_id}",
                "page": page,
                "audit_id": audit_id,
                "scores": scores,
                "run_count": EXPECTED_RUNS,
                "failure_count": failure_count,
                "confirmed": failure_count >= 2,
            }
            measurements.append(measurement)
            if measurement["confirmed"]:
                candidates.append(
                    {
                        key: value
                        for key, value in measurement.items()
                        if key != "confirmed"
                    }
                )
    return measurements, candidates


def build_collection_summary(
    *,
    mode: str,
    app_url: str,
    report_directory: Path,
    fixture_path: Path | None = None,
    collection_outcome: str = "success",
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "mode": mode,
        "environment": "hexlet-demo" if mode == "demo" else None,
        "status": "unavailable",
        "pages": list(EXPECTED_PAGES),
        "measurements": [],
        "candidates": [],
        "diagnostics": [],
    }
    try:
        if mode not in {"live", "demo"}:
            raise WorkflowError("invalid_mode")
        if mode == "live":
            origin = normalize_app_url(app_url)
            summary["environment"] = origin
            if collection_outcome != "success":
                raise WorkflowError("lighthouse_collection_failed")
        else:
            origin = DEMO_ORIGIN

        reports = _load_reports(mode, report_directory, fixture_path)
        measurements, candidates = _normalize_reports(reports, origin)
        summary["measurements"] = measurements
        summary["candidates"] = candidates
        summary["status"] = "ready"
    except WorkflowError as error:
        summary["diagnostics"] = [error.code]
    return summary


def validate_collection_input(raw_collection: Any) -> dict[str, Any]:
    expected_keys = {
        "schema_version",
        "mode",
        "environment",
        "status",
        "pages",
        "measurements",
        "candidates",
        "diagnostics",
    }
    if not isinstance(raw_collection, dict) or set(raw_collection) != expected_keys:
        raise WorkflowError("invalid_collection_schema")
    if (
        type(raw_collection.get("schema_version")) is not int
        or raw_collection.get("schema_version") != SCHEMA_VERSION
        or raw_collection.get("status") != "ready"
        or raw_collection.get("pages") != list(EXPECTED_PAGES)
        or raw_collection.get("diagnostics") != []
    ):
        raise WorkflowError("invalid_collection_status")

    mode = raw_collection.get("mode")
    environment = raw_collection.get("environment")
    if mode == "demo":
        if environment != "hexlet-demo":
            raise WorkflowError("invalid_collection_environment")
    elif mode == "live":
        if (
            not isinstance(environment, str)
            or normalize_app_url(environment) != environment
        ):
            raise WorkflowError("invalid_collection_environment")
    else:
        raise WorkflowError("invalid_collection_mode")

    raw_measurements = raw_collection.get("measurements")
    if not isinstance(raw_measurements, list) or len(raw_measurements) != len(
        EXPECTED_PAGES
    ) * len(AUDIT_IDS):
        raise WorkflowError("invalid_collection_measurements")

    expected_ids = {
        f"{'home' if page == '/' else page.strip('/').replace('/', '-')}:{audit_id}"
        for page in EXPECTED_PAGES
        for audit_id in AUDIT_IDS
    }
    measurements_by_id: dict[str, dict[str, Any]] = {}
    measurement_keys = {
        "candidate_id",
        "page",
        "audit_id",
        "scores",
        "run_count",
        "failure_count",
        "confirmed",
    }
    for measurement in raw_measurements:
        if not isinstance(measurement, dict) or set(measurement) != measurement_keys:
            raise WorkflowError("invalid_collection_measurements")
        page = measurement.get("page")
        audit_id = measurement.get("audit_id")
        if page not in EXPECTED_PAGES or audit_id not in AUDIT_IDS:
            raise WorkflowError("invalid_collection_candidate")
        candidate_id = (
            f"{'home' if page == '/' else page.strip('/').replace('/', '-')}:{audit_id}"
        )
        scores = measurement.get("scores")
        if (
            measurement.get("candidate_id") != candidate_id
            or candidate_id not in expected_ids
            or candidate_id in measurements_by_id
            or not isinstance(scores, list)
            or len(scores) != EXPECTED_RUNS
            or any(
                (score is not None and type(score) is not int)
                or score not in (0, 1, None)
                for score in scores
            )
            or type(measurement.get("run_count")) is not int
            or measurement["run_count"] != EXPECTED_RUNS
        ):
            raise WorkflowError("invalid_collection_measurement")
        failure_count = scores.count(0)
        confirmed = failure_count >= 2
        if (
            type(measurement.get("failure_count")) is not int
            or measurement["failure_count"] != failure_count
            or type(measurement.get("confirmed")) is not bool
            or measurement["confirmed"] is not confirmed
        ):
            raise WorkflowError("invalid_collection_measurement")
        measurements_by_id[candidate_id] = measurement

    if set(measurements_by_id) != expected_ids:
        raise WorkflowError("incomplete_collection_measurements")

    expected_candidates = [
        {key: value for key, value in measurement.items() if key != "confirmed"}
        for measurement in raw_measurements
        if measurement["confirmed"]
    ]
    raw_candidates = raw_collection.get("candidates")
    if raw_candidates != expected_candidates:
        raise WorkflowError("collection_candidates_do_not_match_measurements")
    return raw_collection


def _validate_agent_text(value: Any, label: str, max_length: int) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > max_length
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
        or any(character in value for character in "@<>`")
        or value.startswith("/")
        or re.search(r"/junie\b", value, re.IGNORECASE)
        or re.search(r"https?://|www\.|mailto:|\[[^\]]+\]\(", value, re.IGNORECASE)
    ):
        raise WorkflowError(f"invalid_analysis_{label}")
    return value


def validate_analysis_result(
    raw_result: Any, collection: dict[str, Any]
) -> dict[str, Any]:
    trusted_collection = validate_collection_input(collection)
    if not isinstance(raw_result, dict) or set(raw_result) != {"summary", "findings"}:
        raise WorkflowError("invalid_analysis_schema")
    summary = _validate_agent_text(
        raw_result.get("summary"), "summary", MAX_ANALYSIS_TEXT_LENGTH
    )
    raw_findings = raw_result.get("findings")
    candidates = trusted_collection["candidates"]
    if not isinstance(raw_findings, list) or len(raw_findings) != len(candidates):
        raise WorkflowError("invalid_analysis_findings")

    candidates_by_id = {
        candidate["candidate_id"]: candidate for candidate in candidates
    }
    seen: set[str] = set()
    findings_by_id: dict[str, dict[str, str]] = {}
    for finding in raw_findings:
        if not isinstance(finding, dict) or set(finding) != {
            "candidate_id",
            "rationale",
            "action",
        }:
            raise WorkflowError("invalid_analysis_finding")
        candidate_id = finding.get("candidate_id")
        if (
            not isinstance(candidate_id, str)
            or candidate_id not in candidates_by_id
            or candidate_id in seen
        ):
            raise WorkflowError("unknown_analysis_candidate")
        seen.add(candidate_id)
        findings_by_id[candidate_id] = {
            "candidate_id": candidate_id,
            "rationale": _validate_agent_text(
                finding.get("rationale"), "rationale", MAX_ANALYSIS_TEXT_LENGTH
            ),
            "action": _validate_agent_text(
                finding.get("action"), "action", MAX_ANALYSIS_TEXT_LENGTH
            ),
        }

    if seen != set(candidates_by_id):
        raise WorkflowError("incomplete_analysis_candidates")
    return {
        "summary": summary,
        "findings": [
            findings_by_id[candidate["candidate_id"]] for candidate in candidates
        ],
    }


def _junie_child_environment() -> tuple[str, str, dict[str, str]]:
    if {"GH_TOKEN", "GITHUB_TOKEN", "AGENT_GITHUB_TOKEN"}.intersection(os.environ):
        raise WorkflowError("github_credentials_available_to_junie")
    api_key = os.environ.get("JUNIE_API_KEY", "")
    if not api_key:
        raise WorkflowError("junie_api_key_missing")
    version = os.environ.get("JUNIE_CLI_VERSION", JUNIE_CLI_VERSION)
    build = os.environ.get("JUNIE_CLI_BUILD", JUNIE_CLI_BUILD)
    model = os.environ.get("JUNIE_MODEL", JUNIE_MODEL)
    if version != JUNIE_CLI_VERSION or build != JUNIE_CLI_BUILD or model != JUNIE_MODEL:
        raise WorkflowError("junie_pin_mismatch")

    environment = os.environ.copy()
    for key in tuple(environment):
        if key.startswith(("GITHUB_", "ACTIONS_", "RUNNER_")) or key in {
            "JUNIE_API_KEY",
            "GH_TOKEN",
            "AGENT_GITHUB_TOKEN",
        }:
            environment.pop(key, None)
    return api_key, model, environment


def _junie_json_result(
    prompt: str,
    collection: dict[str, Any],
    workspace_directory: Path,
    cache_directory: Path,
    extension_directory: Path,
) -> dict[str, Any]:
    api_key, model, environment = _junie_child_environment()
    workspace = workspace_directory.resolve()
    cache = cache_directory.resolve()
    extensions = extension_directory.resolve()
    trusted_roots = [Path(__file__).resolve().parent]
    workspace_value = os.environ.get("GITHUB_WORKSPACE")
    if workspace_value:
        trusted_roots.append(Path(workspace_value).resolve())
    if any(
        path == root or path.is_relative_to(root)
        for path in (workspace, cache, extensions)
        for root in trusted_roots
    ):
        raise WorkflowError("junie_workspace_inside_checkout")
    if workspace.exists():
        raise WorkflowError("junie_workspace_already_exists")
    if cache.exists() or extensions.exists():
        raise WorkflowError("junie_temp_path_exists")
    try:
        workspace.mkdir(parents=True, mode=0o700)
        workspace.chmod(0o500)
        cache.mkdir(parents=True, mode=0o700)
        cache.chmod(0o700)
        extensions.mkdir(parents=True, mode=0o500)
        extensions.chmod(0o500)
    except OSError as error:
        raise WorkflowError("junie_workspace_setup_failed") from error

    try:
        version = subprocess.run(
            ["junie", "--version"],
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
            env=environment,
            cwd=workspace,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise WorkflowError("junie_cli_unavailable") from error
    if version.returncode != 0 or version.stdout.strip() != (
        f"Junie version: {JUNIE_CLI_VERSION} ({JUNIE_CLI_BUILD})"
    ):
        raise WorkflowError("junie_cli_version_mismatch")

    try:
        install_readonly_allowlist()
    except PolicyError as error:
        raise WorkflowError("junie_readonly_policy_failed") from error

    task = [
        "junie",
        "--auth",
        api_key,
        "--model",
        model,
        "--effort",
        "low",
        "--agent-mode=chat",
        "--trust-project",
        "--config-default-locations=false",
        "--model-default-locations=false",
        "--mcp-default-locations=false",
        "--skill-default-locations=false",
        "--command-default-location=false",
        "--agent-default-location=false",
        "--extensions-default-location",
        str(extension_directory),
        "--skip-update-check",
        "--max-steps=12",
        "--cache-dir",
        str(cache_directory),
        "--project",
        str(workspace),
        "--output-format",
        "json",
        "--task",
        prompt,
    ]
    try:
        process = subprocess.run(
            task,
            capture_output=True,
            text=True,
            check=False,
            timeout=360,
            env=environment,
            cwd=workspace,
        )
    except subprocess.TimeoutExpired as error:
        raise WorkflowError("junie_analysis_timeout") from error
    except OSError as error:
        raise WorkflowError("junie_cli_unavailable") from error
    if process.returncode != 0:
        raise WorkflowError("junie_analysis_failed")
    if len(process.stdout) > MAX_JUNIE_OUTPUT_LENGTH:
        raise WorkflowError("junie_output_exceeds_limit")
    try:
        envelope = json.loads(process.stdout)
        result_text = envelope.get("result") if isinstance(envelope, dict) else None
        if (
            not isinstance(result_text, str)
            or len(result_text) > MAX_JUNIE_OUTPUT_LENGTH
        ):
            raise WorkflowError("invalid_junie_output")
        raw_result = json.loads(result_text)
    except json.JSONDecodeError as error:
        raise WorkflowError("invalid_junie_output") from error
    return validate_analysis_result(raw_result, collection)


def run_analysis(
    collection_path: Path,
    prompt_path: Path,
    result_path: Path,
    workspace_directory: Path,
    cache_directory: Path,
    extension_directory: Path,
) -> bool:
    outcome: dict[str, Any] = {
        "schema_version": ANALYSIS_SCHEMA_VERSION,
        "status": "error",
        "summary": None,
        "findings": [],
        "diagnostics": [],
    }
    try:
        collection = validate_collection_input(
            _read_json(collection_path, "invalid_collection_json")
        )
        if not collection["candidates"]:
            validated = {
                "summary": "Подтверждённых находок Lighthouse нет.",
                "findings": [],
            }
        else:
            try:
                prompt_template = prompt_path.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as error:
                raise WorkflowError("analysis_prompt_unavailable") from error
            if prompt_template.count("{{COLLECTION_JSON}}") != 1:
                raise WorkflowError("invalid_analysis_prompt")
            prompt_data = {
                "mode": collection["mode"],
                "measurements": collection["measurements"],
                "candidates": collection["candidates"],
            }
            prompt = prompt_template.replace(
                "{{COLLECTION_JSON}}",
                json.dumps(prompt_data, ensure_ascii=False, separators=(",", ":")),
            )
            validated = _junie_json_result(
                prompt,
                collection,
                workspace_directory,
                cache_directory,
                extension_directory,
            )
        outcome.update(
            {
                "status": "complete",
                "summary": validated["summary"],
                "findings": validated["findings"],
            }
        )
    except WorkflowError as error:
        outcome["diagnostics"] = [error.code]

    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(
        json.dumps(outcome, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return outcome["status"] == "complete"


def build_issue_marker(mode: str, environment: str, page: str, audit_id: str) -> str:
    if mode == "live":
        if normalize_app_url(environment) != environment:
            raise WorkflowError("invalid_issue_environment")
    elif mode == "demo":
        if environment != "hexlet-demo":
            raise WorkflowError("invalid_issue_environment")
    else:
        raise WorkflowError("invalid_issue_mode")
    if page not in EXPECTED_PAGES or audit_id not in AUDIT_IDS:
        raise WorkflowError("invalid_issue_key")
    key = json.dumps(
        [mode, environment, page, audit_id], ensure_ascii=True, separators=(",", ":")
    )
    encoded_key = base64.urlsafe_b64encode(key.encode("utf-8")).decode("ascii")
    return f"<!-- junie-audit:v1:{encoded_key.rstrip('=')} -->"


def build_run_url(run_id: int, run_attempt: int) -> str:
    if (
        isinstance(run_id, bool)
        or not isinstance(run_id, int)
        or run_id < 1
        or isinstance(run_attempt, bool)
        or not isinstance(run_attempt, int)
        or run_attempt < 1
    ):
        raise WorkflowError("invalid_run_reference")
    return (
        f"https://github.com/{REPOSITORY}/actions/runs/{run_id}/attempts/{run_attempt}"
    )


def _validate_run_url(value: Any) -> str:
    if not isinstance(value, str):
        raise WorkflowError("invalid_run_url")
    parsed = urlsplit(value)
    expected_path = re.compile(
        rf"^/{re.escape(REPOSITORY)}/actions/runs/[1-9][0-9]*/attempts/[1-9][0-9]*$"
    )
    if (
        parsed.scheme != "https"
        or parsed.hostname != "github.com"
        or parsed.netloc != "github.com"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port is not None
        or parsed.query
        or parsed.fragment
        or not expected_path.fullmatch(parsed.path)
    ):
        raise WorkflowError("invalid_run_url")
    return value


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(
        self,
        request: Request,
        file: Any,
        code: int,
        message: str,
        headers: Any,
        new_url: str,
    ) -> None:
        return None


class GitHubAPI:
    def __init__(self, token: str, repository: str = REPOSITORY) -> None:
        if (
            not token
            or not token.strip()
            or "\n" in token
            or "\r" in token
            or repository.casefold() != REPOSITORY.casefold()
        ):
            raise WorkflowError("invalid_github_api_configuration")
        self.token = token.strip()
        self.repository = REPOSITORY
        self.api_root = GITHUB_API_ROOT

    def request(
        self,
        method: str,
        path_or_url: str,
        payload: dict[str, Any] | None = None,
    ) -> tuple[Any, dict[str, str], int]:
        normalized_method = method.upper()
        if normalized_method not in {"GET", "POST"}:
            raise WorkflowError("unsupported_github_api_method")
        if path_or_url.startswith("https://"):
            try:
                parsed = urlsplit(path_or_url)
                port = parsed.port
            except ValueError as error:
                raise WorkflowError("invalid_github_pagination_url") from error
            if (
                parsed.scheme != "https"
                or parsed.hostname != "api.github.com"
                or parsed.username is not None
                or parsed.password is not None
                or port not in {None, 443}
                or parsed.fragment
            ):
                raise WorkflowError("invalid_github_pagination_url")
            url = path_or_url
        elif path_or_url.startswith(f"/repos/{self.repository}/issues"):
            url = f"{self.api_root}{path_or_url}"
        else:
            raise WorkflowError("invalid_github_api_path")

        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "junie-lighthouse-audit",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = Request(url, data=data, method=normalized_method, headers=headers)
        try:
            with build_opener(_NoRedirectHandler()).open(
                request, timeout=20
            ) as response:
                raw = response.read(MAX_GITHUB_RESPONSE_BYTES + 1)
                if len(raw) > MAX_GITHUB_RESPONSE_BYTES:
                    raise WorkflowError(
                        "github_create_result_unknown"
                        if normalized_method == "POST"
                        else "github_issue_read_failed"
                    )
                body = json.loads(raw) if raw else None
                return body, dict(response.headers.items()), response.status
        except HTTPError as error:
            if normalized_method == "POST":
                diagnostic = (
                    "github_create_result_unknown"
                    if error.code >= 500 or 300 <= error.code < 400
                    else "github_create_rejected"
                )
                raise WorkflowError(diagnostic) from error
            raise WorkflowError("github_issue_read_failed") from error
        except (
            OSError,
            URLError,
            TimeoutError,
            json.JSONDecodeError,
            UnicodeError,
        ) as error:
            diagnostic = (
                "github_create_result_unknown"
                if normalized_method == "POST"
                else "github_issue_read_failed"
            )
            raise WorkflowError(diagnostic) from error

    @staticmethod
    def _header(headers: dict[str, str], name: str) -> str:
        return next(
            (
                value
                for key, value in headers.items()
                if key.casefold() == name.casefold()
            ),
            "",
        )

    def _next_page_url(self, link_header: str, expected_page: int) -> str | None:
        if not link_header:
            return None
        next_url = None
        for segment in link_header.split(","):
            match = re.fullmatch(
                r'\s*<([^<>]+)>\s*;\s*rel="([^"\s]+)"(?:\s*;.*)?', segment
            )
            if match is None:
                raise WorkflowError("invalid_github_pagination")
            if match.group(2) == "next":
                if next_url is not None:
                    raise WorkflowError("invalid_github_pagination")
                next_url = match.group(1)
        if next_url is None:
            return None

        try:
            parsed = urlsplit(next_url)
            port = parsed.port
            query = parse_qs(
                parsed.query, keep_blank_values=True, strict_parsing=True
            )
        except ValueError as error:
            raise WorkflowError("invalid_github_pagination") from error
        expected_paths = {
            f"/repos/{self.repository}/issues",
            f"/repositories/{GITHUB_REPOSITORY_ID}/issues",
        }
        allowed_parameters = {"state", "per_page", "page", "after"}
        if (
            parsed.scheme != "https"
            or parsed.hostname != "api.github.com"
            or parsed.username is not None
            or parsed.password is not None
            or port not in {None, 443}
            or parsed.path not in expected_paths
            or parsed.fragment
            or set(query) - allowed_parameters
            or not {"state", "per_page"}.issubset(query)
            or query.get("state") != ["all"]
            or query.get("per_page") != ["100"]
            or not ("page" in query or "after" in query)
            or ("page" in query and query["page"] != [str(expected_page)])
            or (
                "after" in query
                and (len(query["after"]) != 1 or not query["after"][0])
            )
            or any(len(values) != 1 for values in query.values())
        ):
            raise WorkflowError("invalid_github_pagination")
        return next_url

    def list_issues(self) -> list[dict[str, Any]]:
        url = f"/repos/{self.repository}/issues?state=all&per_page=100"
        current_page = 1
        visited: set[str] = set()
        issues: list[dict[str, Any]] = []
        for _ in range(MAX_GITHUB_PAGES):
            if url in visited:
                raise WorkflowError("invalid_github_pagination")
            visited.add(url)
            body, headers, status = self.request("GET", url)
            if (
                status != 200
                or not isinstance(body, list)
                or any(not isinstance(issue, dict) for issue in body)
            ):
                raise WorkflowError("github_issue_read_failed")
            issues.extend(body)
            next_url = self._next_page_url(
                self._header(headers, "Link"), current_page + 1
            )
            if next_url is None:
                return issues
            url = next_url
            current_page += 1
        raise WorkflowError("github_pagination_limit_exceeded")

    def create_issue(self, title: str, body: str) -> dict[str, Any]:
        response, _, status = self.request(
            "POST",
            f"/repos/{self.repository}/issues",
            {"title": title, "body": body},
        )
        if status != 201 or not isinstance(response, dict):
            raise WorkflowError("github_create_result_unknown")
        _validate_issue_reference(response.get("number"), response.get("html_url"))
        return response


def _validate_issue_reference(number: Any, url: Any) -> tuple[int, str]:
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise WorkflowError("github_create_result_unknown")
    if not isinstance(url, str):
        raise WorkflowError("github_create_result_unknown")
    parsed = urlsplit(url)
    expected_path = f"/{REPOSITORY}/issues/{number}"
    if (
        parsed.scheme != "https"
        or parsed.hostname != "github.com"
        or parsed.netloc != "github.com"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port is not None
        or parsed.path != expected_path
        or parsed.query
        or parsed.fragment
    ):
        raise WorkflowError("github_create_result_unknown")
    return number, url


def _safe_markdown_text(value: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|>])", r"\\\1", value)


def _build_issue_content(
    collection: dict[str, Any],
    candidate: dict[str, Any],
    finding: dict[str, str],
    run_url: str,
) -> tuple[str, str, str]:
    mode = collection["mode"]
    environment = collection["environment"]
    page = candidate["page"]
    audit_id = candidate["audit_id"]
    page_name = "Главная" if page == "/" else "Запись"
    demo_prefix = "[УЧЕБНОЕ] " if mode == "demo" else ""
    title = f"{demo_prefix}Lighthouse: {AUDIT_LABELS[audit_id]} — {page_name}"
    marker = build_issue_marker(mode, environment, page, audit_id)
    scores = ", ".join(
        "n/a" if score is None else str(score) for score in candidate["scores"]
    )
    body_lines = []
    if mode == "demo":
        body_lines.extend(
            [
                "**[УЧЕБНОЕ] Синтетическая находка; приложение не проверялось.**",
                "",
            ]
        )
    body_lines.extend(
        [
            "### Обнаружение",
            _safe_markdown_text(finding["rationale"]),
            "",
            "### Предлагаемое действие",
            _safe_markdown_text(finding["action"]),
            "",
            "### Данные аудита",
            f"- Страница: `{page}`",
            f"- Окружение: `{environment}`",
            f"- Баллы по запускам (0 — провал, 1 — успех): `{scores}`",
            f"- Подтверждение: `{candidate['failure_count']}` из `{candidate['run_count']}`",
            f"- Прогон: [GitHub Actions]({run_url})",
            "",
            marker,
        ]
    )
    return title, "\n".join(body_lines) + "\n", marker


def _publication_outcome(
    status: str,
    summary: str,
    run_url: str,
    diagnostics: list[str] | None = None,
    issues: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": PUBLISH_SCHEMA_VERSION,
        "status": status,
        "summary": summary,
        "run_url": run_url,
        "issues": issues or [],
        "diagnostics": diagnostics or [],
    }


def _safe_source_diagnostics(raw: Any, allowed: set[str], fallback: str) -> list[str]:
    if not isinstance(raw, list):
        return [fallback]
    diagnostics = [
        value for value in raw if isinstance(value, str) and value in allowed
    ]
    return diagnostics or [fallback]


def prepare_publication(
    raw_collection: Any,
    raw_analysis: Any,
    run_url: str,
) -> tuple[dict[str, Any], bool]:
    try:
        run_url = _validate_run_url(run_url)
    except WorkflowError as error:
        return (
            _publication_outcome(
                "publication_error", "Некорректная ссылка на прогон.", "", [error.code]
            ),
            False,
        )

    if (
        isinstance(raw_collection, dict)
        and raw_collection.get("status") == "unavailable"
    ):
        diagnostics = _safe_source_diagnostics(
            raw_collection.get("diagnostics"),
            COLLECTION_DIAGNOSTICS,
            "collection_unavailable",
        )
        return (
            _publication_outcome(
                "collection_unavailable",
                "Невозможно подтвердить состояние приложения по Lighthouse.",
                run_url,
                diagnostics,
            ),
            False,
        )
    try:
        collection = validate_collection_input(raw_collection)
    except WorkflowError as error:
        diagnostic = (
            error.code
            if error.code in COLLECTION_DIAGNOSTICS
            else "invalid_collection_input"
        )
        return (
            _publication_outcome(
                "collection_unavailable",
                "Входные измерения не прошли повторную проверку.",
                run_url,
                [diagnostic],
            ),
            False,
        )

    if not isinstance(raw_analysis, dict) or set(raw_analysis) != {
        "schema_version",
        "status",
        "summary",
        "findings",
        "diagnostics",
    }:
        return (
            _publication_outcome(
                "analysis_failed",
                "Структурированный результат Junie отсутствует или некорректен.",
                run_url,
                ["invalid_analysis_input"],
            ),
            False,
        )
    if raw_analysis.get("status") != "complete":
        diagnostics = _safe_source_diagnostics(
            raw_analysis.get("diagnostics"),
            ANALYSIS_DIAGNOSTICS,
            "analysis_failed",
        )
        return (
            _publication_outcome(
                "analysis_failed",
                "Junie не вернул проверенный результат анализа.",
                run_url,
                diagnostics,
            ),
            False,
        )
    if (
        type(raw_analysis.get("schema_version")) is not int
        or raw_analysis.get("schema_version") != ANALYSIS_SCHEMA_VERSION
        or raw_analysis.get("diagnostics") != []
    ):
        return (
            _publication_outcome(
                "analysis_failed",
                "Результат Junie не прошёл повторную проверку.",
                run_url,
                ["invalid_analysis_input"],
            ),
            False,
        )
    try:
        validate_analysis_result(
            {
                "summary": raw_analysis.get("summary"),
                "findings": raw_analysis.get("findings"),
            },
            collection,
        )
    except WorkflowError as error:
        diagnostic = (
            error.code
            if error.code in ANALYSIS_DIAGNOSTICS
            else "invalid_analysis_input"
        )
        return (
            _publication_outcome(
                "analysis_failed",
                "Результат Junie не прошёл повторную проверку.",
                run_url,
                [diagnostic],
            ),
            False,
        )

    if not collection["candidates"]:
        return (
            _publication_outcome(
                "clean",
                "Подтверждённых находок Lighthouse нет.",
                run_url,
            ),
            False,
        )
    return (
        _publication_outcome(
            "prepared",
            "Находки подтверждены; выполняется проверка существующих Issues.",
            run_url,
        ),
        True,
    )


def publish_findings(
    raw_collection: Any,
    raw_analysis: Any,
    run_url: str,
    api: Any,
) -> dict[str, Any]:
    outcome, should_publish = prepare_publication(raw_collection, raw_analysis, run_url)
    if not should_publish:
        return outcome
    collection = validate_collection_input(raw_collection)
    validated_analysis = validate_analysis_result(
        {
            "summary": raw_analysis["summary"],
            "findings": raw_analysis["findings"],
        },
        collection,
    )
    findings = {
        finding["candidate_id"]: finding for finding in validated_analysis["findings"]
    }
    markers = {
        candidate["candidate_id"]: build_issue_marker(
            collection["mode"],
            collection["environment"],
            candidate["page"],
            candidate["audit_id"],
        )
        for candidate in collection["candidates"]
    }
    try:
        issues = api.list_issues()
    except WorkflowError as error:
        diagnostic = (
            error.code
            if error.code.startswith("github_")
            else "github_issue_read_failed"
        )
        return _publication_outcome(
            "publication_error",
            "Не удалось полностью прочитать список Issues; записи не создавались.",
            outcome["run_url"],
            [diagnostic],
        )
    if not isinstance(issues, list):
        return _publication_outcome(
            "publication_error",
            "Ответ списка Issues имеет некорректный формат; записи не создавались.",
            outcome["run_url"],
            ["github_issue_read_failed"],
        )

    existing_by_marker: dict[str, dict[str, Any]] = {}
    for issue in issues:
        if not isinstance(issue, dict):
            return _publication_outcome(
                "publication_error",
                "Список Issues неполон; записи не создавались.",
                outcome["run_url"],
                ["github_issue_read_failed"],
            )
        if "pull_request" in issue:
            continue
        body = issue.get("body")
        if body is not None and not isinstance(body, str):
            return _publication_outcome(
                "publication_error",
                "Список Issues неполон; записи не создавались.",
                outcome["run_url"],
                ["github_issue_read_failed"],
            )
        if body is None:
            continue
        for marker in markers.values():
            if marker not in body.splitlines() or marker in existing_by_marker:
                continue
            try:
                number, url = _validate_issue_reference(
                    issue.get("number"), issue.get("html_url")
                )
            except WorkflowError:
                return _publication_outcome(
                    "publication_error",
                    "Найден Issue с некорректными метаданными; записи не создавались.",
                    outcome["run_url"],
                    ["github_issue_read_failed"],
                )
            if issue.get("state") not in {"open", "closed"}:
                return _publication_outcome(
                    "publication_error",
                    "Найден Issue с некорректным состоянием; записи не создавались.",
                    outcome["run_url"],
                    ["github_issue_read_failed"],
                )
            existing_by_marker[marker] = {
                "number": number,
                "url": url,
                "status": "known",
            }

    published_issues: list[dict[str, Any]] = []
    created_count = 0
    for candidate in collection["candidates"]:
        candidate_id = candidate["candidate_id"]
        marker = markers[candidate_id]
        existing = existing_by_marker.get(marker)
        if existing is not None:
            published_issues.append({"candidate_id": candidate_id, **existing})
            continue
        title, body, _ = _build_issue_content(
            collection, candidate, findings[candidate_id], outcome["run_url"]
        )
        try:
            created = api.create_issue(title, body)
            if not isinstance(created, dict):
                raise WorkflowError("github_create_result_unknown")
            number, url = _validate_issue_reference(
                created.get("number"), created.get("html_url")
            )
        except WorkflowError as error:
            diagnostic = (
                error.code
                if error.code
                in {
                    "github_create_result_unknown",
                    "github_create_rejected",
                }
                else "github_create_result_unknown"
            )
            status = (
                "create_result_unknown"
                if diagnostic == "github_create_result_unknown"
                else "publication_error"
            )
            return _publication_outcome(
                status,
                "Создание Issue завершилось неопределённо; повторная запись не выполнялась."
                if status == "create_result_unknown"
                else "GitHub отклонил создание Issue.",
                outcome["run_url"],
                [diagnostic],
                published_issues,
            )
        published_issues.append(
            {
                "candidate_id": candidate_id,
                "number": number,
                "url": url,
                "status": "created",
            }
        )
        existing_by_marker[marker] = {
            "number": number,
            "url": url,
            "status": "created",
        }
        created_count += 1

    known_count = len(published_issues) - created_count
    if created_count:
        status = "issues_created"
        summary = (
            f"Создано новых Issues: {created_count}; уже существовало: {known_count}."
        )
    else:
        status = "known_findings"
        summary = f"Все подтверждённые находки уже имеют Issues: {known_count}."
    return _publication_outcome(
        status,
        summary,
        outcome["run_url"],
        issues=published_issues,
    )


def _read_publication_json(path: Path, diagnostic: str) -> Any:
    return _read_json(path, diagnostic)


def _write_publication_outcome(path: Path, outcome: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(outcome, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _prepare_publication_command(arguments: argparse.Namespace) -> int:
    try:
        collection = _read_publication_json(
            arguments.collection_file, "collection_input_missing"
        )
    except WorkflowError:
        collection = None
    try:
        analysis = _read_publication_json(
            arguments.analysis_file, "analysis_input_missing"
        )
    except WorkflowError:
        analysis = None
    run_url = build_run_url(arguments.run_id, arguments.run_attempt)
    outcome, should_publish = prepare_publication(collection, analysis, run_url)
    _write_publication_outcome(arguments.outcome_file, outcome)
    if arguments.github_output_file:
        with arguments.github_output_file.open("a", encoding="utf-8") as output_file:
            output_file.write(
                f"should_publish={'true' if should_publish else 'false'}\n"
            )
    return 0


def _publish_command(arguments: argparse.Namespace) -> int:
    try:
        collection = _read_publication_json(
            arguments.collection_file, "collection_input_missing"
        )
    except WorkflowError:
        collection = None
    try:
        analysis = _read_publication_json(
            arguments.analysis_file, "analysis_input_missing"
        )
    except WorkflowError:
        analysis = None
    run_url = build_run_url(arguments.run_id, arguments.run_attempt)
    if "AGENT_GITHUB_TOKEN" in os.environ or "GITHUB_TOKEN" in os.environ:
        outcome = _publication_outcome(
            "publication_error",
            "Недопустимый токен доступен издателю.",
            run_url,
            ["forbidden_github_token_available"],
        )
    else:
        try:
            api = GitHubAPI(os.environ.get("GH_TOKEN", ""))
            outcome = publish_findings(collection, analysis, run_url, api)
        except WorkflowError as error:
            diagnostic = (
                error.code
                if error.code == "invalid_github_api_configuration"
                else "github_publication_failed"
            )
            outcome = _publication_outcome(
                "publication_error",
                "Не удалось запустить доверенный издатель Issues.",
                run_url,
                [diagnostic],
            )
    _write_publication_outcome(arguments.outcome_file, outcome)
    return (
        0 if outcome["status"] in {"issues_created", "known_findings", "clean"} else 1
    )


def _render_summary_command(arguments: argparse.Namespace) -> int:
    try:
        outcome = _read_publication_json(arguments.outcome_file, "outcome_missing")
    except WorkflowError:
        outcome = None
    if not isinstance(outcome, dict):
        outcome = _publication_outcome(
            "publication_error",
            "Итог аудита недоступен.",
            "",
            ["outcome_missing"],
        )
    lines = [
        "### Результат аудита Lighthouse",
        "",
        f"- Статус: `{outcome.get('status', 'publication_error')}`",
        f"- {outcome.get('summary', 'Итог аудита недоступен.')}",
    ]
    try:
        run_url = _validate_run_url(outcome.get("run_url"))
    except WorkflowError:
        run_url = ""
    if run_url:
        lines.append(f"- Прогон: [GitHub Actions]({run_url})")
    issues = outcome.get("issues")
    if isinstance(issues, list):
        for issue in issues:
            if not isinstance(issue, dict):
                continue
            try:
                number, url = _validate_issue_reference(
                    issue.get("number"), issue.get("url")
                )
            except WorkflowError:
                continue
            candidate_id = issue.get("candidate_id")
            if not isinstance(candidate_id, str) or not re.fullmatch(
                r"(?:home|booking):(image-alt|button-name|link-name)", candidate_id
            ):
                continue
            status = issue.get("status")
            if status not in {"known", "created"}:
                continue
            label = "уже существующий" if status == "known" else "создан"
            lines.append(f"- Issue [{number}]({url}) ({label}): `{candidate_id}`")
    diagnostics = outcome.get("diagnostics")
    if isinstance(diagnostics, list) and diagnostics:
        safe_diagnostics = [
            value
            for value in diagnostics
            if isinstance(value, str) and re.fullmatch(r"[a-z0-9_]{1,80}", value)
        ]
        if safe_diagnostics:
            lines.append(f"- Диагностика: `{', '.join(safe_diagnostics)}`")
    with arguments.summary_file.open("a", encoding="utf-8") as summary_file:
        summary_file.write("\n".join(lines) + "\n")
    return 0


def _ensure_publication_command(arguments: argparse.Namespace) -> int:
    try:
        outcome = _read_publication_json(arguments.outcome_file, "outcome_missing")
    except WorkflowError:
        outcome = None
    expected_keys = {
        "schema_version",
        "status",
        "summary",
        "run_url",
        "issues",
        "diagnostics",
    }
    if not isinstance(outcome, dict) or set(outcome) != expected_keys:
        outcome = _publication_outcome(
            "publication_error",
            "Итог публикации отсутствует или некорректен.",
            "",
            ["outcome_invalid"],
        )
    elif outcome.get("status") == "prepared":
        outcome = _publication_outcome(
            "publication_error",
            "Издатель остановился до фиксации результата; автоматический повтор записи не выполнялся.",
            outcome.get("run_url", ""),
            ["publisher_step_incomplete"],
        )
    _write_publication_outcome(arguments.outcome_file, outcome)
    return 0


def _normalize_url_command(arguments: argparse.Namespace) -> int:
    try:
        origin = normalize_app_url(arguments.app_url)
    except WorkflowError:
        print("Invalid APP_URL configuration", file=sys.stderr)
        return 1
    print(f"APP_ORIGIN={origin}")
    return 0


def _normalize_command(arguments: argparse.Namespace) -> int:
    summary = build_collection_summary(
        mode=arguments.mode,
        app_url=arguments.app_url,
        report_directory=arguments.report_directory,
        fixture_path=arguments.fixture_path,
        collection_outcome=arguments.collection_outcome,
    )
    arguments.output_file.parent.mkdir(parents=True, exist_ok=True)
    arguments.output_file.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return 0 if summary["status"] == "ready" else 1


def _analyze_command(arguments: argparse.Namespace) -> int:
    succeeded = run_analysis(
        collection_path=arguments.collection_file,
        prompt_path=arguments.prompt_file,
        result_path=arguments.result_file,
        workspace_directory=arguments.workspace_directory,
        cache_directory=arguments.cache_directory,
        extension_directory=arguments.extension_directory,
    )
    print(
        "Junie analysis completed."
        if succeeded
        else "Junie analysis did not produce a validated result."
    )
    return 0 if succeeded else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)

    normalize_url = subparsers.add_parser("normalize-url")
    normalize_url.add_argument("--app-url", required=True)
    normalize_url.set_defaults(function=_normalize_url_command)

    normalize = subparsers.add_parser("normalize")
    normalize.add_argument("--mode", choices=("live", "demo"), required=True)
    normalize.add_argument("--app-url", default="")
    normalize.add_argument("--report-directory", type=Path, required=True)
    normalize.add_argument("--fixture-path", type=Path)
    normalize.add_argument("--collection-outcome", default="success")
    normalize.add_argument("--output-file", type=Path, required=True)
    normalize.set_defaults(function=_normalize_command)

    analyze = subparsers.add_parser("analyze")
    analyze.add_argument("--collection-file", type=Path, required=True)
    analyze.add_argument("--prompt-file", type=Path, required=True)
    analyze.add_argument("--result-file", type=Path, required=True)
    analyze.add_argument("--workspace-directory", type=Path, required=True)
    analyze.add_argument("--cache-directory", type=Path, required=True)
    analyze.add_argument("--extension-directory", type=Path, required=True)
    analyze.set_defaults(function=_analyze_command)

    prepare = subparsers.add_parser("prepare-publication")
    prepare.add_argument("--collection-file", type=Path, required=True)
    prepare.add_argument("--analysis-file", type=Path, required=True)
    prepare.add_argument("--outcome-file", type=Path, required=True)
    prepare.add_argument("--run-id", type=int, required=True)
    prepare.add_argument("--run-attempt", type=int, required=True)
    prepare.add_argument("--github-output-file", type=Path)
    prepare.set_defaults(function=_prepare_publication_command)

    publish = subparsers.add_parser("publish")
    publish.add_argument("--collection-file", type=Path, required=True)
    publish.add_argument("--analysis-file", type=Path, required=True)
    publish.add_argument("--outcome-file", type=Path, required=True)
    publish.add_argument("--run-id", type=int, required=True)
    publish.add_argument("--run-attempt", type=int, required=True)
    publish.set_defaults(function=_publish_command)

    summary = subparsers.add_parser("render-summary")
    summary.add_argument("--outcome-file", type=Path, required=True)
    summary.add_argument("--summary-file", type=Path, required=True)
    summary.set_defaults(function=_render_summary_command)

    ensure_outcome = subparsers.add_parser("ensure-publication-outcome")
    ensure_outcome.add_argument("--outcome-file", type=Path, required=True)
    ensure_outcome.set_defaults(function=_ensure_publication_command)

    arguments = parser.parse_args()
    return arguments.function(arguments)


if __name__ == "__main__":
    raise SystemExit(main())
