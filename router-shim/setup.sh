#!/usr/bin/env bash
# Build the router-shim and its public LLM-Router dependency.
#
# The pinned @quantum-l9/llm-router commit carries its built dist/, which shim.mjs
# imports. A pin whose tree has no dist/ is compiled in place below.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$here"

# --ignore-scripts: installing a package must not be able to execute it. Any
# dependency's preinstall/install/postinstall hook otherwise runs arbitrary code
# on the developer machine or CI runner that merely resolves the tree. Nothing
# here needs those hooks: dist/ comes with the pinned commit or is built below.
echo "[router-shim] installing dependencies..."
npm install --ignore-scripts

dep_dir="node_modules/@quantum-l9/llm-router"
if [ ! -f "$dep_dir/dist/index.js" ]; then
  echo "[router-shim] building @quantum-l9/llm-router from source..."
  # `npm run build` stays: it is this script's own deliberate build step, not a
  # hook a dependency got to choose.
  (cd "$dep_dir" && npm install --ignore-scripts && npm run build)
fi

echo "[router-shim] ready. Provider keys are read from the environment at runtime:"
echo "  OPENROUTER_API_KEY, PERPLEXITY_API_KEY"
