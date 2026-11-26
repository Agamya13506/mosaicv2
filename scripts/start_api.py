"""Bootstrap the local API environment, then run Uvicorn."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / '.venv'
PYTHON = ENV / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def main():
    if not PYTHON.exists():
        subprocess.run([sys.executable, '-m', 'venv', str(ENV)], check=True)
    check = subprocess.run([
        str(PYTHON), '-c',
        'import fastapi, uvicorn, httpx, dotenv, pandas, pyarrow, sklearn, xgboost; from google.transit import gtfs_realtime_pb2',
    ], capture_output=True)
    if check.returncode:
        print('Installing missing API dependencies…', flush=True)
        result = subprocess.run([
            str(PYTHON), '-m', 'pip', 'install', '-r',
            str(ROOT / 'apps/api/requirements.txt'),
        ])
        if result.returncode:
            print('\nDependency installation failed. Run this command in a terminal with package-registry access:\n'
                  '  .venv/bin/python -m pip install -r apps/api/requirements.txt', file=sys.stderr)
            return result.returncode
    if not (ROOT / '.env').exists():
        (ROOT / '.env').write_text((ROOT / '.env.example').read_text())
        (ROOT / '.env').chmod(0o600)
    command = [str(PYTHON), '-m', 'uvicorn', 'app.main:app',
               '--host', '127.0.0.1', '--port', '8000',
               '--reload', '--env-file', str(ROOT / '.env')]
    print('Starting MOSAIC API: http://127.0.0.1:8000/docs', flush=True)
    os.chdir(ROOT / 'apps/api')
    os.execv(str(PYTHON), command)


if __name__ == '__main__':
    raise SystemExit(main())
