"""Open the board in the browser, signed in with the local token from .env."""

import sys
import webbrowser

from app.config import get_settings

token = get_settings().local_api_token
if len(token) < 32:
    sys.exit("No local token yet. Run: python scripts/setup_local.py")
# The part after # stays in the browser: it is never sent to a server or written to its log.
webbrowser.open(f"http://127.0.0.1:8000/#{token}")
print("Opened http://127.0.0.1:8000")
