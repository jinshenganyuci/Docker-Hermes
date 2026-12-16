#!/usr/bin/env bash
# Initialize a new Linux installation only. Never edit or replace an existing one.
set +x
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")/.."

die() {
    printf '%s\n' "$*" >&2
    exit 1
}

[[ $EUID -eq 0 ]] || die "Run as root to create the two bind mounts for UID 10000."
[[ $# -eq 1 && $1 =~ ^[[:alnum:]][[:alnum:]_.-]{0,63}$ ]] || die "Usage: bash scripts/init.sh LOGIN"
for dir in data workspace; do
    [[ ! -e $dir && ! -L $dir ]] || die "$dir already exists. See docs/DEPLOY.md for existing installations."
done

compose=(docker compose -f compose.yaml)
"${compose[@]}" config --quiet
image=$("${compose[@]}" config --images)
docker image inspect "$image" >/dev/null 2>&1 || die "Image not found locally. Run docker compose -f compose.yaml pull first."

# Keep passwords out of process arguments, the environment and shell history.
unset pass confirm
if [[ -t 0 ]]; then
    IFS= read -r -s -p 'New Hermes Webapp password: ' pass
    printf '\n' >&2
    IFS= read -r -s -p 'Confirm password: ' confirm
    printf '\n' >&2
    [[ $pass == "$confirm" ]] || die "Passwords do not match."
    unset confirm
else
    IFS= read -r pass || [[ -n ${pass:-} ]] || die "Missing password on stdin."
fi
[[ -n ${pass//[[:space:]]/} && $pass != *$'\r'* ]] || die "Use a non-empty single-line password."

mkdir -m 700 -- data workspace
cat > data/config.yaml <<'YAML'
timezone: Asia/Shanghai
display:
  language: zh
webapp:
  enabled: true
  host: 0.0.0.0
  port: 9120
  public_url: "http://127.0.0.1:9120"
bot_desktop:
  placement: auto
  auto_start: true
  idle_stop_minutes: 30
YAML
chown 10000:10000 data data/config.yaml workspace
if ! printf '%s\n' "$pass" | "${compose[@]}" run --rm -T --no-deps --pull never hermes \
    webapp password --username "$1" --password-stdin; then
    unset pass
    die "Login setup failed. Keep the new directories and follow the recovery steps in docs/DEPLOY.md."
fi
unset pass
printf '%s\n' 'Login configured. Start Hermes with docker compose -f compose.yaml up -d --pull never'
