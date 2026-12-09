"""One-time: let Gridiron upload SimCast videos to your YouTube channel.

Run on your Mac (not in a chat), in the gridiron folder with the venv on:
    pip install google-auth-oauthlib
    python scripts/youtube_auth.py ~/Downloads/client_secret_XXXX.json

A browser opens: sign in, pick the Gridiron SimCast channel (not your personal one), allow access.
It then prints three values. Put each one into GitHub (repo Settings -> Secrets and variables -> Actions ->
New repository secret) with the names shown. Never paste them into a chat or commit them.
"""
import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"]

if len(sys.argv) != 2:
    raise SystemExit(__doc__)
info = json.load(open(sys.argv[1]))
c = info.get("installed") or info.get("web")
flow = InstalledAppFlow.from_client_secrets_file(sys.argv[1], SCOPES)
creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
print("\nAdd these three as GitHub repository secrets (exact names on the left):\n")
print("YT_CLIENT_ID     =", c["client_id"])
print("YT_CLIENT_SECRET =", c["client_secret"])
print("YT_REFRESH_TOKEN =", creds.refresh_token)
print("\nDone. You can delete the downloaded client_secret file afterwards (GitHub keeps the copy it needs).")
