"""Explicit sandbox-only DOCX generation route policy."""
import os
import re



def enabled():
    return os.environ.get('PQM_SANDBOX') == '1'


def route_allowed(method, path):
    # Existing auth/RBAC/readiness/final and historical checks remain mandatory.
    # No cancellation, reviews, task completion, refresh or template replacement.
    return enabled() and method == 'POST' and (path in {
        '/api/protocol/readiness', '/api/protocol/generate'} or bool(re.fullmatch(
        r'/api/operational-tasks/[a-f0-9]{32}/documents/(?:amcu-exclusion-protocol|termination-exclusion-protocol)', path)))
