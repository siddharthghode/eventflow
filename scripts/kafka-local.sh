#!/usr/bin/env bash
set -euo pipefail

CONTAINER_NAME="eventflow-kafka"
IMAGE="apache/kafka:4.4.0"
TOPIC="${KAFKA_NOTIFICATION_TOPIC:-notification.events}"
KAFKA_BIN="/opt/kafka/bin"

if ! docker info >/dev/null 2>&1; then
  printf 'Docker daemon is unavailable or inaccessible to this user.\n' >&2
  exit 1
fi

start_broker() {
  if docker container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
    if [[ "$(docker inspect -f '{{.State.Running}}' "$CONTAINER_NAME")" != "true" ]]; then
      docker start "$CONTAINER_NAME" >/dev/null
    fi
  else
    docker run --detach \
      --name "$CONTAINER_NAME" \
      --publish 127.0.0.1:9092:9092 \
      --env KAFKA_NODE_ID=1 \
      --env KAFKA_PROCESS_ROLES=broker,controller \
      --env KAFKA_LISTENERS=PLAINTEXT://0.0.0.0:9092,CONTROLLER://0.0.0.0:9093 \
      --env KAFKA_ADVERTISED_LISTENERS=PLAINTEXT://localhost:9092 \
      --env KAFKA_CONTROLLER_LISTENER_NAMES=CONTROLLER \
      --env KAFKA_CONTROLLER_QUORUM_VOTERS=1@localhost:9093 \
      --env KAFKA_LISTENER_SECURITY_PROTOCOL_MAP=CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT \
      --env KAFKA_INTER_BROKER_LISTENER_NAME=PLAINTEXT \
      --env KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR=1 \
      --env KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR=1 \
      --env KAFKA_TRANSACTION_STATE_LOG_MIN_ISR=1 \
      --env KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS=0 \
      --env KAFKA_NUM_PARTITIONS=3 \
      --env KAFKA_AUTO_CREATE_TOPICS_ENABLE=false \
      --env KAFKA_LOG_DIRS=/tmp/kraft-combined-logs \
      "$IMAGE"
  fi

  for attempt in $(seq 1 60); do
    if docker exec "$CONTAINER_NAME" "$KAFKA_BIN/kafka-broker-api-versions.sh" \
      --bootstrap-server localhost:9092 >/dev/null 2>&1; then
      docker exec "$CONTAINER_NAME" "$KAFKA_BIN/kafka-topics.sh" \
        --bootstrap-server localhost:9092 \
        --create --if-not-exists --topic "$TOPIC" --partitions 3 --replication-factor 1
      printf 'Kafka is ready at localhost:9092; topic %s is available.\n' "$TOPIC"
      return
    fi
    sleep 1
  done

  docker logs --tail 80 "$CONTAINER_NAME"
  printf 'Kafka did not become ready within 60 seconds.\n' >&2
  return 1
}

stop_broker() {
  if docker container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
    docker stop "$CONTAINER_NAME" >/dev/null
    printf 'Stopped %s. Container data is retained for the next start.\n' "$CONTAINER_NAME"
  else
    printf '%s does not exist.\n' "$CONTAINER_NAME"
  fi
}

status_broker() {
  if docker container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
    docker ps --all --filter "name=^/${CONTAINER_NAME}$" \
      --format 'table {{.Names}}\t{{.Status}}\t{{.Image}}'
  else
    printf '%s does not exist.\n' "$CONTAINER_NAME"
  fi
}

case "${1:-}" in
  start) start_broker ;;
  stop) stop_broker ;;
  status) status_broker ;;
  *)
    printf 'Usage: %s {start|stop|status}\n' "$0" >&2
    exit 2
    ;;
esac
