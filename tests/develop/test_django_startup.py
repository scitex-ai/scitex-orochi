import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("key", [None, ""])
@pytest.mark.parametrize("deployment", ["development", "production"])
def test_django_requires_its_signing_key(key, deployment):
    # Arrange
    env = dict(os.environ, SCITEX_OROCHI_ENV=deployment)
    env.pop("DJANGO_SECRET_KEY", None)
    env["SCITEX_OROCHI_GITHUB_WEBHOOK_SECRET"] = "example-unrelated-webhook-secret"
    if key is not None:
        env["DJANGO_SECRET_KEY"] = key

    # Act
    process = subprocess.run(
        [sys.executable, str(ROOT / "manage.py"), "check"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    # Assert
    assert (process.returncode, process.stdout, process.stderr) == (
        1,
        "",
        "DJANGO_SECRET_KEY\n",
    )


@pytest.mark.parametrize("secret", [None, ""])
def test_github_webhook_rejects_requests_without_a_secret(secret):
    # Arrange
    env = dict(
        os.environ,
        DJANGO_SECRET_KEY="example-django-signing-key",
        DJANGO_SETTINGS_MODULE="config.settings",
        SCITEX_OROCHI_VAPID_PUBLIC="example-vapid-public",
        SCITEX_OROCHI_VAPID_PRIVATE="example-vapid-private",
    )
    env.pop("GITHUB_WEBHOOK_SECRET", None)
    env.pop("SCITEX_OROCHI_GITHUB_WEBHOOK_SECRET", None)
    if secret is not None:
        env["SCITEX_OROCHI_GITHUB_WEBHOOK_SECRET"] = secret
    script = """
import django
from django.test import RequestFactory

django.setup()
from apps.hub.views.webhook_github import github_webhook

request = RequestFactory().post("/webhook/github/", data=b"{}", content_type="application/json")
print(github_webhook(request).status_code)
"""

    # Act
    process = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    # Assert
    assert (
        process.returncode,
        process.stdout,
        process.stderr.splitlines()[-1:],
    ) == (0, "401\n", ["SCITEX_OROCHI_GITHUB_WEBHOOK_SECRET"])
