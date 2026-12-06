# Image the sandbox runs checks in. Tools are pinned so results are reproducible.
#   Python: ruff (linter) and pytest.
#   JavaScript/TypeScript: Node.js 24 LTS with npm, and Biome (linter, zero config).
# The sandbox has no network while checks run. Project dependencies are installed
# in a separate step (with network, install scripts disabled) when tests need them.
FROM node:24-bookworm-slim AS node

FROM python:3.12-slim
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
 && pip install --no-cache-dir ruff==0.17.6 pytest==9.2.0 \
 && npm install -g --no-fund --no-audit @biomejs/biome@2.6.8 \
 && npm cache clean --force
