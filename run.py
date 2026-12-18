"""Start the local Ripple demo on a trusted computer. Python 3.12 is recommended."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
VENV = ROOT / ".venv"
REQUIREMENTS = ROOT / "backend" / "requirements.txt"


def prepare_python():
    exe = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    marker = VENV / "ripple-dependencies.txt"
    checksum = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    created = not exe.is_file()
    if created:
        print("Creating a project-local Python environment…", flush=True)
        venv.EnvBuilder(with_pip=True).create(VENV)
    if created or not marker.exists() or marker.read_text().strip() != checksum:
        print("Installing Ripple's Python packages…", flush=True)
        subprocess.run([str(exe), "-m", "pip", "install", "-r", str(REQUIREMENTS)], check=True)
        marker.write_text(checksum)
    return str(exe)


def build_web():
    npm = shutil.which("npm")
    if not npm:
        sys.exit("Install Node.js 22 or 24 with npm to build the web app.")
    env = {k: v for k, v in os.environ.items() if not k.startswith("NEXT_PUBLIC_")}
    env["NEXT_TELEMETRY_DISABLED"] = "1"
    for command in ([npm, "ci"], [npm, "run", "build"]):
        subprocess.run(command, cwd=FRONTEND, env=env, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true", help="Rebuild the web interface with npm")
    parser.add_argument("--port", type=int, default=3000)
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        sys.exit("Please use Python 3.11 or later. Python 3.12 is recommended.")
    if not 1 <= args.port <= 65535:
        parser.error("Use a port between 1 and 65535.")
    if args.rebuild or not (FRONTEND / "out" / "index.html").is_file():
        build_web()
    python = prepare_python()
    env = {**os.environ, "APP_MODE": "local", "RIPPLE_MODE": "local"}
    env.pop("AWS_LAMBDA_FUNCTION_NAME", None)
    print(f"Open http://127.0.0.1:{args.port} once the server is ready. Press Ctrl+C to stop.", flush=True)
    subprocess.run(
        [python, "-m", "uvicorn", "main:app", "--app-dir", "backend",
         "--host", "127.0.0.1", "--port", str(args.port), "--no-access-log"],
        cwd=ROOT, env=env, check=True,
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as error:
        sys.exit(f"Setup or startup failed (exit {error.returncode}). Check the message above.")
