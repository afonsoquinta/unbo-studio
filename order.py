import json
import os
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


def profile():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=os.getenv("GRID_BROWSER"))
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        url = "https://www.instagram.com/unbo.studio/"
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(7500)
        if page.url.split("?")[0].rstrip("/") != url.rstrip("/"):
            raise RuntimeError("Profile unavailable")
        return page.evaluate(r"""()=>Array.from(document.links,a=>{
            const m=a.pathname.match(/^\/(?:unbo\.studio\/)?(?:p|reel)\/([\w-]+)\/?$/);
            const r=a.getBoundingClientRect();
            return m && a.hostname==='www.instagram.com' && r.width>50 && r.height>50 && a.querySelector('img')
                ? {id:m[1],y:Math.round(r.top),x:r.left} : null
        }).filter(Boolean).sort((a,b)=>a.y-b.y||a.x-b.x).map(a=>a.id)""")


def arrange(feed, previous, visible):
    ranked = list(dict.fromkeys(i for i in visible if i in feed))
    if len(ranked) == len(feed):
        print("Verified profile order:", ranked)
        return ranked
    print("Incomplete profile. Preserving existing order and adding new posts.")
    return [i for i in feed if i not in previous] + [i for i in previous if i in feed]


if __name__ == "__main__":
    raw = check_output(["curl", "-fsS", "--max-time", "30", "--retry", "2", FEED])
    result = grid(json.loads(raw))
    previous = json.loads(Path("order.json").read_text())["ids"]
    try:
        visible = profile()
    except Exception as exc:
        print("Instagram unavailable:", str(exc)[:300])
        visible = []
    result["ids"] = arrange(result["ids"], previous, visible)
    tmp = Path("order.tmp")
    tmp.write_text(json.dumps(result), encoding="utf-8")
    tmp.replace("order.json")
