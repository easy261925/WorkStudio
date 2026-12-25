from pathlib import Path
import subprocess, sys
ROOT = Path(__file__).resolve().parents[1]
def run_backend():
    subprocess.run([sys.executable, '-m', 'uvicorn', 'app.main:app', '--reload', '--port', '8000'], cwd=ROOT / 'backend', check=True)
def run_frontend():
    subprocess.run(['npm', 'run', 'dev'], cwd=ROOT / 'frontend', check=True)
if __name__ == '__main__':
    target = sys.argv[1].lower() if len(sys.argv) > 1 else 'backend'
    if target == 'backend': run_backend()
    elif target == 'frontend': run_frontend()
    elif target == 'all':
        import threading
        threading.Thread(target=run_backend, daemon=True).start(); run_frontend()
    else: raise SystemExit('用法: python scripts/dev.py [backend|frontend|all]')
