#!/bin/bash
# Ensure container hostname resolves (avoids "sudo: unable to resolve host" when using --network=none)
if ! grep -q "$(hostname)" /etc/hosts 2>/dev/null; then
  echo "127.0.0.1 $(hostname)" >> /etc/hosts
fi
exec "$@"
