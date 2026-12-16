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
        'if [ -n "${EXTRA_PARAM:-}" ]; then printf "%b\\n" "$EXTRA_PARAM"; fi\n'
        'echo "aws-env HOME=${HOME:-unset} AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-unset}" >> "$STUB_LOG"\n'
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
        base = {k: v for k, v in os.environ.items() if k not in ("HOME", "AWS_DEFAULT_REGION")}
        env = {
            **base,
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "APP_DIR": str(self.app),
            "STUB_LOG": str(self.log),
            "HEALTH_TIMEOUT_SECONDS": "2",
            "DEPLOY_LOCK": str(self.app.parent / "deploy.lock"),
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

    def test_a_misnamed_parameter_fails_without_printing_its_value(self) -> None:
        # bash would say "export: `langfuse-secret-key=<value>': not a valid identifier"
        result = self.run_deploy(EXTRA_PARAM="/dish-finder/langfuse-secret-key\\tOTHERSECRET")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("OTHERSECRET", result.stdout + result.stderr)
        self.assertIn("langfuse-secret-key", result.stderr)
        self.assertFalse(any(" up -d" in c for c in self.calls()))

    def test_home_and_region_have_defaults_under_ssm_run_command(self) -> None:
        self.run_deploy()
        self.assertTrue(
            any("HOME=/root" in c and "AWS_DEFAULT_REGION=us-east-1" in c for c in self.calls())
        )

    def test_health_checks_have_a_time_limit(self) -> None:
        self.run_deploy()
        curls = [c for c in self.calls() if c.startswith("curl ")]
        self.assertTrue(curls)
        self.assertTrue(all("--max-time 5" in c for c in curls))

    def test_a_second_deploy_fails_while_one_holds_the_lock(self) -> None:
        lock = self.app.parent / "deploy.lock"
        # `exec sleep` keeps the lock on fd 9 until the test kills it.
        holder = subprocess.Popen(
            ["bash", "-c", f'exec 9>"{lock}"; flock -x 9; echo locked; exec sleep 30'],
            stdout=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), "locked")
        result = self.run_deploy(DEPLOY_LOCK=str(lock))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("another deploy is running", result.stderr)
        self.assertFalse(any(" build" in c for c in self.calls()))

    def test_build_output_is_quiet(self) -> None:
        self.run_deploy()
        build = next(c for c in self.calls() if c.startswith("docker ") and " build" in c)
        self.assertIn("--quiet", build)


if __name__ == "__main__":
    unittest.main()
