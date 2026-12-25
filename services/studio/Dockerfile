# The online judge demo (WEB-062, ADR-0141): the screens and the service in one container. Build from the repo root:
#   docker build -f services/studio/Dockerfile .
# It needs BuildKit, Docker's usual builder. The older one does not read Dockerfile.dockerignore; the check after the COPY lines stops it.
# No secret is needed to build it and none may be added here: settings come from the host at run time (README.md).

FROM node:22.23.5-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS screens
ENV CI=1 NEXT_TELEMETRY_DISABLED=1 NEXT_PUBLIC_DEMO_ONLINE=1
WORKDIR /src
RUN corepack enable
COPY docs/brand docs/brand
COPY web web
WORKDIR /src/web
RUN pnpm install --frozen-lockfile
RUN cd app && pnpm build

FROM python:3.12.16-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DEMO_STATIC=/app/web/app/out DEMO_DB=/data/demo.sqlite PORT=8080
WORKDIR /app
COPY services/studio/requirements-online.txt /tmp/requirements-online.txt
RUN pip install --no-cache-dir --only-binary=:all: --no-deps --require-hashes -r /tmp/requirements-online.txt \
    && useradd --system --uid 10001 --home-dir /nonexistent --shell /usr/sbin/nologin demo \
    && install -d -o demo -g demo -m 700 /data
COPY contracts contracts
COPY services services
COPY components/compliance components/compliance
COPY docs/brand/tokens docs/brand/tokens
COPY web/app/messages web/app/messages
COPY web/app/vercel.json web/app/vercel.json
COPY web/app/demo-pages.json web/app/demo-pages.json
RUN extra="$(find /app -type f -path '*/tests/*' ! -path '*/control-plane/tests/identity/mfa_helpers.py')"; \
    test -z "$extra" || { echo "Build with BuildKit: here are files that Dockerfile.dockerignore leaves out"; exit 1; }
COPY --from=screens /src/web/app/out web/app/out
USER demo
EXPOSE 8080
# One worker: the sealed decisions live in this process. Host health checks use /healthz. The worker class and no
# keep-alive bound the time one slow visitor holds a thread; the host's proxy must still buffer requests and replies (README).
# 120 seconds for the start: it goes a judge's whole way once before the first visitor (rehearsal.py), and a slow host takes longer.
CMD ["sh", "-c", "exec gunicorn --workers 1 --threads 48 --worker-class services.studio.worker.Worker --timeout 120 --keep-alive 0 --bind 0.0.0.0:${PORT} --worker-tmp /dev/shm --no-control-socket 'services.studio.online:create_app()'"]
