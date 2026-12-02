"""Unchanged accepted fixture builder, new infrastructure browser assertions."""
from pathlib import Path
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from validation import v313_browser as accepted


def main():
    original=accepted.subprocess.run
    def run(command,*args,**kwargs):
        command=[str(ROOT/'validation/v3131_browser.cjs') if str(part).endswith('v313_browser.cjs') else part for part in command]
        return original(command,*args,**kwargs)
    with patch.object(accepted.subprocess,'run',run):accepted.main()


if __name__=='__main__':main()
