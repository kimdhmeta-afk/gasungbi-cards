"""Post the queued Threads tip for the current slot (runs on GitHub Actions).

queue/YYYY-MM-DD-1230-*.txt -> posted at the 12:30 KST run
queue/YYYY-MM-DD-2030-*.txt -> posted at the 20:30 KST run
After posting, the file is moved to posted/ so it can never be posted twice.
Env: THREADS_ACCESS_TOKEN (secret), SLOT (optional "1230"/"2030" for a manual run).
"""
import datetime
import glob
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://graph.threads.net/v1.0"
TOKEN = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
if not TOKEN:
    sys.exit("THREADS_ACCESS_TOKEN secret is missing")

kst = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=9)
slot = (os.environ.get("SLOT") or "").strip() or ("1230" if kst.hour < 16 else "2030")
if slot not in ("1230", "2030"):
    sys.exit(f"bad SLOT: {slot}")
prefix = f"{kst:%Y-%m-%d}-{slot}"
files = sorted(glob.glob(f"queue/{prefix}-*.txt"))
if not files:
    print(f"no queued post for {prefix} - nothing to do")
    sys.exit(0)

path = files[0]
with open(path, encoding="utf-8-sig") as f:
    text = f.read().strip()
if "http://" in text or "https://" in text:
    sys.exit(f"{path} contains a URL - not posting (tip posts must be link-free)")
if not text or len(text) > 500:
    sys.exit(f"{path} is empty or longer than 500 characters ({len(text)})")


def call(method, endpoint, params):
    data = urllib.parse.urlencode(params).encode()
    if method == "GET":
        req = urllib.request.Request(f"{API}/{endpoint}?{data.decode()}")
    else:
        req = urllib.request.Request(f"{API}/{endpoint}", data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace").replace(TOKEN, "***")
        sys.exit(f"Threads API error {e.code}: {body}")


container = call("POST", "me/threads", {"media_type": "TEXT", "text": text, "access_token": TOKEN})
time.sleep(5)
published = call("POST", "me/threads_publish", {"creation_id": container["id"], "access_token": TOKEN})
print(f"published {published['id']} from {path}")

os.makedirs("posted", exist_ok=True)
os.replace(path, os.path.join("posted", os.path.basename(path)))
first_line = text.splitlines()[0].replace(",", " ")
with open("posted/log.csv", "a", encoding="utf-8") as f:
    f.write(f"{kst:%Y-%m-%d %H:%M},{os.path.basename(path)},{first_line},{published['id']}\n")

remaining = len(glob.glob("queue/*.txt"))
print(f"queued posts remaining: {remaining}")
