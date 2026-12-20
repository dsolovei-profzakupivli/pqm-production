# Validation-only three-fix delta; future build requires separate approval.
FROM ghcr.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:d87d916c5c4db21cf61177505601bb3692e0e7d9c8cd2d25bb82da6c6d13abe6
COPY --chown=0:0 --chmod=0444 v330_private_staging_v4.py /app/validation/v330_private_staging_v4.py
COPY --chown=0:0 --chmod=0444 run_local_release_v330_v4.py /app/validation/run_local_release_v330_v4.py
COPY --chown=0:0 --chmod=0444 v330_gate_suite_v4.py /app/validation/v330_gate_suite_v4.py
COPY --chown=0:0 --chmod=0444 v330_browser_evidence_v4.py /app/validation/v330_browser_evidence_v4.py
COPY --chown=0:0 --chmod=0444 VALIDATION-MANIFEST.json /gate-provenance/VALIDATION-MANIFEST.json
ENV PQM_V330_VALIDATION_MANIFEST_SHA256=b7f3d238c9219dcb5e77a0024a2130619dc9f43498d98891adc8e3c0899d4010
LABEL org.opencontainers.image.revision="validation-v4:b7f3d238c9219dcb5e77a0024a2130619dc9f43498d98891adc8e3c0899d4010" pqm.source.tree="741de95c6bec0675fec1a2060437eefe98047b85" pqm.validation.tree="0039d5fd1986520bdfd8f04cb39bce9a155fb87a" pqm.validation.manifest.sha256="b7f3d238c9219dcb5e77a0024a2130619dc9f43498d98891adc8e3c0899d4010"
