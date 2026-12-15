#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
k=(kubectl --context kind-kind)
ate=(kubectl ate --context kind-kind)
worker=$("${k[@]}" get workerpool counter -n ate-demo-counter -o jsonpath='{.spec.workerImage}')
tag=localhost:5001/company-agents-lab/python:debug
docker build -t "$tag" .
docker push "$tag"
image=$(docker image inspect "$tag" --format '{{index .RepoDigests 0}}')
"${k[@]}" create namespace company-agents-lab
sed "s|WORKER_IMAGE|$worker|" pool.yaml | "${k[@]}" create -f -
"${ate[@]}" create atespace lab-code
sed "s|AGENT_IMAGE|$image|" template.yaml | "${ate[@]}" create actor-template -f -
for actor in work fresh; do
  "${ate[@]}" create actor "$actor" -a lab-code --template python-v1
done
