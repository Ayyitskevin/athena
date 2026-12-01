"""Configuration values fail closed before the application starts."""

import os
import subprocess
import sys

import pytest


def _import_config(
    overrides: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("ATHENA_")
    }
    env.update(overrides or {})
    return subprocess.run(
        [sys.executable, "-c", "import athena.config"],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def _invoke_ops(
    expression: str,
    overrides: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("ATHENA_")
    }
    env.update(overrides or {})
    return subprocess.run(
        [sys.executable, "-c", f"from athena import ops; {expression}"],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def test_default_configuration_imports_cleanly():
    result = _import_config()
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ATHENA_COOKIE_SECURE", "false"),
        ("ATHENA_TRUST_ACTOR_HEADER", "0"),
        ("ATHENA_WEBHOOK_DELIVERY", "off"),
        ("ATHENA_AUTOMATION", "no"),
    ],
)
def test_explicit_false_boolean_values_are_accepted(name, value):
    result = _import_config({name: value})
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "name",
    [
        "ATHENA_COOKIE_SECURE",
        "ATHENA_TRUST_ACTOR_HEADER",
        "ATHENA_WEBHOOK_DELIVERY",
        "ATHENA_AUTOMATION",
    ],
)
def test_boolean_typos_are_rejected(name):
    result = _import_config({name: "truthy-ish"})
    assert result.returncode != 0
    assert f"{name} must be an explicit true/false value" in result.stderr


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ATHENA_MAX_REQUEST_BODY_BYTES", "-1"),
        ("ATHENA_IDEMPOTENCY_TTL_SECONDS", "0"),
        ("ATHENA_TOKEN_RATE_LIMIT_PER_MINUTE", "-1"),
        ("ATHENA_AGENT_RUN_STALE_SECONDS", "0"),
        ("ATHENA_SESSION_TTL_DAYS", "0"),
        ("ATHENA_WEBHOOK_INTERVAL", "0"),
        ("ATHENA_WEBHOOK_TIMEOUT", "nan"),
        ("ATHENA_AUTOMATION_INTERVAL", "inf"),
        ("ATHENA_ATTACH_MAX_BYTES", "0"),
    ],
)
def test_out_of_range_numeric_values_are_rejected(name, value):
    result = _import_config({name: value})
    assert result.returncode != 0
    assert name in result.stderr


def test_non_integer_value_is_rejected():
    result = _import_config({"ATHENA_LOGIN_RATE_LIMIT_PER_MINUTE": "1.5"})
    assert result.returncode != 0
    assert "ATHENA_LOGIN_RATE_LIMIT_PER_MINUTE must be an integer" in result.stderr


def test_invalid_log_level_is_rejected():
    result = _import_config({"ATHENA_LOG_LEVEL": "verbose"})
    assert result.returncode != 0
    assert "ATHENA_LOG_LEVEL must be one of" in result.stderr


@pytest.mark.parametrize("mode", ["local", "TAILNET"])
def test_supported_network_modes_are_accepted(mode):
    result = _import_config({"ATHENA_NETWORK_MODE": mode})
    assert result.returncode == 0, result.stderr


def test_unsupported_network_mode_is_rejected():
    result = _import_config({"ATHENA_NETWORK_MODE": "public"})
    assert result.returncode != 0
    assert "ATHENA_NETWORK_MODE must be one of" in result.stderr


def test_invalid_service_configuration_does_not_brick_offline_recovery_commands():
    result = _invoke_ops(
        "ops.backup_main(['--help'])",
        {"ATHENA_NETWORK_MODE": "typo"},
    )
    assert result.returncode == 0, result.stderr
    assert "Back up an Athena SQLite database." in result.stdout


def test_supported_launcher_reports_invalid_service_configuration_cleanly():
    result = _invoke_ops(
        "raise SystemExit(ops.serve_main([]))",
        {"ATHENA_NETWORK_MODE": "typo"},
    )
    assert result.returncode == 1
    assert "athena-serve: ATHENA_NETWORK_MODE must be one of" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    "value",
    [
        ",localhost:8000",
        "localhost:8000,",
        "localhost:8000,,127.0.0.1:8000",
    ],
)
def test_empty_allowed_authority_entries_are_rejected(value):
    result = _import_config({"ATHENA_ALLOWED_AUTHORITIES": value})
    assert result.returncode != 0
    assert "ATHENA_ALLOWED_AUTHORITIES" in result.stderr


def test_valid_bootstrap_token_is_accepted():
    result = _import_config({"ATHENA_BOOTSTRAP_TOKEN": "x" * 32})
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "value",
    [
        "x" * 31,
        "x" * 256,
        "has whitespace despite being much longer than thirty-two",
        "é" * 32,
    ],
)
def test_malformed_bootstrap_token_is_rejected_without_echoing_it(value):
    result = _import_config({"ATHENA_BOOTSTRAP_TOKEN": value})
    assert result.returncode != 0
    assert (
        "ATHENA_BOOTSTRAP_TOKEN must be 32-255 visible ASCII characters"
        in result.stderr
    )
    assert value not in result.stderr


@pytest.mark.parametrize("value", ["x" * 31, "x" * 256, "é" * 32])
def test_malformed_metrics_token_is_rejected_without_echoing_it(value):
    # O4.2: the scrape secret is held to the bootstrap token's shape.
    result = _import_config({"ATHENA_METRICS_TOKEN": value})
    assert result.returncode != 0
    assert "ATHENA_METRICS_TOKEN must be 32-255 visible ASCII characters" in (
        result.stderr
    )
    assert value not in result.stderr
    assert _import_config({"ATHENA_METRICS_TOKEN": "x" * 32}).returncode == 0


@pytest.mark.parametrize(
    "value", ["https://grafana.example/explore", "ftp://t.example/{trace_id}"]
)
def test_a_trace_url_template_must_be_http_and_name_the_trace(value):
    # O5: a template that cannot make a link stops the start, not a page.
    result = _import_config({"ATHENA_TRACE_URL_TEMPLATE": value})
    assert result.returncode != 0
    assert "ATHENA_TRACE_URL_TEMPLATE must be an http(s) URL containing" in (
        result.stderr
    )
    accepted = _import_config(
        {"ATHENA_TRACE_URL_TEMPLATE": "https://t.example/trace/{trace_id}"}
    )
    assert accepted.returncode == 0, accepted.stderr


def test_an_unknown_notify_format_is_rejected():
    # O4.1: a typo must not post a body the topic cannot read.
    result = _import_config({"ATHENA_NOTIFY_FORMAT": "teams"})
    assert result.returncode != 0
    assert "ATHENA_NOTIFY_FORMAT must be one of ntfy, slack" in result.stderr
    assert _import_config({"ATHENA_NOTIFY_FORMAT": "Slack"}).returncode == 0


def test_partial_oidc_configuration_is_rejected_without_echoing_values():
    issuer = "https://private-idp.example.invalid"
    result = _import_config({"ATHENA_OIDC_ISSUER": issuer})
    assert result.returncode != 0
    assert "OIDC configuration is partial" in result.stderr
    assert "ATHENA_OIDC_CLIENT_SECRET" in result.stderr
    assert issuer not in result.stderr


def test_complete_oidc_configuration_is_accepted():
    result = _import_config(
        {
            "ATHENA_OIDC_ISSUER": "https://idp.example.invalid",
            "ATHENA_OIDC_CLIENT_ID": "client",
            "ATHENA_OIDC_CLIENT_SECRET": "secret",
            "ATHENA_OIDC_REDIRECT_URL": "https://app.example.invalid/callback",
        }
    )
    assert result.returncode == 0, result.stderr
