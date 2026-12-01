"""Tests for the n8n installation script."""

import os
import shutil
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "setup_n8n.sh"


@pytest.fixture
def setup_environment(tmp_path):
    """Create an isolated setup environment with mocked Docker."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()

    shutil.copy(
        SCRIPT_PATH,
        scripts / "setup_n8n.sh",
    )

    shutil.copy(
        PROJECT_ROOT / "scripts" / "create_n8n_credential.py",
        scripts / "create_n8n_credential.py",
    )

    bin_directory = tmp_path / "bin"
    bin_directory.mkdir()

    docker_log = tmp_path / "docker.log"

    docker = bin_directory / "docker"
    docker.write_text(
        """#!/usr/bin/env bash
printf "%s\\n" "$*" >> "$DOCKER_LOG"

case "$*" in
    *"ps --status running -q"*)
        if [[ "${MOCK_SERVICES_RUNNING:-false}" == "true" ]]; then
            echo "mock-container-id"
        fi
        ;;
    *"--entrypoint sh n8n-import"*)
        cat >/dev/null
        exit "${MOCK_CREDENTIAL_IMPORT_EXIT_CODE:-0}"
        ;;
    *"run "*"n8n-import"*)
        exit "${MOCK_WORKFLOW_IMPORT_EXIT_CODE:-0}"
        ;;
esac

