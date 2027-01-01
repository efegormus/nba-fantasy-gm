"""Start Fantasy Board: set it up if needed, get the latest games, and open the browser.

Run it with any Python 3.12 or newer. It needs nothing else: the first run creates .venv
and installs the app there, later runs start in seconds.
"""

import subprocess
import sys
import time
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
DONE = VENV / "installed"
PORT = 8000
REFRESH_AFTER = 6 * 3600  # seconds


def install():
    """Create the environment, or update it when the list of packages has changed."""
    wanted = (ROOT / "pyproject.toml").read_text()
    if DONE.exists() and DONE.read_text() == wanted:
        return
    print("Installing Fantasy Board. This takes a minute or two and happens once.")
    if not PYTHON.exists():
        venv.create(VENV, with_pip=True)
    subprocess.run([PYTHON, "-m", "pip", "install", "--quiet", "-e", str(ROOT)], check=True)
    DONE.write_text(wanted)


def answers():
    """What runs on our port: this app, something else, or nothing."""
    import httpx

    try:
        reply = httpx.get(f"http://127.0.0.1:{PORT}/health", timeout=2)
        return "app" if "yahoo_api" in reply.text else "other"
    except httpx.ConnectError:
        return None
    except httpx.HTTPError:
        return "other"


def latest_games():
    from fantasy_gm import data

    files = [path for season in (data.SEASON - 1, data.SEASON) for path in data.files(season)]
    current = data.files(data.SEASON)
    fresh = all(f.exists() for f in files) and all(
        time.time() - f.stat().st_mtime < REFRESH_AFTER for f in current
    )
    if fresh:
        return
    print("Getting the latest NBA games.")
    try:
        data.load(refresh=True)
    except OSError as error:
        print(f"That did not work ({error}). Starting with the games already here.")


def main():
    if sys.version_info < (3, 12):
        sys.exit("Fantasy Board needs Python 3.12 or newer: https://www.python.org/downloads/")
    if Path(sys.prefix).resolve() != VENV.resolve():
        install()
        try:
            sys.exit(subprocess.run([PYTHON, __file__], cwd=ROOT).returncode)
        except KeyboardInterrupt:
            sys.exit(0)

    subprocess.run([sys.executable, ROOT / "scripts/setup_local.py"], cwd=ROOT, check=True)
    open_site = [sys.executable, ROOT / "scripts/open_site.py"]
    running = answers()
    if running == "app":
        print("Fantasy Board is already running.")
        subprocess.run(open_site, cwd=ROOT)
        return
    if running == "other":
        sys.exit(f"Another program uses port {PORT}. Close it and start again.")
    latest_games()
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.api:app", "--port", str(PORT)]
        + ["--host", "127.0.0.1", "--log-level", "warning"],
        cwd=ROOT,
    )
    try:
        for _ in range(100):
            if answers() == "app":
                subprocess.run(open_site, cwd=ROOT)
                print("Keep this window open while you use the board. Press Ctrl+C to stop.")
                break
            if server.poll() is not None:
                sys.exit("The app could not start. The message above says why.")
            time.sleep(0.2)
        server.wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
