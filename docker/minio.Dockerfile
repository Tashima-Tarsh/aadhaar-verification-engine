FROM golang:1.24-alpine AS builder
RUN apk add --no-cache git
ARG MINIO_VERSION=RELEASE.2025-10-15T17-29-55Z
RUN git clone --depth 1 --branch "$MINIO_VERSION" https://github.com/minio/minio.git /src
WORKDIR /src
RUN LDFLAGS="$(go run buildscripts/gen-ldflags.go)" && \
    CGO_ENABLED=0 GOOS=linux go build -tags kqueue -trimpath \
    -ldflags "$LDFLAGS" -o /out/minio .

FROM alpine:3.22
RUN apk add --no-cache ca-certificates curl && \
    addgroup -S minio && adduser -S -G minio -u 1000 minio
COPY --from=builder /out/minio /usr/local/bin/minio
RUN mkdir -p /data && chown -R minio:minio /data
USER minio
VOLUME ["/data"]
EXPOSE 9000
ENTRYPOINT ["/usr/local/bin/minio"]
CMD ["server", "/data"]
