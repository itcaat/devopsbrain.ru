#!/usr/bin/env bash
set -euo pipefail
show() {
  kubectl ate --context kind-kind get actor "$2" -a "$1" -o json |
    jq -r '[.metadata.name, (.status.state | sub("^ACTOR_STATE_"; "")),
      (.status.workerAssignment.workerPod // "—"),
      ([.status.snapshots[]? | select(.durableSnapshot.state == "SNAPSHOT_STORAGE_STATE_COMPLETED")
        | .fidelity | sub("^SNAPSHOT_FIDELITY_"; "")] | first // "—")] | @tsv'
}
{
  printf 'ACTOR\tSTATE\tWORKER POD\tSAVED\n'
  show lab-support case-42
  show lab-release build-718
} | column -t -s $'\t'
