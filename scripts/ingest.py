from pathlib import Path
import runpy, sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
runpy.run_module('cli.ingest', run_name='__main__')
