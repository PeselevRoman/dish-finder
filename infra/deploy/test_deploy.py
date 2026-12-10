"""Tests for deploy.sh with stub `aws`, `docker`, `git` and `curl` commands (nothing real runs).

    python3 -m unittest discover -s infra/deploy -v
"""

import os
import pathlib
import stat
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).with_name("deploy.sh")
SECRET = "SECRETVALUE"

STUBS = {
    "git": 'echo "git $*" >> "$STUB_LOG"\n',
    "aws": (
        'echo "aws $*" >> "$STUB_LOG"\n'
        'printf "/dish-finder/DATABASE_URL\\tpostgresql://u:' + SECRET + '@h/db?sslmode=require\\n"\n'
        'printf "/dish-finder/AWS_REGION\\tus-east-1\\n"\n'
    ),
    "docker": (
        'echo "docker $* [DATABASE_URL=${DATABASE_URL:-unset}]" >> "$STUB_LOG"\n'
        'case "$*" in *alembic*) exit "${ALEMBIC_EXIT:-0}";; esac\n'
    ),
    "curl": 'echo "curl $*" >> "$STUB_LOG"\nexit "${CURL_EXIT:-0}"\n',
}


class DeployScriptTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = pathlib.Path(self._tmp.name)
        self.bin = root / "bin"
        self.bin.mkdir()
        self.app = root / "app"
        self.app.mkdir()
        self.log = root / "calls.log"
        self.log.touch()
        for name, body in STUBS.items():
            path = self.bin / name
            path.write_text("#!/usr/bin/env bash\n" + body)
            path.chmod(path.stat().st_mode | stat.S_IEXEC)

    def run_deploy(self, **extra: str) -> subprocess.CompletedProcess:
        env = {
            **os.environ,
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "APP_DIR": str(self.app),
            "STUB_LOG": str(self.log),
            "HEALTH_TIMEOUT_SECONDS": "2",
            **extra,
        }
        return subprocess.run(
            ["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60
        )

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines()

    def test_order_is_build_then_migrations_then_up(self) -> None:
        result = self.run_deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        docker = [c for c in self.calls() if c.startswith("docker ")]
        build = next(i for i, c in enumerate(docker) if " build" in c)
        migrations = [i for i, c in enumerate(docker) if "alembic upgrade head" in c]
        up = next(i for i, c in enumerate(docker) if " up -d" in c)
        self.assertEqual(len(migrations), 3)
        self.assertLess(build, min(migrations))
        self.assertLess(max(migrations), up)
        for service in ("catalog", "profile", "recommender"):
            self.assertTrue(any(f"run --rm --no-deps {service} alembic" in docker[i] for i in migrations))

    def test_failed_migration_stops_before_up(self) -> None:
        result = self.run_deploy(ALEMBIC_EXIT="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any(" up -d" in c for c in self.calls()))

    def test_parameters_reach_compose_environment(self) -> None:
        self.run_deploy()
        docker = [c for c in self.calls() if c.startswith("docker ")]
        self.assertTrue(docker)
        self.assertTrue(all(f"DATABASE_URL=postgresql://u:{SECRET}@h/db" in c for c in docker))

    def test_secret_value_is_not_printed(self) -> None:
        result = self.run_deploy()
        self.assertNotIn(SECRET, result.stdout)
        self.assertNotIn(SECRET, result.stderr)

    def test_health_check_failure_fails_the_deploy(self) -> None:
        result = self.run_deploy(CURL_EXIT="22")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("health check failed", result.stderr)

    def test_all_four_health_urls_are_checked(self) -> None:
        self.run_deploy()
        curls = " ".join(c for c in self.calls() if c.startswith("curl "))
        for path in ("/healthz", "/api/catalog/health", "/api/profile/health", "/api/recommender/health"):
            self.assertIn(path, curls)


if __name__ == "__main__":
    unittest.main()
