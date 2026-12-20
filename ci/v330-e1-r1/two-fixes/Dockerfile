# Consolidated Clarity/measurement validation-only delta; no dependencies rebuilt.
FROM ghcr.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:ba92e9309c480896add995d65a8fb1ab471b4b958ad6785a27be8dccce005274
COPY --chown=0:0 --chmod=0444 v330_private_staging_v4.py /app/validation/v330_private_staging_v4.py
COPY --chown=0:0 --chmod=0444 docker_release_gate_v330_v4.py /app/validation/docker_release_gate_v330_v4.py
COPY --chown=0:0 --chmod=0444 v330_gate_resources_v4.py /app/validation/v330_gate_resources_v4.py
COPY --chown=0:0 --chmod=0444 VALIDATION-MANIFEST.json /gate-provenance/VALIDATION-MANIFEST.json
ENV PQM_V330_VALIDATION_MANIFEST_SHA256=d59f6aa434ff24c216216afa70961a720e42611cc9c377d6f6a66d3e5709c5ac
LABEL org.opencontainers.image.revision="validation-v4:d59f6aa434ff24c216216afa70961a720e42611cc9c377d6f6a66d3e5709c5ac" pqm.source.tree="e9396b50f7d38d26bee469b4c181538f214a6780" pqm.validation.tree="5d810771649bb484f1e3e118d58896e7e303d42c" pqm.validation.manifest.sha256="d59f6aa434ff24c216216afa70961a720e42611cc9c377d6f6a66d3e5709c5ac"
