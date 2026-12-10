#!/bin/sh
# Refuse to start unless the publisher (internal user 0 in mediamtx.yml) gets a user
# name and a non-blank password from the environment. This holds even if the
# variables are removed from compose.yaml: unset counts as empty.
set -eu

user="${MTX_AUTHINTERNALUSERS_0_USER:-}"
pass="${MTX_AUTHINTERNALUSERS_0_PASS:-}"

if [ -z "$(printf '%s' "$pass" | tr -d '[:space:]')" ]; then
  echo "mediamtx: refusing to start: the publish password is empty." >&2
  echo "Set PUBLISH_PASS in .env (e.g. openssl rand -hex 16); compose passes it as MTX_AUTHINTERNALUSERS_0_PASS." >&2
  exit 78
fi
if [ -z "$user" ]; then
  echo "mediamtx: refusing to start: MTX_AUTHINTERNALUSERS_0_USER (PUBLISH_USER) is empty." >&2
  exit 78
fi

exec /mediamtx "$@"
