"""Refresh the Threads long-lived token and save the new one back into the repo secret (weekly, GitHub Actions).

Env: THREADS_ACCESS_TOKEN (secret), GH_SECRETS_TOKEN (fine-grained token with Secrets: read and write on this repo),
     REPO ("owner/name"). Needs: pip install pynacl
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

from nacl import encoding, public

token = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
gh = os.environ.get("GH_SECRETS_TOKEN", "").strip()
repo = os.environ["REPO"]
if not token or not gh:
    sys.exit("THREADS_ACCESS_TOKEN or GH_SECRETS_TOKEN secret is missing")


def http(req):
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace").replace(token, "***").replace(gh, "***")
        sys.exit(f"HTTP {e.code} {req.full_url.split('?')[0]}: {body}")


q = urllib.parse.urlencode({"grant_type": "th_refresh_token", "access_token": token})
new = http(urllib.request.Request(f"https://graph.threads.net/refresh_access_token?{q}"))
new_token = new.get("access_token")
if not new_token:
    sys.exit("refresh response had no access_token")
print(f"refreshed: valid for {int(new.get('expires_in', 0)) // 86400} days")

hdr = {"Authorization": f"Bearer {gh}", "Accept": "application/vnd.github+json", "User-Agent": "gasungbi-auto"}
key = http(urllib.request.Request(f"https://api.github.com/repos/{repo}/actions/secrets/public-key", headers=hdr))
box = public.SealedBox(public.PublicKey(key["key"].encode(), encoding.Base64Encoder()))
encrypted = base64.b64encode(box.encrypt(new_token.encode())).decode()
body = json.dumps({"encrypted_value": encrypted, "key_id": key["key_id"]}).encode()
http(urllib.request.Request(f"https://api.github.com/repos/{repo}/actions/secrets/THREADS_ACCESS_TOKEN",
                            data=body, method="PUT", headers={**hdr, "Content-Type": "application/json"}))
print("secret THREADS_ACCESS_TOKEN updated")
