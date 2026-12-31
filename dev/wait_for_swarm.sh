#!/bin/sh
# Waits until every service of the Swarm stack runs with all its copies. The arguments are put in front
# of each docker command, to reach a server:  sh dev/wait_for_swarm.sh docker exec server-1
set -eu

while :; do
  services="$("$@" docker service ls --filter label=com.docker.stack.namespace=kairo \
    --format '{{.Name}} {{.Replicas}}')"
  # A finished job is shown as "0/1 (1/1 completed)".
  waiting="$(echo "$services" | grep -vE ' ([1-9][0-9]*)/\1$| \(([1-9][0-9]*)/\2 completed\)$' || true)"
  if [ -n "$services" ] && [ -z "$waiting" ]; then
    exit 0
  fi
  sleep 2
done
