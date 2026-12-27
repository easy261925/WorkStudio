from pathlib import Path
import subprocess, sys
import os
ROOT = Path(__file__).resolve().parents[1]
def run_backend():
    subprocess.run([sys.executable, '-m', 'uvicorn', 'app.main:app', '--reload', '--port', '8000'], cwd=ROOT / 'backend', check=True)
def run_frontend():
    # Use the repository-pinned Node.js toolchain when it is present. This
    # keeps the launcher independent from the user's global PATH on Windows.
    if sys.platform == 'win32':
        node_dir = ROOT / '.tools' / 'node-v22.21.1-win-x64'
        local_npm = node_dir / 'npm.cmd'
        npm = str(local_npm) if local_npm.exists() else 'npm.cmd'
    else:
        node_dir = None
        npm = 'npm'
    env = None
    if node_dir is not None and node_dir.exists():
        env = dict(os.environ)
        env['PATH'] = str(node_dir) + os.pathsep + env.get('PATH', '')
    subprocess.run([npm, 'run', 'dev'], cwd=ROOT / 'frontend', check=True, env=env)
if __name__ == '__main__':
    target = sys.argv[1].lower() if len(sys.argv) > 1 else 'backend'
    if target == 'backend': run_backend()
    elif target == 'frontend': run_frontend()
    elif target == 'all':
        import threading
        threading.Thread(target=run_backend, daemon=True).start(); run_frontend()
    else: raise SystemExit('用法: python scripts/dev.py [backend|frontend|all]')
