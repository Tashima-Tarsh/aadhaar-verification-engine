FROM golang:1.24-alpine AS builder
RUN apk add --no-cache git
ARG MC_VERSION=RELEASE.2025-08-13T08-35-41Z
RUN git clone --depth 1 --branch "$MC_VERSION" https://github.com/minio/mc.git /src
WORKDIR /src
RUN LDFLAGS="$(go run buildscripts/gen-ldflags.go)" && \
    CGO_ENABLED=0 GOOS=linux go build -trimpath -tags kqueue \
    -ldflags "$LDFLAGS" -o /out/mc .

FROM alpine:3.22
RUN apk add --no-cache ca-certificates
COPY --from=builder /out/mc /usr/local/bin/mc
ENTRYPOINT ["/usr/local/bin/mc"]
