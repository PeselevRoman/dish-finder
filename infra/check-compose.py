"""Checks the public-entry rules of infra/docker-compose.yml (see D37)."""

import pathlib
import sys

import yaml

COMPOSE = pathlib.Path(__file__).with_name("docker-compose.yml")
SERVICE_URLS = {
    "CATALOG_URL": "http://catalog:8000",
    "PROFILE_URL": "http://profile:8000",
    "RECOMMENDER_URL": "http://recommender:8000",
}


def main() -> int:
    services = yaml.safe_load(COMPOSE.read_text())["services"]
    errors: list[str] = []

    if "nginx" in services:
        errors.append("nginx service still present")

    web = services.get("web", {})
    if web.get("ports") != ["3000:3000"]:
        errors.append(f"web.ports must be ['3000:3000'], got {web.get('ports')!r}")

    for name, svc in services.items():
        if name != "web" and "ports" in svc:
            errors.append(f"{name} must not publish a port")

    env = web.get("environment", {})
    if isinstance(env, list):
        env = dict(item.split("=", 1) for item in env)
    for key, expected in SERVICE_URLS.items():
        if env.get(key) != expected:
            errors.append(f"web.environment {key} must be {expected!r}, got {env.get(key)!r}")

    for error in errors:
        print(f"FAIL: {error}")
    if not errors:
        print("compose checks passed")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
