#!/usr/bin/env bash
# Only for the dedicated lab spaces and namespace created by setup.sh.
set -euo pipefail
ate=(kubectl ate --context kind-kind)
"${ate[@]}" delete actor case-42 -a lab-support
"${ate[@]}" delete actor build-718 -a lab-release
for role in support release; do
  "${ate[@]}" delete actor-template "$role-v1" -a "lab-$role"
  "${ate[@]}" delete atespace "lab-$role"
done
kubectl --context kind-kind delete namespace company-agents-lab
