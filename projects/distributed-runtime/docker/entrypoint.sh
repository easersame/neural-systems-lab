#!/bin/sh
set -eu

role="${RUNTIME_ROLE:?RUNTIME_ROLE is required}"
scenario="${RUNTIME_SCENARIO:?RUNTIME_SCENARIO is required}"
port="${RUNTIME_PORT:-50051}"

if [ "$role" = "worker" ]; then
    netem_arguments="$(runtime --scenario "$scenario" --print-netem)"
    if [ "$netem_arguments" != "none" ]; then
        set -- $netem_arguments
        if ! tc qdisc replace dev eth0 root netem "$@"; then
            echo "netem is unavailable in the Docker host kernel; run this simulation on a Linux kernel with sch_netem enabled." >&2
            exit 78
        fi
    fi
    exec runtime \
        --scenario "$scenario" \
        --role worker \
        --coordinator-host "${RUNTIME_COORDINATOR_HOST:-coordinator}" \
        --worker-id "${HOSTNAME:-worker}" \
        --port "$port"
fi

if [ "$role" = "coordinator" ]; then
    report="${RUNTIME_REPORT:-/reports/runtime-report.json}"
    event_log="${RUNTIME_EVENT_LOG:-}"
    mkdir -p "$(dirname "$report")"
    if [ -n "$event_log" ]; then
        mkdir -p "$(dirname "$event_log")"
        exec runtime --scenario "$scenario" --role coordinator --port "$port" --report "$report" --event-log "$event_log"
    fi
    exec runtime --scenario "$scenario" --role coordinator --port "$port" --report "$report"
fi

echo "Unsupported RUNTIME_ROLE: $role" >&2
exit 2
