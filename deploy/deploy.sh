#!/usr/bin/env bash
# Runs one AgroPilot release on this server with Docker Compose. The deploy workflow copies
# compose.yaml and this script to the server and runs the script as ubuntu. A clean server and
# one deployed 20 times end in the same state.
set -euo pipefail

cd "$(dirname "$0")/.."    # the folder that holds compose.yaml

log() { printf '\n==> %s\n' "$*"; }
fail() { echo "$*" >&2; exit 1; }

log "Inputs"
# The user check also protects a developer's own .env: this script replaces that file.
[ "$(id -un)" = ubuntu ] || fail "Run this as ubuntu, on the server."
# Hex only, so the password can go into DATABASE_URL without percent-encoding. Never printed.
[[ "${POSTGRES_PASSWORD:-}" =~ ^[0-9a-f]{32,}$ ]] \
  || fail "POSTGRES_PASSWORD must be at least 32 lowercase hex characters (openssl rand -hex 24)."
[[ "${IMAGE_TAG:-}" =~ ^[0-9a-f]{40}$ ]] || fail "IMAGE_TAG must be a full commit SHA."
for name in DOCKERHUB_USER AWS_S3_BUCKET AWS_REGION; do
  [[ "${!name:-}" =~ ^[A-Za-z0-9._-]+$ ]] || fail "$name is missing or not valid."
done
echo "Release $IMAGE_TAG"

log "Old setup"
# Temporary, until the move from systemd to Compose is finished: stop before changing anything
# if the old setup still runs. It uses the same ports, and its database must be backed up first.
for unit in registry weather planner frontend; do
  if systemctl is-active --quiet "$unit.service"; then
    fail "The old $unit.service is still running. Back up and stop the old setup first."
  fi
done
if command -v docker >/dev/null && [ -n "$(sudo docker ps -q --filter 'name=^agropilot-pg$')" ]; then
  fail "The old database container agropilot-pg is still running. Back it up and stop it first."
fi
echo "Not running."

log "Docker"
if ! docker compose version >/dev/null 2>&1; then
  sudo apt-get update
  sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-compose-v2
fi
sudo systemctl enable --now docker.service
docker compose version

log ".env"
# Written from scratch on every run, readable only by ubuntu. Compose fills ${...} from it.
rm -f .env
(
  umask 077
  printf '%s\n' \
    '# Written by deploy/deploy.sh on every deploy. Do not edit it on the server.' \
    "POSTGRES_PASSWORD=$POSTGRES_PASSWORD" \
    "DOCKERHUB_USER=$DOCKERHUB_USER" \
    "IMAGE_TAG=$IMAGE_TAG" \
    "AWS_S3_BUCKET=$AWS_S3_BUCKET" \
    "AWS_REGION=$AWS_REGION" > .env
)

log "Images"
# Downloaded while the current release still runs: a missing image stops the deploy here.
sudo docker compose pull --quiet

log "Database"
sudo docker compose up -d --wait --wait-timeout 60 db
# Creates missing tables and catalogue rows; never changes or deletes existing rows.
sudo docker compose run --rm -T registry python -m scripts.setup_postgres
# Demo data goes only into an empty database, so a deploy never brings back deleted demo rows.
farms=$(sudo docker compose exec -T db psql -U agropilot -d registry -tAc 'SELECT count(*) FROM farms')
if [ "$farms" = 0 ]; then
  sudo docker compose run --rm -T registry python -m scripts.setup_postgres --demo
  # The seed's seasons are over, so move North block into season (planted 60 days ago).
  sudo docker compose exec -T db psql -U agropilot -d registry -v ON_ERROR_STOP=1 -c \
    "UPDATE plots SET planting_date = to_char(CURRENT_DATE - 60, 'YYYY-MM-DD') WHERE id = 'c8f3d1b0-4d2e-5a1b-8b22-1d6e3f702002'"
else
  echo "$farms farms exist; demo data not loaded."
fi

log "Start"
# --wait fails if a service crashes or its healthcheck does not pass, and that fails the deploy.
if ! sudo docker compose up -d --wait --wait-timeout 120 --remove-orphans; then
  sudo docker compose ps -a >&2
  sudo docker compose logs --tail 30 >&2
  fail "Release $IMAGE_TAG did not become healthy."
fi
sudo docker compose ps

log "Old images"
# Keep this release and the last one that deployed successfully, so a rollback needs no download.
# .last_release changes only after a success, so a failed release never counts as the last one.
last_release=$(cat .last_release 2>/dev/null || true)
if [ "$last_release" != "$IMAGE_TAG" ]; then
  echo "$IMAGE_TAG" > .last_release
  for image in $(sudo docker images --filter "reference=$DOCKERHUB_USER/*" --format '{{.Repository}}:{{.Tag}}'); do
    tag=${image##*:}
    if [ "$tag" != "$IMAGE_TAG" ] && [ "$tag" != "$last_release" ]; then
      # The release already runs, so an image that cannot be removed does not fail the deploy.
      sudo docker rmi "$image" >/dev/null && echo "Removed $image" || echo "Kept $image"
    fi
  done
  echo "Kept releases: $IMAGE_TAG ${last_release:-(no earlier one)}"
else
  echo "Same release as last time; nothing to remove."
fi

log "Deployed $IMAGE_TAG"