exit 0
""",
        encoding="utf-8",
    )
    docker.chmod(0o755)

    environment = os.environ.copy()

    environment.pop("RETENTION_API_KEY", None)
    environment.pop("RETENTION_APPROVAL_TTL_SECONDS", None)

    environment["PATH"] = f"{bin_directory}{os.pathsep}{environment['PATH']}"
    environment["DOCKER_LOG"] = str(docker_log)

    return tmp_path, environment, docker_log


def run_setup(setup_environment, *arguments):
    directory, environment, _ = setup_environment

    return subprocess.run(
        [
            "bash",
            str(directory / "scripts" / "setup_n8n.sh"),
            *arguments,
        ],
        cwd=directory,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def read_docker_commands(setup_environment):
    _, _, docker_log = setup_environment

    if not docker_log.exists():
        return []

    return docker_log.read_text(encoding="utf-8").splitlines()


def assert_no_container_changes(setup_environment):
    commands = read_docker_commands(setup_environment)

    for command in commands:
        arguments = command.split()

        assert "stop" not in arguments
        assert "start" not in arguments
        assert "run" not in arguments


def test_setup_script_has_valid_bash_syntax():
    result = subprocess.run(
        ["bash", "-n", str(SCRIPT_PATH)],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr


def test_setup_help_does_not_access_docker(setup_environment):
    result = run_setup(setup_environment, "--help")

    assert result.returncode == 0
    assert "--overwrite" in result.stdout
    assert "--provision-credential" in result.stdout
    assert "--e2e" in result.stdout
    assert read_docker_commands(setup_environment) == []


def test_setup_rejects_unknown_argument(setup_environment):
    result = run_setup(
        setup_environment,
        "--unknown",
    )

    assert result.returncode == 2
    assert "Unknown argument" in result.stderr
    assert read_docker_commands(setup_environment) == []


def test_setup_requires_overwrite_confirmation(setup_environment):
    result = run_setup(setup_environment)

    assert result.returncode == 1
    assert "--overwrite" in result.stderr
    assert read_docker_commands(setup_environment) == []


def test_setup_rejects_missing_env_file(setup_environment):
    result = run_setup(
        setup_environment,
        "--overwrite",
        "--provision-credential",
    )

    assert result.returncode == 1
    assert "Missing .env file" in result.stderr

    assert_no_container_changes(setup_environment)


@pytest.mark.parametrize(
    "api_key",
    [
        "",
        "change-me",
        "your-generated-secret",
        " test-secret",
        "test-secret ",
    ],
)
def test_setup_rejects_invalid_api_key(
    setup_environment,
    api_key,
):
    directory, _, _ = setup_environment

    (directory / ".env").write_text(
        f"RETENTION_API_KEY='{api_key}'\nRETENTION_APPROVAL_TTL_SECONDS=259200\n",
        encoding="utf-8",
    )

    result = run_setup(
        setup_environment,
        "--overwrite",
        "--provision-credential",
    )

    assert result.returncode == 1
    assert "Invalid API key configuration" in result.stderr

    assert_no_container_changes(setup_environment)


@pytest.mark.parametrize(
    "ttl",
    [
        "",
        "0",
        "-1",
        "invalid",
        "1.5",
    ],
)
def test_setup_rejects_invalid_approval_ttl(
    setup_environment,
    ttl,
):
    directory, _, _ = setup_environment

    (directory / ".env").write_text(
        f"RETENTION_API_KEY=test-secret\nRETENTION_APPROVAL_TTL_SECONDS='{ttl}'\n",
        encoding="utf-8",
    )

    result = run_setup(
        setup_environment,
        "--overwrite",
    )

    assert result.returncode == 1
    assert (
        "RETENTION_APPROVAL_TTL_SECONDS must be a positive integer"
    ) in result.stderr

    assert_no_container_changes(setup_environment)


def test_setup_rejects_missing_running_api(setup_environment):
    directory, _, _ = setup_environment

    (directory / ".env").write_text(
        "RETENTION_API_KEY=test-secret\nRETENTION_APPROVAL_TTL_SECONDS=259200\n",
        encoding="utf-8",
    )

    result = run_setup(
        setup_environment,
        "--overwrite",
    )

    assert result.returncode == 1
    assert "Service 'api' is not running" in result.stderr

    assert_no_container_changes(setup_environment)


@pytest.fixture
def mock_api(setup_environment):
    """Provide an isolated HTTP server for setup authentication."""

    directory, environment, _ = setup_environment

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/retention/churn-simulation/overview":
                self.send_response(404)
            elif self.headers.get("X-API-Key") != "test-secret":
                self.send_response(401)
            else:
                self.send_response(200)

            self.end_headers()

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        Handler,
    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True,
    )
    thread.start()

    api_url = f"http://127.0.0.1:{server.server_port}"

    script_path = directory / "scripts" / "setup_n8n.sh"

    content = script_path.read_text(encoding="utf-8")

    content = content.replace(
        'API_URL="http://localhost:8001"',
        f'API_URL="{api_url}"',
    ).replace(
        'API_URL="http://localhost:8002"',
        f'API_URL="{api_url}"',
    )

    script_path.write_text(content, encoding="utf-8")

    environment["MOCK_SERVICES_RUNNING"] = "true"
    environment["NO_PROXY"] = "127.0.0.1,localhost"

    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def write_valid_env(setup_environment, api_key="test-secret"):
    directory, _, _ = setup_environment

    (directory / ".env").write_text(
        f"RETENTION_API_KEY={api_key}\nRETENTION_APPROVAL_TTL_SECONDS=259200\n",
        encoding="utf-8",
    )


def get_container_changes(setup_environment):
    return [
        command
        for command in read_docker_commands(setup_environment)
        if {"stop", "start", "run"}.intersection(command.split())
    ]


def test_setup_rejects_mismatched_api_key(
    setup_environment,
    mock_api,
):
    write_valid_env(
        setup_environment,
        api_key="wrong-secret",
    )

    result = run_setup(
        setup_environment,
        "--overwrite",
        "--provision-credential",
    )

    assert result.returncode == 1
    assert "does not match the running API" in result.stderr

    assert_no_container_changes(setup_environment)


def test_setup_rejects_unavailable_api(
    setup_environment,
    mock_api,
):
    write_valid_env(setup_environment)

    mock_api.shutdown()
    mock_api.server_close()

    result = run_setup(
        setup_environment,
        "--overwrite",
    )

    assert result.returncode == 1
    assert "API connectivity check failed" in result.stderr

    assert_no_container_changes(setup_environment)


def test_successful_workflow_import(
    setup_environment,
    mock_api,
):
    write_valid_env(setup_environment)

    result = run_setup(
        setup_environment,
        "--overwrite",
    )

    assert result.returncode == 0, result.stderr

    commands = get_container_changes(setup_environment)

    assert commands == [
        "compose stop n8n",
        "compose --profile setup run --rm --no-deps n8n-import",
        "compose start n8n",
    ]

    assert "Setup completed successfully" in result.stdout


def test_successful_credential_and_workflow_import(
    setup_environment,
    mock_api,
):
    write_valid_env(setup_environment)

    result = run_setup(
        setup_environment,
        "--overwrite",
        "--provision-credential",
    )

    assert result.returncode == 0, result.stderr

    commands = get_container_changes(setup_environment)

    assert len(commands) == 4
    assert commands[0] == "compose stop n8n"
    assert "--entrypoint sh n8n-import" in commands[1]
    assert commands[2] == ("compose --profile setup run --rm --no-deps n8n-import")
    assert commands[3] == "compose start n8n"

    assert "test-secret" not in result.stdout
    assert "test-secret" not in result.stderr

    assert "Setup completed successfully" in result.stdout


def test_workflow_import_failure_restarts_n8n(
    setup_environment,
    mock_api,
):
    write_valid_env(setup_environment)

    _, environment, _ = setup_environment
    environment["MOCK_WORKFLOW_IMPORT_EXIT_CODE"] = "7"

    result = run_setup(
        setup_environment,
        "--overwrite",
    )

    assert result.returncode == 7

    commands = get_container_changes(setup_environment)

    assert commands == [
        "compose stop n8n",
        "compose --profile setup run --rm --no-deps n8n-import",
        "compose start n8n",
    ]

    assert "Setup completed successfully" not in result.stdout


def test_credential_import_failure_restarts_n8n(
    setup_environment,
    mock_api,
):
    write_valid_env(setup_environment)

    _, environment, _ = setup_environment
    environment["MOCK_CREDENTIAL_IMPORT_EXIT_CODE"] = "7"

    result = run_setup(
        setup_environment,
        "--overwrite",
        "--provision-credential",
    )

    assert result.returncode == 7

    commands = get_container_changes(setup_environment)

    assert len(commands) == 3
    assert commands[0] == "compose stop n8n"
    assert "--entrypoint sh n8n-import" in commands[1]
    assert commands[2] == "compose start n8n"

    assert "Workflow import completed successfully" not in result.stdout
    assert "Setup completed successfully" not in result.stdout


def test_e2e_setup_uses_isolated_compose_project(
    setup_environment,
    mock_api,
):
    write_valid_env(setup_environment)

    result = run_setup(
        setup_environment,
        "--overwrite",
        "--e2e",
    )

    assert result.returncode == 0, result.stderr

    commands = get_container_changes(setup_environment)

    prefix = "compose -p retention-e2e-check -f compose.yaml -f compose.e2e.yaml"

    assert commands == [
        f"{prefix} stop n8n",
        f"{prefix} --profile setup run --rm --no-deps n8n-import",
        f"{prefix} start n8n",
    ]

    assert "Using isolated E2E environment" in result.stdout
