# Resource50000 requirement; source-only delta over exact accepted b111.
FROM ghcr.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:b1111838b04da7c3c09172575492c99b2b75f3b19f516d59e2e4b6bb8f0b6a9b
COPY --chown=0:0 --chmod=0444 docker_release_gate_v330_v4.py /app/validation/docker_release_gate_v330_v4.py
COPY --chown=0:0 --chmod=0444 VALIDATION-MANIFEST.json /gate-provenance/VALIDATION-MANIFEST.json
ENV PQM_V330_VALIDATION_MANIFEST_SHA256=d040a17024c804d0b6ec3d5e2e2ab6b8b31ded947fa053133b0f33af44ce355c
LABEL org.opencontainers.image.revision="validation-v4:d040a17024c804d0b6ec3d5e2e2ab6b8b31ded947fa053133b0f33af44ce355c" pqm.source.tree="f52cedc4a33688643c38c32ce2c4ecb0f10978ce" pqm.validation.tree="6b9f88be012650c259bf81e7a3475868b923e283" pqm.validation.manifest.sha256="d040a17024c804d0b6ec3d5e2e2ab6b8b31ded947fa053133b0f33af44ce355c"
