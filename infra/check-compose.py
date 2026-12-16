"""Checks the public-entry rules of infra/docker-compose.yml (see D37)."""

import pathlib
import sys

import yaml

# The awslogs options the Docker daemon accepts. `awslogs-stream-prefix` is ECS-only and is rejected.
AWSLOGS_OPTIONS = {"awslogs-region", "awslogs-group", "awslogs-create-group", "tag"}
COMPOSE = pathlib.Path(__file__).with_name("docker-compose.yml")
AWS_OVERRIDE = pathlib.Path(__file__).with_name("docker-compose.aws.yml")
SERVICE_URLS = {
    "CATALOG_URL": "http://catalog:8000",
    "PROFILE_URL": "http://profile:8000",
    "RECOMMENDER_URL": "http://recommender:8000",
}


def _env(svc: dict) -> dict:
    env = svc.get("environment", {})
    if isinstance(env, list):
        env = dict(item.split("=", 1) for item in env)
    return env


REQUIRED_ENV = {
    "catalog": ["DATABASE_URL", "AWS_REGION"],
    "profile": ["DATABASE_URL"],
    "recommender": [
        "DATABASE_URL",
        "CATALOG_URL",
        "PROFILE_URL",
        "AWS_REGION",
        "BEDROCK_LLM_MODEL_ID",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "LANGFUSE_HOST",
        # Optional overrides: a key with no value is passed through only when it is set.
        "AGENT_TIMEOUT_SECONDS",
        "EMBED_TIMEOUT_SECONDS",
        "INDEX_RETRY_BACKOFF_SECONDS",
    ],
}


def main() -> int:
    services = yaml.safe_load(COMPOSE.read_text())["services"]
    errors: list[str] = []

    for name, keys in REQUIRED_ENV.items():
        env = _env(services.get(name, {}))
        for key in keys:
            if key not in env:
                errors.append(f"{name}.environment must define {key}")
    if services.get("postgres", {}).get("profiles") != ["local-db"]:
        errors.append("postgres must only run under the 'local-db' profile (RDS is the database)")
    for name, svc in services.items():
        if "postgres" in svc.get("depends_on", []):
            errors.append(f"{name} must not depend on the postgres container")

    override = yaml.safe_load(AWS_OVERRIDE.read_text())["services"]
    for name in ("catalog", "profile", "recommender", "web"):
        logging = override.get(name, {}).get("logging", {})
        if logging.get("driver") != "awslogs":
            errors.append(f"docker-compose.aws.yml: {name} must use the awslogs driver")
        for option in logging.get("options", {}):
            if option not in AWSLOGS_OPTIONS:
                errors.append(
                    f"docker-compose.aws.yml: {name} has an unknown awslogs option: {option}"
                )
    for name, svc in override.items():
        if "ports" in svc:
            errors.append(f"docker-compose.aws.yml: {name} must not publish a port")

    if "nginx" in services:
        errors.append("nginx service still present")

    web = services.get("web", {})
    if web.get("ports") != ["3000:3000"]:
        errors.append(f"web.ports must be ['3000:3000'], got {web.get('ports')!r}")

    for name, svc in services.items():
        if name != "web" and "ports" in svc:
            errors.append(f"{name} must not publish a port")

    env = _env(web)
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
