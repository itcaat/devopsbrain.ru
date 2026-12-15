#!/usr/bin/env bash
set -euo pipefail
ate=(kubectl ate --context kind-kind)
for actor in work fresh; do
  "${ate[@]}" delete actor "$actor" -a lab-code
done
"${ate[@]}" delete actor-template python-v1 -a lab-code
"${ate[@]}" delete atespace lab-code
kubectl --context kind-kind delete namespace company-agents-lab
