#!/usr/bin/env bash
# Build the image, run it on a free local port, and check the single origin.
set -euo pipefail
cd "$(dirname "$0")/.."

image=tribunal:smoke
docker build --quiet --tag "$image" .
container=$(docker run --detach --rm --env PORT=9000 --publish 127.0.0.1::9000 "$image")
trap 'docker stop --time 5 "$container" >/dev/null' EXIT
base="http://$(docker port "$container" 9000/tcp | head -1)"

for _ in $(seq 1 40); do
  curl -fsS -m 2 "$base/api/health" >/dev/null 2>&1 && break
  sleep 0.25
done

expect() { # path, expected status, text the body must contain
  local body status
  body=$(curl -sS -m 5 -w '\n%{http_code}' "$base$1")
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
expect /api/case 503 'case_assets_missing'
expect /api/models 200 '"synthetic":true'
expect /licenses/third-party.txt 200 'SIL OPEN FONT LICENSE'
asset=$(curl -fsS "$base/" | grep -oE '/assets/[^"]+\.js' | head -1)
expect "$asset" 200 'Service is running'

assignments=$(for role in jon_snow tyrion_lannister daenerys_targaryen grey_worm judge_a judge_b judge_c; do
  printf ',"%s":"synthetic/model-1"' "$role"
done)
sample=$(curl -fsS -m 10 -H 'Content-Type: application/json' "$base/api/sample-trials" \
  -d "{\"mode\":\"single_model\",\"assignments\":{${assignments:1}}}")
[[ "$sample" == '{"sample":true,'*'"status":"completed"'* ]] || { echo "FAIL sample: $sample" >&2; exit 1; }
echo "ok   sample trial completes and is labeled"

private=$(docker exec "$container" sh -c 'find /srv -name charge_sheet.json -o -name "*.docx"')
[[ -z "$private" ]] || { echo "FAIL image contains private assets: $private" >&2; exit 1; }
echo "ok   image contains no private case assets"
user=$(docker exec "$container" id -un)
[[ "$user" == tribunal ]] || { echo "FAIL container runs as $user" >&2; exit 1; }
echo "ok   runs as non-root user $user"
echo "Container smoke test passed"
