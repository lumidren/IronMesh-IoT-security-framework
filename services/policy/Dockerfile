# syntax=docker/dockerfile:1.7
# Build context: services/policy (the module root). GOWORK=off keeps the build independent of
# the repository go.work so the image builds from this directory alone.
FROM golang:1.27-bookworm AS build
WORKDIR /src
ENV CGO_ENABLED=0 GOFLAGS=-trimpath GOWORK=off
COPY go.mod go.sum ./
RUN --mount=type=cache,target=/go/pkg/mod go mod download
COPY . .
RUN --mount=type=cache,target=/go/pkg/mod --mount=type=cache,target=/root/.cache/go-build \
    go build -ldflags="-s -w" -o /out/policy ./cmd/policy

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/policy /policy
USER nonroot:nonroot
EXPOSE 8081
VOLUME ["/var/lib/ironmesh/policy"]
ENV POLICY_LISTEN=:8081 POLICY_STATE_DIR=/var/lib/ironmesh/policy
# Distroless (no curl): the binary's own probe (as in compose).
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s   CMD ["/policy", "healthcheck", "--url", "http://127.0.0.1:8081/readyz"]
ENTRYPOINT ["/policy"]
