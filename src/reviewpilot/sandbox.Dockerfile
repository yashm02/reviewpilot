# Image the sandbox runs checks in. Tools are pinned so results are reproducible.
# Repositories with third-party dependencies need an image that also has those
# installed (pass --sandbox-image); the sandbox itself has no network.
FROM python:3.12-slim
RUN pip install --no-cache-dir ruff==0.17.6 pytest==9.2.0
