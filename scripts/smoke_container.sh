#!/usr/bin/env bash
# Build the image, run it on a free local port, and check the single origin.
set -euo pipefail
cd "$(dirname "$0")/.."

image=tribunal:smoke
docker build --quiet --tag "$image" .
container=$(docker run --detach --rm --env PORT=9000 --publish 127.0.0.1::9000 "$image")
network="tribunal-smoke-$$"
work=$(mktemp -d)
cleanup() {
  docker stop --time 1 "$container" "$network-app" "$network-db" >/dev/null 2>&1 || true
  docker rm --force "$network-app" >/dev/null 2>&1 || true
  docker network rm "$network" >/dev/null 2>&1 || true
  docker volume rm "$network-secrets" >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
base="http://$(docker port "$container" 9000/tcp | head -1)"

wait_for() { # command
  for _ in $(seq 1 60); do
    "$@" >/dev/null 2>&1 && return
    sleep 0.25
  done
  echo "FAIL timed out: $*" >&2
  exit 1
}
wait_for curl -fsS -m 2 "$base/api/health"

expect() { # path, expected status, text the body must contain
  local body status
  body=$(curl -sS -m 10 -w '\n%{http_code}' "$base$1")
  status=${body##*$'\n'}
  if [[ "$status" != "$2" || "$body" != *"$3"* ]]; then
    echo "FAIL $1: status $status, body: $body" >&2
    exit 1
  fi
  echo "ok   $1 -> $status"
}

expect /api/health 200 '"status":"ok"'
expect / 200 '<title>Tribunal</title>'
expect /trials/example 200 '<title>Tribunal</title>'
expect /api/unknown 404 'Not Found'
expect /api/case 401 'sign_in_required'
expect /api/trials 401 'sign_in_required'
expect /api/session 200 '"unavailable"'
expect /api/models 200 '"synthetic":true'
expect /api/storage 200 'not_configured'
expect /licenses/third-party.txt 200 'SIL OPEN FONT LICENSE'
asset=$(curl -fsS "$base/" | grep -oE '/assets/[^"]+\.js' | head -1)
expect "$asset" 200 'Service is running'

assignments=$(for role in jon_snow tyrion_lannister daenerys_targaryen grey_worm judge_a judge_b judge_c; do
  printf ',"%s":"synthetic/model-1"' "$role"
done)
sample() { # scenario or nothing, expected trial status
  local body
  body=$(curl -fsS -m 10 -H 'Content-Type: application/json' "$base/api/sample-trials" \
    -d "{\"mode\":\"single_model\",\"assignments\":{${assignments:1}}${1:+,\"scenario\":\"$1\"}}")
  [[ "$body" == '{"sample":true,'*"\"status\":\"$2\",\"error_category\""* ]] ||
    { echo "FAIL sample $1: $body" >&2; exit 1; }
  echo "ok   sample ${1:-by default} -> $2, labeled"
}
sample "" completed
sample retried completed
sample in_progress running_advocates
sample recovered completed_recovered
sample advocate_failed failed
sample judge_failed failed
sample outcome_unknown failed

private=$(docker exec "$container" sh -c 'find /srv -name charge_sheet.json -o -name "*.docx"')
[[ -z "$private" ]] || { echo "FAIL image contains private assets: $private" >&2; exit 1; }
echo "ok   image contains no private case assets"
user=$(docker exec "$container" id -un)
[[ "$user" == tribunal ]] || { echo "FAIL container runs as $user" >&2; exit 1; }
echo "ok   runs as non-root user $user"

# Real models stay off: a key alone changes nothing, and switching them on half-ready stops the app.
fake_key=sk-or-smoke-not-a-real-key
found=$(docker run --rm --env "OPENROUTER_API_KEY=$fake_key" "$image" \
  python -c "from app.main import app, load_live; import os; print(load_live(os.environ))")
[[ "$found" == None ]] || { echo "FAIL a key alone enabled live inference" >&2; exit 1; }
if refused=$(docker run --rm --env "OPENROUTER_API_KEY=$fake_key" --env TRIBUNAL_LIVE_INFERENCE=enabled \
  "$image" python -c "import app.main" 2>&1); then
  echo "FAIL live inference started without a database" >&2; exit 1
fi
[[ "$refused" == *"needs TRIBUNAL_DATABASE_URL"* && "$refused" != *"$fake_key"* ]] ||
  { echo "FAIL unexpected refusal" >&2; exit 1; }
echo "ok   live inference is off by default and refuses to start half-ready"

# The same image with a disposable database: migrate, then report ready.
docker network create "$network" >/dev/null
docker run --detach --rm --name "$network-db" --network "$network" --tmpfs /var/lib/postgresql/data \
  --env POSTGRES_HOST_AUTH_METHOD=trust postgres:17-alpine >/dev/null
# An invented case with its own manifest stands in for the private one.
(cd backend && uv run python -c \
  "import sys; from pathlib import Path; from tests.synthetic_case import write_case; write_case(Path(sys.argv[1]))" \
  "$work/case")
chmod -R a+rX "$work"
# As on Render: the case is one secret file that only root and group 1000 can read.
(cd backend && uv run python -c \
  "import sys; from pathlib import Path; from app.case_assets import bundle_case; print(bundle_case(Path(sys.argv[1])))" \
  "$work/case") | docker run --rm --interactive --volume "$network-secrets:/etc/secrets" postgres:17-alpine \
  sh -c 'umask 077; cat > /etc/secrets/case-bundle.json; chown -R 0:1000 /etc/secrets; chmod 750 /etc/secrets; chmod 640 /etc/secrets/*'
administrator="postgresql://postgres@$network-db/postgres"
docker run --detach --name "$network-app" --network "$network" --publish 127.0.0.1::8000 \
  --volume "$network-secrets:/etc/secrets:ro" --env TRIBUNAL_ASSET_DIR=/etc/secrets \
  --volume "$work/case-manifest.json:/srv/app/case_manifest.json:ro" \
  --env TRIBUNAL_CLIENT_ADDRESS_HEADER=CF-Connecting-IP \
  --env "TRIBUNAL_DATABASE_URL=postgresql://tribunal_app@$network-db/postgres" "$image" >/dev/null
base="http://$(docker port "$network-app" 8000/tcp | head -1)"
wait_for curl -fsS -m 2 "$base/api/health"
wait_for docker exec "$network-db" pg_isready --host 127.0.0.1 --username postgres
docker exec "$network-db" psql --quiet --username postgres --command 'CREATE ROLE tribunal_app LOGIN'
expect /api/storage 200 'needs_migration'
docker exec --env "TRIBUNAL_DATABASE_URL=$administrator" "$network-app" python -c \
  "import os; from app.database import connect; from app.database_access import prepare; prepare(connect(os.environ['TRIBUNAL_DATABASE_URL']))" \
  >/dev/null 2>&1
expect /api/storage 200 '"ready"'

# A trial left behind by a stopped app is settled when the app starts again.
docker exec --interactive --env "TRIBUNAL_DATABASE_URL=$administrator" "$network-app" python - >/dev/null <<'PYTHON'
import os
from uuid import uuid4
from app.database import connect
from app.main import MODEL_ALLOWLIST
from app.model_config import load_allowlist
from app.roles import ROLES
from app.sample import SAMPLE_CASE
from app.store import TrialStore
store = TrialStore(connect(os.environ["TRIBUNAL_DATABASE_URL"]))
allowlist = load_allowlist(MODEL_ALLOWLIST)
models = dict.fromkeys((role.id for role in ROLES), allowlist.ids[0])
trial = store.start_trial(store.add_reviewer("Smoke"), SAMPLE_CASE, "single_model", models, allowlist)
store.advance_trial(trial, "running_advocates")
store.begin_attempt(trial, "jon_snow", uuid4())
PYTHON
docker restart --time 1 "$network-app" >/dev/null
base="http://$(docker port "$network-app" 8000/tcp | head -1)"
wait_for curl -fsS -m 2 "$base/api/health"
outcome() {
  docker exec "$network-db" psql --username postgres --tuples-only --no-align --command \
    "SELECT trials.status, trials.error_category, model_calls.status FROM trials JOIN model_calls ON trial_id = trials.id"
}
sleep 2
[[ "$(outcome)" == 'running_advocates||pending' ]] ||
  { echo "FAIL a call that may still be answered was settled: $(outcome)" >&2; exit 1; }
# Waiting takes minutes, so move the trial into the past. Only a superuser can do this.
docker exec "$network-db" psql --quiet --username postgres --command \
  "SET session_replication_role = replica;
   UPDATE trials SET created_at = created_at - interval '1 hour', started_at = started_at - interval '1 hour';
   UPDATE model_calls SET created_at = created_at - interval '1 hour'"
docker restart --time 1 "$network-app" >/dev/null
base="http://$(docker port "$network-app" 8000/tcp | head -1)"
wait_for curl -fsS -m 2 "$base/api/health"
settled() { [[ "$(outcome)" == 'failed|interrupted|uncertain' ]]; }
wait_for settled
echo "ok   interrupted trial settled after a restart: $(outcome)"

# A reviewer signs in, starts a trial and leaves. It finishes, and survives a restart.
if docker exec "$network-app" python -m app.manage_reviewers add Intruder >/dev/null 2>&1; then
  echo "FAIL the app's own account can add reviewers" >&2; exit 1
fi
code=$(docker exec --env "TRIBUNAL_DATABASE_URL=$administrator" "$network-app" python -m app.manage_reviewers add Smoke | sed -n 's/^Access code: //p')
api() { # method, path, optional body
  curl -fsS -m 10 -X "$1" -H "Cookie: $cookie" -H 'Content-Type: application/json' "$base$2" ${3:+-d "$3"}
}
sign_in() {
  cookie=$(curl -fsS -m 10 -D - -o /dev/null -H 'Content-Type: application/json' "$base/api/session" \
    -d "{\"code\":\"$code\"}" | sed -n 's/^set-cookie: \([^;]*\);.*/\1/p')
  [[ "$cookie" == __Host-tribunal_session=* ]] || { echo "FAIL no session cookie" >&2; exit 1; }
}
sign_in
api GET /api/case | grep -q 'kettle' || { echo "FAIL signed-in reviewer can't read the case" >&2; exit 1; }
expect /api/case 401 'sign_in_required'
start="{\"mode\":\"single_model\",\"assignments\":{${assignments:1}},\"request_id\":\"$(uuidgen)\"}"
trial=$(api POST /api/trials "$start" | sed -n 's/.*"trial_id":"\([^"]*\)".*/\1/p')
[[ "$(api POST /api/trials "$start")" == *"$trial"* ]] || { echo "FAIL repeated start" >&2; exit 1; }
completed() { [[ "$(api GET "/api/trials/$trial")" == *'"status":"completed","error_category"'* ]]; }
wait_for completed
before=$(api GET "/api/trials/$trial")
docker restart --time 5 "$network-app" >/dev/null
base="http://$(docker port "$network-app" 8000/tcp | head -1)"
wait_for curl -fsS -m 2 "$base/api/health"
sign_in
[[ "$(api GET "/api/trials/$trial")" == "$before" ]] || { echo "FAIL replay differs" >&2; exit 1; }
[[ "$(docker exec "$network-db" psql --username postgres --tuples-only --no-align --command \
  "SELECT count(*) FROM model_calls WHERE trial_id = '$trial'")" == 7 ]] || { echo "FAIL calls" >&2; exit 1; }
echo "ok   trial completed unwatched and replays unchanged after a restart, with 7 calls"
# Reading the exports and the rerun setup changes nothing. Only a confirmed rerun starts a trial.
[[ "$(api GET "/api/trials/$trial/protocol")" == *'"schema_name": "tribunal.trial-protocol"'* ]] || { echo "FAIL protocol" >&2; exit 1; }
[[ "$(api GET "/api/trials/$trial/ledger")" == *'"schema_name": "tribunal.model-calls"'* ]] || { echo "FAIL ledger" >&2; exit 1; }
[[ "$(api GET "/api/trials/$trial/rerun")" == *'"obstacles":[]'* ]] || { echo "FAIL rerun setup" >&2; exit 1; }
expect "/api/trials/$trial/protocol" 401 'sign_in_required'
[[ "$(api GET "/api/trials/$trial")" == "$before" ]] || { echo "FAIL an export changed the trial" >&2; exit 1; }
original=$trial
trial=$(api POST "/api/trials/$original/rerun" "{\"request_id\":\"$(uuidgen)\",\"confirmed\":true}" | sed -n 's/.*"trial_id":"\([^"]*\)".*/\1/p')
[[ -n "$trial" && "$trial" != "$original" ]] || { echo "FAIL rerun" >&2; exit 1; }
wait_for completed
[[ "$(api GET "/api/trials/$original")" == "$before" ]] || { echo "FAIL the rerun changed the original" >&2; exit 1; }
echo "ok   exports need a session and change nothing, and a rerun is a new trial"
# A stop signal during a trial, as in a deployment. Render waits 30 seconds before it ends the app.
start="{\"mode\":\"single_model\",\"assignments\":{${assignments:1}},\"request_id\":\"$(uuidgen)\"}"
trial=$(api POST /api/trials "$start" | sed -n 's/.*"trial_id":"\([^"]*\)".*/\1/p')
sleep 1
began=$SECONDS
docker stop --time 30 "$network-app" >/dev/null
took=$((SECONDS - began))
exit_code=$(docker inspect --format '{{.State.ExitCode}}' "$network-app")
[[ $took -lt 28 && "$exit_code" != 137 ]] || { echo "FAIL stopping took ${took}s, exit $exit_code" >&2; exit 1; }
docker start "$network-app" >/dev/null
base="http://$(docker port "$network-app" 8000/tcp | head -1)"
wait_for curl -fsS -m 2 "$base/api/health"
completed || { echo "FAIL the running trial was lost by an orderly stop" >&2; exit 1; }
echo "ok   an orderly stop let the running trial finish in ${took}s, and the session survived the restart"
if docker logs "$network-app" 2>&1 | grep -qF -e "$code" -e "${cookie#*=}"; then
  echo "FAIL a code or token was logged" >&2; exit 1
fi
echo "ok   no access code or session token in the log"

docker stop --time 1 "$network-db" >/dev/null
expect /api/storage 200 'unavailable'
expect /api/health 200 '"status":"ok"'
echo "Container smoke test passed"
