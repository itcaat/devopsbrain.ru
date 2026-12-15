#!/usr/bin/env bash
# Run once in a local kind with Substrate and its counter demo installed.
set -euo pipefail
cd "$(dirname "$0")"
k=(kubectl --context kind-kind)
ate=(kubectl ate --context kind-kind)
worker=$("${k[@]}" get workerpool counter -n ate-demo-counter -o jsonpath='{.spec.workerImage}')
"${k[@]}" create namespace company-agents-lab
sed "s|WORKER_IMAGE|$worker|" pool.yaml | "${k[@]}" create -f -
for role in support release; do
  tag="localhost:5001/company-agents-lab/$role:v1"
  docker build --build-arg "ROLE=$role" -t "$tag" .
  docker push "$tag"
  image=$(docker image inspect "$tag" --format '{{index .RepoDigests 0}}')
  "${ate[@]}" create atespace "lab-$role"
  sed -e "s|ROLE|$role|g" -e "s|AGENT_IMAGE|$image|" template.yaml |
    "${ate[@]}" create actor-template -f -
done
"${ate[@]}" create actor case-42 -a lab-support --template support-v1
"${ate[@]}" create actor build-718 -a lab-release --template release-v1
