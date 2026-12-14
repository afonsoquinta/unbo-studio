"""Update the public UNBØ portfolio only after validating the source and the order."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

ACCOUNT = "unbo.studio"
OWNER = "55315295722"
IG = "https://www.instagram.com/"
CODE = re.compile(r"[a-zA-Z0-9_-]{5,32}")
LIMIT = 1024 * 1024


def require(ok, why):
    if not ok:
        raise ValueError(why)


def fetch(url, limit=6 * LIMIT):
    u = urlsplit(url)
    require(u.scheme == "https" and not (u.username or u.password or u.port)
            and (u.hostname == "www.instagram.com" or (u.hostname or "").endswith(
                (".cdninstagram.com", ".fbcdn.net"))), "Invalid public URL")
    # Never follow redirects, use cookies or store a temporary signed URL.
    proc = subprocess.run(["curl", "-q", "-gfs", "--proto", "=https",
                           "--max-filesize", str(limit), "--connect-timeout", "8",
                           "--max-time", "25", "--", url], capture_output=True)
    require(proc.returncode == 0 and 0 < len(proc.stdout) <= limit, "Public download unavailable")
    return proc.stdout


def walk(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            yield obj
        else:
            for child in obj.values():
                yield from walk(child, key)
    elif isinstance(obj, list):
        for child in obj:
            yield from walk(child, key)
    elif isinstance(obj, str) and key in obj:
        try:
            yield from walk(json.loads(obj), key)
        except (ValueError, RecursionError):
            pass


def embedded(url, key):
    # Only decode JSON. Do not evaluate the source page's scripts.
    html = fetch(url).decode()
    for text in re.findall(r'<script[^>]*type="application/json"[^>]*>(.*?)</script>', html, re.S):
        if key in text:
            yield from walk(json.loads(text), key)
    for match in re.finditer(r's\.handle\(', html):
        try:
            data, _ = json.JSONDecoder().raw_decode(html, match.end())
        except ValueError:
            continue
        yield from walk(data, key)


def check_owner(post, public_profile=False):
    owner = post["owner"]
    require(owner["username"] == ACCOUNT and str(owner["id"]) == OWNER
            and owner.get("is_private", False if public_profile else None) is False and not owner.get("is_unpublished")
            and CODE.fullmatch(post["shortcode"]), "Wrong account or unavailable media")
    return post


def profile_data():
    for obj in embedded(IG + ACCOUNT + "/embed/", "graphql_media"):
        if obj.get("username") == ACCOUNT and str(obj.get("owner_id")) == OWNER:
            posts = [check_owner(node["shortcode_media"]) for node in obj["graphql_media"]]
            by_id = {p["shortcode"]:p for p in posts}
            require(by_id and len(by_id) == len(posts), "Missing or duplicated posts")
            return by_id, int(obj["posts_count"])
    raise ValueError("Public profile unavailable")


def post_data(code):
    require(CODE.fullmatch(code), "Invalid ID")
    for obj in embedded(IG + "p/" + code + "/embed/", "gql_data"):
        ctx = obj.get("context") or {}
        post = (obj.get("gql_data") or {}).get("shortcode_media") or {}
        if (ctx.get("copyright_blocked") is False and ctx.get("shortcode") == code
                and post.get("shortcode") == code):
            return check_owner(post, public_profile=True)
    raise ValueError("Public post unavailable")


def read_grid():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        options = {}
        if os.getenv("CHROME_PATH"):
            options["executable_path"] = os.environ["CHROME_PATH"]
        browser = p.chromium.launch(**options)
        page = browser.new_page(viewport={"width": 1400, "height": 1400})
        url = IG + ACCOUNT + "/"
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        def snapshot():
            require(page.url.split("?")[0].rstrip("/") == url.rstrip("/"), "Profile unavailable")
            return page.evaluate(r"""()=>[...new Set(Array.from(document.links,a=>{
              const r=a.getBoundingClientRect(), m=a.pathname.match(/^\/(?:unbo\.studio\/)?(?:p|reel)\/([\w-]+)\/?$/);
              return a.hostname==="www.instagram.com" && m && r.width>50 && r.height>50 && a.querySelector('img')
                ? {id:m[1],y:Math.round(r.top),x:r.left}:null
              }).filter(Boolean).sort((a,b)=>a.y-b.y||a.x-b.x).map(e=>e.id))]""")
        page.wait_for_timeout(6500)
        first = snapshot()
        page.wait_for_timeout(3500)
        second = snapshot()
        browser.close()
        require(first and first == second, "Public grid missing or still changing")
        return first


def select_order(posts, count, previous, visible):
    # The public counter can omit a pinned item. Never trim the visible list to the counter.
    if visible is None:
        require(set(previous) == set(posts) and len(previous) == len(posts),
                "Grid unavailable and membership changed")
        visible = previous
    require(visible and len(visible) == len(set(visible)) and len(visible) >= count
            and all(CODE.fullmatch(code) for code in visible) and set(posts) <= set(visible),
            "Incomplete public grid, preserving last version")
    # Profile embeds can be shorter than the visual grid. Verify extra posts individually.
    for code in visible:
        if code not in posts:
            posts[code] = post_data(code)
    return visible


def main():
    prev = json.loads(Path("order.json").read_text())
    require(prev["account"] == ACCOUNT, "Wrong previous account")
    posts, count = profile_data()
    try:
        visual = read_grid()
    except Exception:
        print("Visual grid unavailable. Only a refresh with identical membership is allowed.")
        visual = None
    ids = select_order(posts, count, prev["ids"], visual)
    target = Path("order.json")
    if ids != prev["ids"]:
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps({"account": ACCOUNT, "ids":ids}))
        tmp.replace(target)
    print("Verified order for", len(ids), "posts")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit("Incomplete Instagram read. Previous publication preserved. " + type(error).__name__)
