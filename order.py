import json
import re
from datetime import datetime, timezone
from pathlib import Path
from subprocess import check_output

FEED = "https://feeds.behold.so/c1sndRrFImwRMCt7kBSY"
# Earlier test posts were deliberately absent from the site's published list.
START = datetime(2026, 12, 13, 22, 37, 53, tzinfo=timezone.utc)


def grid(data):
    if data["username"].lower() != "unbo.studio":
        raise ValueError("Unexpected feed account")
    ids = {}
    for post in data["posts"]:
        if datetime.fromisoformat(post["timestamp"]) < START:
            continue
        if not re.search(r"[#＃]\w+", post.get("caption") or ""):
            continue
        match = re.fullmatch(r"https://www\.instagram\.com/(?:p|reel)/([a-zA-Z0-9_-]+)/?", post["permalink"])
        if not match:
            raise ValueError("Unexpected Instagram URL")
        ids[match[1]] = None
    if not ids:
        raise ValueError("No eligible posts, keeping the previous grid")
    return {"account": "unbo.studio", "ids": list(ids)}


if __name__ == "__main__":
    raw = check_output(["curl", "-fsS", "--max-time", "30", "--retry", "2", FEED])
    result = grid(json.loads(raw))
    tmp = Path("order.tmp")
    tmp.write_text(json.dumps(result), encoding="utf-8")
    tmp.replace("order.json")
