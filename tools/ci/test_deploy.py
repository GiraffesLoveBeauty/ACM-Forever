"""Exercise the real installer with temporary files and fake host services."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import textwrap
import unittest


INSTALLER = Path(__file__).resolve().parents[2] / "feat/api/deploy/install-feat.sh"
SERVICE = "acm-forever-webui.service"


@unittest.skipUnless(os.name == "posix", "Installer requires a Linux host")
class DeploymentRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="acm-deploy-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.target = self.root / "acm-forever-feat"
        self.data = self.root / "acm-forever-data"
        self.services = self.root / "services"
        self.commands = self.root / "commands"
        self.binaries = self.root / "installed-bin"
        self.state = self.root / "state"
        for directory in (self.data, self.services, self.commands, self.binaries, self.state):
            directory.mkdir()
        self.write(self.target / "VERSION", "old")
        self.write(self.data / ".env", "synthetic-test-config")
        self.write(self.data / "venv/bin/python", "old-python")
        self.write(self.data / "database.sqlite3", "keep-database")
        self.write(self.data / "uploads/image", "keep-upload")
        self.write(self.services / SERVICE, "old-unit")
        self.write(self.binaries / "acm-logs", "old-logs")
        self.write(self.state / "active", "")
        self.write(self.state / "enabled", "")
        package = self.root / "package"
        self.write(package / "VERSION", "new")
        self.write(package / "web/dist/index.html", "tested-frontend")
        self.write(package / "api/requirements.txt", "synthetic-dependency")
        self.write(package / f"api/deploy/{SERVICE}", "new-unit")
        self.write(package / "api/deploy/acm-logs", "new-logs")
        with tarfile.open(self.root / "acm-forever-feat.tar.gz", "w:gz") as archive:
            archive.add(package, arcname=".")

        self.command("id", "echo 0")
        self.command("sleep", "exit 0")
        self.command("journalctl", "echo 'synthetic service log'")
        self.command("python3", '''
            mkdir -p "$3/bin"
            cp "$CI_STATE/python-template" "$3/bin/python"
            chmod +x "$3/bin/python"
        ''')
        self.write(self.state / "python-template", '#!/bin/sh\n[ "$CI_FAIL" != dependencies ]\n')
        self.command("systemctl", '''
            echo "$*" >> "$CI_STATE/calls"
            case "$1" in
              is-active) test -f "$CI_STATE/active" ;;
              is-enabled) test -f "$CI_STATE/enabled" ;;
              stop) rm -f "$CI_STATE/active" ;;
              start)
                [ "${CI_ROLLBACK_FAIL:-}" != true ] || exit 1
                touch "$CI_STATE/active" ;;
              restart)
                [ "$CI_FAIL" != restart ] || exit 1
                touch "$CI_STATE/active" ;;
              enable) touch "$CI_STATE/enabled" ;;
              disable) rm -f "$CI_STATE/enabled" ;;
              daemon-reload) exit 0 ;;
              *) exit 1 ;;
            esac
        ''')
        self.command("curl", '''
            if [ "$CI_FAIL" = health ] && [ "$(cat "$ACM_DEPLOY_ROOT/acm-forever-feat/VERSION")" = new ]; then
              exit 1
            fi
        ''')
        real_install = shlex.quote(shutil.which("install"))
        self.command("install", f'''
            if [ "$CI_FAIL" = service-install ] && [ "$3" = "$ACM_DEPLOY_ROOT/acm-forever-feat/api/deploy/{SERVICE}" ]; then
              exit 1
            fi
            exec {real_install} "$@"
        ''')
        real_mv = shlex.quote(shutil.which("mv"))
        self.command("mv", f'''
            if [ "$CI_FAIL" = code-install ]; then
              case "$1" in */.acm-forever-feat.stage.*) exit 1 ;; esac
            fi
            exec {real_mv} "$@"
        ''')

    @staticmethod
    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)

    def command(self, name, body):
        path = self.commands / name
        self.write(path, "#!/bin/sh\nset -eu\n" + textwrap.dedent(body))
        path.chmod(0o755)

    def run_install(self, failure="", start=True, rollback_failure=False):
        result = subprocess.run(
            ["bash", str(INSTALLER)],
            env={**os.environ, "PATH": str(self.commands) + os.pathsep + os.environ["PATH"],
                 "ACM_DEPLOY_ROOT": str(self.root), "ACM_DEPLOY_SERVICE_DIR": str(self.services),
                 "ACM_DEPLOY_BIN_DIR": str(self.binaries), "ACM_DEPLOY_START_SERVICE": str(start).lower(),
                 "CI_STATE": str(self.state), "CI_FAIL": failure,
                 "CI_ROLLBACK_FAIL": str(rollback_failure).lower()},
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual((self.data / "database.sqlite3").read_text(), "keep-database")
        self.assertEqual((self.data / "uploads/image").read_text(), "keep-upload")
        return result

    def assert_previous_restored(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.target / "VERSION").read_text(), "old")
        self.assertEqual((self.data / "venv/bin/python").read_text(), "old-python")
        self.assertEqual((self.services / SERVICE).read_text(), "old-unit")
        self.assertEqual((self.binaries / "acm-logs").read_text(), "old-logs")
        self.assertTrue((self.state / "active").exists())
        self.assertTrue((self.state / "enabled").exists())

    def test_success_replaces_legacy_environment_after_checks(self):
        result = self.run_install()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.target / "VERSION").read_text(), "new")
        self.assertTrue((self.data / "venv").is_symlink())
        self.assertEqual((self.services / SERVICE).read_text(), "new-unit")
        self.assertFalse(list(self.root.glob(".acm-forever-feat.backup.*")))
        self.assertLess((self.state / "calls").read_text().index("restart"),
                        (self.state / "calls").read_text().index("enable acm"))

    def test_dependency_failure_does_not_stop_live_service(self):
        result = self.run_install("dependencies")
        self.assert_previous_restored(result)
        self.assertNotIn("stop ", (self.state / "calls").read_text())
        self.assertFalse(list((self.data / "venvs").glob("venv.*")))

    def test_code_swap_failure_restores_previous_directory(self):
        self.assert_previous_restored(self.run_install("code-install"))

    def test_service_install_failure_restores_code_and_dependencies(self):
        self.assert_previous_restored(self.run_install("service-install"))

    def test_restart_failure_restores_and_starts_previous_service(self):
        self.assert_previous_restored(self.run_install("restart"))

    def test_health_failure_restores_and_checks_previous_service(self):
        result = self.run_install("health")
        self.assert_previous_restored(result)
        self.assertIn("Previous deployment restored", result.stderr)

    def test_rollback_failure_is_reported_and_recovery_files_retained(self):
        result = self.run_install("health", rollback_failure=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("manual recovery is required", result.stderr)
        self.assertTrue(list(self.root.glob(".acm-forever-feat.backup.*")))
        self.assertEqual((self.target / "VERSION").read_text(), "old")

    def use_symlink_environment(self):
        previous = self.data / "venvs/venv.PREVIOUS"
        previous.parent.mkdir()
        (self.data / "venv").rename(previous)
        (self.data / "venv").symlink_to(previous)
        return previous

    def test_failure_restores_previous_environment_symlink(self):
        previous = self.use_symlink_environment()
        self.assert_previous_restored(self.run_install("health"))
        self.assertEqual((self.data / "venv").resolve(), previous)

    def test_success_removes_obsolete_installer_owned_environment(self):
        previous = self.use_symlink_environment()
        result = self.run_install()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(previous.exists())

    def test_first_deployment_failure_restores_absence_and_disabled_service(self):
        shutil.rmtree(self.target)
        shutil.rmtree(self.data / "venv")
        (self.services / SERVICE).unlink()
        (self.binaries / "acm-logs").unlink()
        (self.state / "active").unlink()
        (self.state / "enabled").unlink()
        result = self.run_install("health")
        self.assertNotEqual(result.returncode, 0)
        for path in (self.target, self.data / "venv", self.services / SERVICE,
                     self.binaries / "acm-logs", self.state / "active", self.state / "enabled"):
            self.assertFalse(path.exists(), str(path))

    def test_manual_install_leaves_stopped_service_stopped(self):
        (self.state / "active").unlink()
        result = self.run_install(start=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.state / "active").exists())
        self.assertEqual((self.target / "VERSION").read_text(), "new")

    def test_manual_install_cannot_replace_a_running_service_without_restart(self):
        self.assert_previous_restored(self.run_install(start=False))

    def test_start_requires_existing_configuration(self):
        (self.data / ".env").unlink()
        self.assert_previous_restored(self.run_install())


if __name__ == "__main__":
    unittest.main()
