#!/bin/sh
# Waits until every service of the Swarm stack runs with all its copies. The arguments are put in front
# of each docker command, to reach a server:  sh dev/wait_for_swarm.sh docker exec server-1
set -eu

# Prints the services that are not complete yet.
find_incomplete() {
  echo "$services" | while read -r name replicas job; do
    case "$job" in
      "(1/1 completed)") continue ;;
      "") ;;
      *) echo "$name $job"; continue ;;
    esac
    # Not the count from "service ls": it includes copies on a server that is gone.
    running="$("$@" docker service ps "$name" --filter desired-state=running \
      --format '{{.CurrentState}}' < /dev/null | grep -c '^Running' || true)"
    wanted="${replicas#*/}"
    if [ "$running" -ne "$wanted" ] || [ "$wanted" -eq 0 ]; then
      echo "$name $running/$wanted"
    fi
  done
}

before=""
while :; do
  services="$("$@" docker service ls --filter label=com.docker.stack.namespace=kairo \
    --format '{{.Name}} {{.Replicas}}')"
  if [ -n "$services" ]; then
    waiting="$(find_incomplete "$@")"
    if [ -z "$waiting" ]; then
      exit 0
    fi
    if [ "$waiting" != "$before" ]; then
      printf "Waiting for:\n%s\n" "$waiting"
      before="$waiting"
    fi
  fi
  sleep 2
done
