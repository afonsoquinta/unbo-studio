"""Update the public UNBØ portfolio only after validating the source and the order."""
import hashlib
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
ROOT = "https://raw.githubusercontent.com/afonsoquinta/unbo-studio/main/"
CODE = re.compile(r"[a-zA-Z0-9_-]{5,32}")
LIMIT = 1024 * 1024
TAG = re.compile(r"(?<![\w/])[#＃](\w+)", re.UNICODE)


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


def first_slide(p):
    if p.get("__typename") == "GraphSidecar":
        return p["edge_sidecar_to_children"]["edges"][0]["node"]
    return p


def film_bytes(post):
    parent = post_data(post["shortcode"])
    slide = first_slide(parent)
    require(slide["is_video"] and slide["id"] == first_slide(post)["id"]
            and slide.get("owner", parent["owner"])["username"] == ACCOUNT,
            "Mismatched film")
    buf = fetch(slide["video_url"], 25 * LIMIT)
    require(buf[4:8] == b"ftyp" and b"moov" in buf and b"mdat" in buf, "Invalid MP4")
    return buf


def image_bytes(slide):
    data = fetch(slide["display_url"], 10 * LIMIT)
    require(data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"), "Invalid JPEG")
    return data


def asset(files, path, data):
    files[path] = data
    return ROOT + path + "?v=" + hashlib.sha256(data).hexdigest()[:12]


def export(posts, ids):
    files, cards = {}, []
    for code in ids:
        post = check_owner(posts[code], public_profile=True)
        require(code == post["shortcode"], "Post ID mismatch")
        edges = post["edge_media_to_caption"]["edges"]
        caption = edges[0]["node"]["text"].strip() if edges else ""
        tags = {t.casefold() for t in TAG.findall(caption)}
        if not tags:
            continue
        slide = first_slide(post)
        img = image_bytes(slide)
        card = {"permalink": IG + "p/" + code + "/",
                "caption": "#featured" if "featured" in tags else caption,
                "mediaType": "IMAGE", "isFilm": slide["is_video"],
                "mediaUrl": asset(files, "covers/" + code + ".jpg", img)}
        dims = slide.get("dimensions", {})
        if all(type(dims.get(k)) == int and 0 < dims[k] < 20000 for k in ("width", "height")):
            card.update(width=dims["width"], height=dims["height"])
        if slide["is_video"]:
            try:
                movie = film_bytes(post)
            except (KeyError, ValueError, IndexError, TypeError):
                # Reuse only a previously verified film for this exact slide.
                path = Path("films", code + ".mp4")
                old = json.loads(Path("feed.json").read_text())["posts"] if Path("feed.json").exists() else []
                movie = None
                if path.is_file() and any(p["permalink"] == card["permalink"]
                        and p.get("filmSlide") == slide["shortcode"] for p in old):
                    movie = path.read_bytes()
                print("Film temporarily unavailable. Using prior matching film or cover.")
            if movie:
                card["videoUrl"] = asset(files, "films/" + code + ".mp4", movie)
                card["filmSlide"] = slide["shortcode"]
        cards.append(card)
    files["order.json"] = json.dumps({"account": ACCOUNT, "ids": ids}).encode()
    files["feed.json"] = (json.dumps({"username": ACCOUNT, "posts":cards},
                                     indent=2, ensure_ascii=False) + "\n").encode()
    return files


def save(files):
    for name, data in files.items():
        path = Path(name)
        path.parent.mkdir(exist_ok=True)
        if not path.exists() or path.read_bytes() != data:
            temp = path.with_suffix(".tmp")
            temp.write_bytes(data)
            temp.replace(path)
    for folder, ext in [("covers","jpg"), ("films","mp4")]:
        for path in Path(folder).glob("*." + ext):
            if CODE.fullmatch(path.stem) and str(path) not in files:
                path.unlink()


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
    if "--portfolio" not in sys.argv:
        target = Path("order.json")
        if ids != prev["ids"]:
            tmp = target.with_suffix(".tmp")
            tmp.write_text(json.dumps({"account": ACCOUNT, "ids":ids}))
            tmp.replace(target)
        print("Verified order for", len(ids), "posts")
        return
    files = export(posts, ids)
    save(files)
    print("Profile verified:", len(ids), "posts,", len(json.loads(files['feed.json'])['posts']), "eligible.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit("Incomplete Instagram read. Previous publication preserved. " + type(error).__name__)
