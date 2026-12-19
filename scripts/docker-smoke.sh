#!/usr/bin/env bash
set -Eeuo pipefail

image="${1:-call-calendar:local}"
if [[ "$#" -gt 1 ]]; then
  printf 'Usage: %s [image]\n' "$0" >&2
  exit 2
fi

timeout_seconds="${DOCKER_SMOKE_TIMEOUT_SECONDS:-30}"
if [[ ! "$timeout_seconds" =~ ^[1-9][0-9]*$ ]]; then
  printf 'DOCKER_SMOKE_TIMEOUT_SECONDS must be a positive integer\n' >&2
  exit 2
fi

for command in docker curl; do
  if ! command -v "$command" >/dev/null 2>&1; then
    printf 'Required command is unavailable: %s\n' "$command" >&2
    exit 2
  fi
done

if ! docker image inspect "$image" >/dev/null 2>&1; then
  printf 'Docker image not found: %s\n' "$image" >&2
  exit 1
fi

tmp_dir="$(mktemp -d)"
container_id=''

cleanup() {
  local exit_code=$?
  if [[ -n "$container_id" ]]; then
    if [[ "$exit_code" -ne 0 ]]; then
      docker logs "$container_id" >&2 || true
    fi
    docker rm --force "$container_id" >/dev/null 2>&1 || true
  fi
  rm -rf "$tmp_dir"
}
trap cleanup EXIT

fail() {
  printf 'Docker smoke test failed: %s\n' "$1" >&2
  exit 1
}

smoke_port() {
  local mode="$1"
  local app_port="$2"
  local host_port
  local base_url
  local health_ready=false
  local response
  local status
  local attempt

  printf 'Checking container on %s port %s...\n' "$mode" "$app_port"
  if [[ "$mode" == default ]]; then
    container_id="$(docker run --detach --rm --publish "127.0.0.1::${app_port}" "$image")" || fail 'could not start container with default PORT'
  else
    container_id="$(docker run --detach --rm --publish "127.0.0.1::${app_port}" --env "PORT=${app_port}" "$image")" || fail "could not start container with PORT=${app_port}"
  fi

  host_port="$(docker port "$container_id" "${app_port}/tcp" | sed -n '1s/.*://p')"
  [[ -n "$host_port" ]] || fail 'Docker did not publish a host port'
  base_url="http://127.0.0.1:${host_port}"

  for ((attempt = 0; attempt < timeout_seconds; attempt++)); do
    if curl --noproxy '*' --silent --fail --max-time 2 "$base_url/api/health" >/dev/null; then
      health_ready=true
      break
    fi
    sleep 1
  done
  [[ "$health_ready" == true ]] || fail "health endpoint did not become ready within ${timeout_seconds}s"

  response="$(curl --noproxy '*' --silent --show-error --fail --max-time 5 "$base_url/api/health")" || fail 'health endpoint request failed'
  [[ "$response" == *'"status":"ok"'* ]] || fail 'health endpoint returned unexpected JSON'

  response="$(curl --noproxy '*' --silent --show-error --fail --max-time 5 "$base_url/api/meeting-types")" || fail 'meeting types API request failed'
  [[ "$response" == '[]' ]] || fail 'meeting types API should be empty on a fresh instance'

  for path in / /booking /owner; do
    response="$(curl --noproxy '*' --silent --show-error --fail --max-time 5 "$base_url$path")" || fail "frontend route did not return HTTP 200: $path"
    case "$response" in
      *'<div id="root">'*) ;;
      *) fail "frontend route did not return the application HTML: $path" ;;
    esac
  done

  status="$(curl --noproxy '*' --silent --show-error --output "$tmp_dir/not-found" --write-out '%{http_code}' --max-time 5 "$base_url/api/unknown-smoke-route")" || fail 'unknown API request failed'
  [[ "$status" == 404 ]] || fail "unknown API route returned HTTP $status instead of 404"
  response="$(<"$tmp_dir/not-found")"
  case "$response" in
    *'<div id="root">'*) fail 'unknown API route was handled by the frontend' ;;
  esac

  docker stop "$container_id" >/dev/null || fail 'container did not stop cleanly'
  container_id=''
  printf 'Passed on %s port %s.\n' "$mode" "$app_port"
}

smoke_port default 10000
smoke_port custom 8080
printf 'Docker smoke test passed for %s.\n' "$image"