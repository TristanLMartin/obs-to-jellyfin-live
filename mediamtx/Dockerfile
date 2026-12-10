# The upstream MediaMTX binary on a minimal base with a shell, so the entrypoint can
# refuse to start without a publish password (the upstream image is FROM scratch).
FROM bluenviron/mediamtx:1.21.2 AS upstream

FROM alpine:3.22
COPY --from=upstream /mediamtx /mediamtx
COPY --chmod=755 entrypoint.sh /entrypoint.sh
USER 1000:1000
ENTRYPOINT ["/entrypoint.sh"]
