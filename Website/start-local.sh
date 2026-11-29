#!/usr/bin/env bash
# Build and serve the standalone website on this machine's loopback interface.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ ! -d node_modules ]]; then
  npm ci
fi
npm run build
exec npm run preview
