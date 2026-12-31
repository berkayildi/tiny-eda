#!/bin/bash
# Kills a node during a regression. The regression must still finish with every seed.
set -euo pipefail

alert() {
    local found
    found=$(curl -s -G localhost:9090/api/v1/query \
        --data-urlencode 'query=ALERTS{alertname="NodeDown",alertstate="firing"}')
    [[ $found == *'"node":"n3"'* ]]
}

wait_for() {
    for _ in $(seq 120); do
        if "$@"; then return 0; fi
        sleep 1
    done
    echo "timeout: $*" >&2
    return 1
}

no_alert() { ! alert; }

tasks_on_n3() {
    docker compose exec -T admin squeue --noheader --states=RUNNING --nodelist=n3 --format=%F
}

busy() { [[ -n $(tasks_on_n3) ]]; }

cleanup() {
    docker compose start n3 >/dev/null 2>&1
    # Only this drill has jobs in the queue
    docker compose exec -T admin scancel --name=regress
}

if [[ -n $(docker compose exec -T admin squeue --noheader) ]]; then
    echo "the queue is not empty" >&2
    exit 1
fi
trap cleanup EXIT
start=$SECONDS
docker compose exec -T -u eda -w /workspace admin \
    python3 -m tinyeda regress --seeds 24000 --tasks 48 &
regression=$!
wait_for busy
job=$(tasks_on_n3 | head -1)
docker compose kill n3
echo "== n3 killed after $((SECONDS - start)) s"
wait_for alert
echo "== NodeDown fires after $((SECONDS - start)) s"
docker compose start n3
wait_for no_alert
echo "== NodeDown resolved after $((SECONDS - start)) s"
wait "$regression"
again=$(docker compose exec -T admin scontrol --oneliner show job "$job" | grep -c 'Restarts=[1-9]') || true
if [ "$again" = 0 ]; then
    echo "no task was lost, so the drill proves nothing" >&2
    exit 1
fi
echo "== Slurm started $again tasks again"
echo "== regression passed after $((SECONDS - start)) s"
