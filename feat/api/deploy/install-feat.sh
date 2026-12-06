#!/usr/bin/env bash
# The workflow extracts this installer from the tested deployment archive.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo 'Deployment must run as root.' >&2
  exit 1
fi
for executable in python3 curl tar systemctl; do
  command -v "$executable" >/dev/null || { echo "Missing server dependency: $executable" >&2; exit 1; }
done

# Overrides allow failure recovery tests to use disposable directories and services.
deploy_root="${ACM_DEPLOY_ROOT:-/root}"
service_dir="${ACM_DEPLOY_SERVICE_DIR:-/etc/systemd/system}"
bin_dir="${ACM_DEPLOY_BIN_DIR:-/usr/local/bin}"
target="$deploy_root/acm-forever-feat"
archive="$deploy_root/acm-forever-feat.tar.gz"
data_dir="$deploy_root/acm-forever-data"
venv="$data_dir/venv"
service=acm-forever-webui.service
start_service="${ACM_DEPLOY_START_SERVICE:-true}"
case "$start_service" in
  true|false) ;;
  *) echo 'Invalid ACM_DEPLOY_START_SERVICE value.' >&2; exit 1 ;;
esac
was_active=false
was_enabled=false
if systemctl is-active --quiet "$service"; then was_active=true; fi
if systemctl is-enabled --quiet "$service"; then was_enabled=true; fi
if [ "$start_service" = true ] && [ ! -s "$data_dir/.env" ]; then
  echo "Create $data_dir/.env and restore database/uploads before starting the service." >&2
  exit 1
fi
if [ "$start_service" = false ] && [ "$was_active" = true ]; then
  echo 'The service is already running. Enable start_service for a normal deployment.' >&2
  exit 1
fi

stage="$(mktemp -d "$deploy_root/.acm-forever-feat.stage.XXXXXX")"
backup="$(mktemp -d "$deploy_root/.acm-forever-feat.backup.XXXXXX")"
new_venv=''
cutover=false
code_saved=false
code_installed=false
venv_saved=false
venv_installed=false

healthy() {
  local attempt
  for ((attempt = 1; attempt <= 20; attempt++)); do
    if systemctl is-active --quiet "$service" \
      && curl --fail --silent --show-error --max-time 3 http://127.0.0.1:8088/health >/dev/null; then
      return 0
    fi
    sleep 2
  done
  return 1
}

cleanup() {
  local status=$? rollback_ok=true previous_venv=''
  trap - EXIT
  set +e
  if [ "$status" -ne 0 ] && [ "$cutover" = true ]; then
    echo 'Deployment failed; restoring the previous code, dependencies and service files.' >&2
    systemctl stop "$service" || rollback_ok=false
    if [ "$code_installed" = true ]; then
      mv "$target" "$backup/failed-feat" || rollback_ok=false
    fi
    if [ "$code_saved" = true ]; then
      mv "$backup/feat" "$target" || rollback_ok=false
    fi
    if [ "$venv_installed" = true ]; then
      rm -f "$venv" || rollback_ok=false
    fi
    if [ "$venv_saved" = true ]; then
      mv "$backup/venv" "$venv" || rollback_ok=false
    fi
    if [ -f "$backup/service" ]; then
      install -m 0644 "$backup/service" "$service_dir/$service" || rollback_ok=false
    else
      rm -f "$service_dir/$service" || rollback_ok=false
    fi
    if [ -f "$backup/acm-logs" ]; then
      install -m 0755 "$backup/acm-logs" "$bin_dir/acm-logs" || rollback_ok=false
    else
      rm -f "$bin_dir/acm-logs" || rollback_ok=false
    fi
    systemctl daemon-reload || rollback_ok=false
    if [ "$was_enabled" = true ]; then
      systemctl enable "$service" || rollback_ok=false
    else
      systemctl disable "$service" || rollback_ok=false
    fi
    if [ "$was_active" = true ]; then
      systemctl start "$service" && healthy || rollback_ok=false
    fi
    if [ "$rollback_ok" = true ]; then
      echo 'Previous deployment restored. This deployment remains failed.' >&2
    else
      echo 'Rollback did not complete; manual recovery is required.' >&2
      journalctl -u "$service" -n 60 --no-pager
    fi
    echo "Recovery files retained at $backup; new environment: $new_venv" >&2
  elif [ "$status" -ne 0 ]; then
    # Dependencies are prepared separately; failures here never change the live version.
    if [ -n "$new_venv" ]; then rm -rf -- "$new_venv"; fi
    rm -rf -- "$backup"
  else
    # Legacy environments are inside backup; later versions are symlinks to a
    # generated directory. Delete only an exact, installer-owned environment.
    if [ -L "$backup/venv" ]; then
      previous_venv="$(readlink "$backup/venv")"
      if [ "$(dirname "$previous_venv")" = "$data_dir/venvs" ] \
        && [[ "$(basename "$previous_venv")" =~ ^venv\.[a-zA-Z0-9]+$ ]] \
        && [ "$previous_venv" != "$new_venv" ]; then
        rm -rf -- "$previous_venv"
      fi
    fi
    rm -rf -- "$backup"
  fi
  rm -rf -- "$stage"
  rm -f -- "$archive"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

test -s "$archive"
tar -tzf "$archive" >/dev/null
tar -xzf "$archive" -C "$stage"
test -s "$stage/web/dist/index.html"
test -s "$stage/api/deploy/$service"
test -s "$stage/api/deploy/acm-logs"
mkdir -p "$data_dir/venvs" "$service_dir" "$bin_dir"
new_venv="$(mktemp -d "$data_dir/venvs/venv.XXXXXX")"
python3 -m venv "$new_venv"
"$new_venv/bin/python" -m pip install -r "$stage/api/requirements.txt"

# Snapshot service configuration before any live state changes.
if [ -f "$service_dir/$service" ]; then cp -p "$service_dir/$service" "$backup/service"; fi
if [ -f "$bin_dir/acm-logs" ]; then cp -p "$bin_dir/acm-logs" "$backup/acm-logs"; fi
cutover=true
if [ "$was_active" = true ]; then systemctl stop "$service"; fi
if [ -e "$target" ] || [ -L "$target" ]; then
  mv "$target" "$backup/feat"
  code_saved=true
fi
mv "$stage" "$target"
code_installed=true
if [ -e "$venv" ] || [ -L "$venv" ]; then
  mv "$venv" "$backup/venv"
  venv_saved=true
fi
ln -s "$new_venv" "$venv"
venv_installed=true
install -m 0644 "$target/api/deploy/$service" "$service_dir/$service"
install -m 0755 "$target/api/deploy/acm-logs" "$bin_dir/acm-logs"
systemctl daemon-reload
if [ "$start_service" = false ]; then
  echo "Installed code, dependencies and service configuration at $target; startup was disabled."
  exit 0
fi

systemctl restart "$service"
if ! healthy; then
  echo 'New deployment failed its health check.' >&2
  journalctl -u "$service" -n 60 --no-pager
  exit 1
fi
systemctl enable "$service"
echo "Deployed $target; the service is healthy on port 8088."
