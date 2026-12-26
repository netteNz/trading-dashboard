"""Validate CI multi-arch build, LAN compose, and Dockerfile Python version consistency."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_ci_workflow_builds_multi_arch():
    text = (ROOT / ".github" / "workflows" / "build-image.yml").read_text(encoding="utf-8")
    assert "docker/setup-qemu-action@v3" in text
    assert "platforms: linux/amd64,linux/arm64" in text


def test_lan_compose_hardened_for_pi():
    text = (ROOT / "docker-compose.lan.yml").read_text(encoding="utf-8")
    for expected in (
        "container_name: tradeview",
        '"8000:8000"',
        "AUTH_DISABLED=1",
        "COOKIE_SECURE=0",
        "TRUST_PROXY=0",
        "ENABLE_STREAM=1",
        "mem_limit: 768m",
        'max-size: "10m"',
        "/api/health",
    ):
        assert expected in text, f"missing {expected!r} in docker-compose.lan.yml"


def test_dockerfiles_use_python_313():
    for rel in ("Dockerfile", "backend/Dockerfile"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "FROM python:3.13-slim" in text, f"{rel} should use python:3.13-slim"
