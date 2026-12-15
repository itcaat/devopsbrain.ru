#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
work=http://127.0.0.1:18439
fresh=http://127.0.0.1:18440
request() {
  curl --noproxy '*' --fail-with-body -sS --max-time 120 "$@"
  printf '\n'
}
case "${1:-}" in
  start)
    request -X POST "$work/prepare"
    curl --noproxy '*' --fail-with-body -sS --max-time 30 "$work/bundle" -o review.bundle
    ;;
  pause)
    kubectl ate --context kind-kind suspend actor work -a lab-code --mode=sync >/dev/null
    ;;
  clone)
    request --data-binary @review.bundle "$fresh/clone"
    ;;
  resume)
    kubectl ate --context kind-kind suspend actor fresh -a lab-code --mode=sync >/dev/null
    request "$work/status"
    request -X POST "$work/continue"
    ;;
  *)
    echo 'Usage: bash lab.sh start|pause|clone|resume' >&2
    exit 1
    ;;
esac
bash status.sh
