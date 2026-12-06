from pathlib import Path

from validation import production_documents_history
from validation.production_warning_contract_v2 import baseline_root, warning_release_root

source = Path.cwd()
warnings_parent = baseline_root(source)
warning_release_root(source)
production_documents_history.baseline_root(warnings_parent)
print("PINNED_HISTORICAL_RESOLVER=PASS")
