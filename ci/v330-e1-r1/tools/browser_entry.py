"""One unchanged Browser Successor command, a child of the accepted HOME wrapper."""
import subprocess,sys
if __name__=='__main__':
    raise SystemExit(subprocess.run([sys.executable,'-B','validation/v330_gate_child_v4.py','validation/v330_gate_browser_v4.py','successor','/evidence/browser']).returncode)
