"""Post the next due Threads tip from queue/ (runs on GitHub Actions, several times a day).

queue/YYYY-MM-DD-HHMM-*.txt  -> may be posted from YYYY-MM-DD HH:MM KST on.
GitHub's scheduled runs are often hours late, so instead of "post the file for this exact slot"
each run posts the EARLIEST file that is already due, with these guards:
  - never between 00:00 and 08:59 KST (no posts in the middle of the night)
  - at most one post per run, and at least MIN_GAP_HOURS after the previous queued post
After posting, the file is moved to posted/ so it can never be posted twice.
Env: THREADS_ACCESS_TOKEN (secret), FORCE=1 (manual run: ignore the gap and quiet hours).
"""
import datetime
import glob
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://graph.threads.net/v1.0"
MIN_GAP_HOURS = 3
QUIET_UNTIL = 9  # no posts from 00:00 to 08:59 KST
TOKEN = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
if not TOKEN:
    sys.exit("THREADS_ACCESS_TOKEN secret is missing")
FORCE = os.environ.get("FORCE", "").strip() == "1"

KST = datetime.timezone(datetime.timedelta(hours=9))
now = datetime.datetime.now(KST)
if now.hour < QUIET_UNTIL and not FORCE:
    print(f"{now:%H:%M} KST is quiet hours - nothing to do")
    sys.exit(0)

# previous queued post time (last line of posted/log.csv, KST)
if os.path.exists("posted/log.csv") and not FORCE:
    with open("posted/log.csv", encoding="utf-8") as f:
        rows = [r for r in f.read().splitlines() if r.strip()]
    if rows:
        last = datetime.datetime.strptime(rows[-1].split(",")[0], "%Y-%m-%d %H:%M").replace(tzinfo=KST)
        if now - last < datetime.timedelta(hours=MIN_GAP_HOURS):
            print(f"last post at {last:%m-%d %H:%M} - waiting until {MIN_GAP_HOURS}h have passed")
            sys.exit(0)

due = []
for path in sorted(glob.glob("queue/*.txt")):
    m = re.match(r"(\d{4}-\d{2}-\d{2})-(\d{4})-", os.path.basename(path))
    if not m:
        continue
    at = datetime.datetime.strptime(m.group(1) + m.group(2), "%Y-%m-%d%H%M").replace(tzinfo=KST)
    if at <= now:
        due.append((at, path))
if not due:
    print("no queued post is due yet - nothing to do")
    sys.exit(0)

path = min(due)[1]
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
print(f"published {published['id']} from {path} ({len(due)} were due)")

os.makedirs("posted", exist_ok=True)
os.replace(path, os.path.join("posted", os.path.basename(path)))
first_line = text.splitlines()[0].replace(",", " ")
with open("posted/log.csv", "a", encoding="utf-8") as f:
    f.write(f"{now:%Y-%m-%d %H:%M},{os.path.basename(path)},{first_line},{published['id']}\n")

print(f"queued posts remaining: {len(glob.glob('queue/*.txt'))}")
