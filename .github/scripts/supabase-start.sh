#!/usr/bin/env bash
# Start a disposable local Supabase stack for CI. The pinned CLI pulls images from public.ecr.aws.
# Its anonymous data quota is shared by GitHub's runner IP addresses and can be exhausted
# ("toomanyrequests: Data limit exceeded"). Then retry once with the same images from Docker Hub.
set -euo pipefail
cli="$1"
log="$2"
services=storage-api,imgproxy,realtime,studio,mailpit,postgres-meta,edge-runtime,logflare,vector,supavisor
if "$cli" start -x "$services" > "$log" 2>&1; then
  exit 0
fi
if ! grep -q 'toomanyrequests' "$log"; then
  cat "$log"
  exit 1
fi
echo '::warning::Supabase-images kunne ikke hentes fra public.ecr.aws (kvote). Prøver Docker Hub.'
"$cli" stop --no-backup >> "$log" 2>&1 || true
INTERNAL_IMAGE_REGISTRY=docker.io "$cli" start -x "$services" >> "$log" 2>&1 || { tail -40 "$log"; exit 1; }
