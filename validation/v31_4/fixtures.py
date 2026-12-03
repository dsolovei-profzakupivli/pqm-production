"""Synthetic V31.4 fixture; explicit installation is test-only."""
import os
from pathlib import Path
os.environ.setdefault('PQM_V311_TEMP',str(Path(__file__).resolve().parents[3]/'.pqm-v314-e35-local-20261203'))
from validation.v31_1 import fixtures as f
import sys
sys.modules.setdefault('fixtures',f)
import edr_cache_contract as contract
import edr_registry_cache as registry
import edr_classification_cache as classification

def reset(installed=True):
    registry.CACHE.clear();classification.clear()
    c=f.reset()
    c.execute('DELETE FROM supplier_registry_summary')
    f.supplier(c,'11111111',active=True);f.supplier(c,'22222222',active=True)
    c.commit()
    if installed:contract.MIGRATION.install(c)
    return c
