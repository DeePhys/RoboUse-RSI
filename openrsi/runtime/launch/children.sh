# Sourced by runtime shell adapters. Only pass a PID captured from their own $!.
stop_child() {
  local child=${1:-} attempts=0
  [ -n "$child" ] || return 0
  if kill -0 "$child" 2>/dev/null; then
    kill -TERM "$child" 2>/dev/null || true
    while kill -0 "$child" 2>/dev/null && [ "$attempts" -lt 50 ]; do
      sleep 0.1
      attempts=$((attempts + 1))
    done
    kill -0 "$child" 2>/dev/null && kill -KILL "$child" 2>/dev/null || true
  fi
  wait "$child" 2>/dev/null || true
}
