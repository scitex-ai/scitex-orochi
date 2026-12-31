from pathlib import Path

import pytest
import yaml

COMPOSE_DIR = Path(__file__).resolve().parents[2] / "deployment" / "docker"


@pytest.mark.parametrize("variant", ["stable", "dev"])
@pytest.mark.parametrize(
    "setting", ["SCITEX_OROCHI_SCITEX_CLIENT_ID", "SCITEX_OROCHI_SCITEX_SECRET"]
)
def test_compose_requires_sign_in_setting(variant, setting):
    # Arrange
    compose_file = COMPOSE_DIR / f"docker-compose.{variant}.yml"
    expected = f"{setting}=${{{setting}:?設定がありません {setting}}}"

    # Act
    compose = yaml.safe_load(compose_file.read_text(encoding="utf-8"))
    definitions = [
        entry
        for service in compose["services"].values()
        for entry in service.get("environment", [])
        if entry.startswith(f"{setting}=")
    ]

    # Assert
    assert definitions == [expected]


@pytest.mark.parametrize("variant", ["stable", "dev"])
@pytest.mark.parametrize(
    "setting", ["SCITEX_OROCHI_VAPID_PUBLIC", "SCITEX_OROCHI_VAPID_PRIVATE"]
)
def test_compose_accepts_optional_push_key(variant, setting):
    # Arrange
    compose_file = COMPOSE_DIR / f"docker-compose.{variant}.yml"
    expected = f"{setting}=${{{setting}:-}}"

    # Act
    compose = yaml.safe_load(compose_file.read_text(encoding="utf-8"))
    definitions = [
        entry
        for service in compose["services"].values()
        for entry in service.get("environment", [])
        if entry.startswith(f"{setting}=")
    ]

    # Assert
    assert definitions == [expected]


@pytest.mark.parametrize(
    ("variant", "setting"),
    [
        ("dev", "DJANGO_SECRET_KEY"),
        ("stable", "DJANGO_SECRET_KEY"),
        ("stable", "SCITEX_OROCHI_GITHUB_WEBHOOK_SECRET"),
    ],
)
def test_compose_requires_startup_secret(variant, setting):
    # Arrange
    compose_file = COMPOSE_DIR / f"docker-compose.{variant}.yml"
    expected = f"{setting}=${{{setting}:?{setting}}}"

    # Act
    compose = yaml.safe_load(compose_file.read_text(encoding="utf-8"))
    definitions = [
        entry
        for service in compose["services"].values()
        for entry in service.get("environment", [])
        if entry.startswith(f"{setting}=")
    ]

    # Assert
    assert definitions == [expected]
