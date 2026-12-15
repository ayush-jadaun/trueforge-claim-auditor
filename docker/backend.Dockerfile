FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY pyproject.toml ./
RUN --mount=type=cache,target=/root/.cache/pip python -c "import subprocess, tomllib; project=tomllib.load(open('pyproject.toml','rb'))['project']; subprocess.check_call(['pip','install',*project['dependencies'],*project['optional-dependencies']['cache']])"
COPY claimaudit/ ./claimaudit/
COPY scripts/ ./scripts/
COPY agent/ ./agent/
COPY policies/ ./policies/
RUN useradd -m -u 1000 audit && mkdir -p /state /app/policies/custom /app/outbox /app/.cache && chown audit:audit /state /app/policies/custom /app/outbox /app/.cache
USER audit
CMD ["python", "-m", "claimaudit.server"]
