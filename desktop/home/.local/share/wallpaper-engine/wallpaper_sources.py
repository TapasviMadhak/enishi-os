#!/usr/bin/env python3
"""Online wallpaper fetcher for Enishi Wallpaper Engine.

Supports 5 free sources (zero API key required by default):
- Wallhaven (static HD/4K: General, Anime, People; optional API key for Wallhaven NSFW)
- Yande.re (high-res Anime & Art: native SFW / Sketchy / NSFW, zero API key)
- DesktopHut (4K live/video MP4 wallpapers with categories & search)
- MotionBGs (live/video MP4 wallpapers with categories & search)
- Wikimedia Commons (featured public-domain/CC photography & fine art)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
WIKI_UA = "EnishiWallpaperEngine/1.0 (https://github.com/TapasviMadhak/enishi-os)"

SOURCES: List[Tuple[str, str]] = [
    ("wallhaven", "Wallhaven (HD/4K Images)"),
    ("desktophut", "DesktopHut (Live / Video)"),
    ("motionbgs", "MotionBGs (Live / Video)"),
    ("yandere", "Yande.re (Anime / Art · NSFW)"),
    ("wikimedia", "Wikimedia (Photography / Art)"),
]

SOURCE_CATEGORIES: Dict[str, List[Tuple[str, str]]] = {
    "wallhaven": [
        ("111", "All Categories"),
        ("100", "General"),
        ("010", "Anime"),
        ("001", "People"),
    ],
    "desktophut": [
        ("", "All Live Wallpapers"),
        ("anime-live-wallpapers", "Anime"),
        ("gaming-live-wallpapers", "Gaming"),
        ("sci-fi-fantasy-live-wallpapers", "Sci-Fi & Fantasy"),
        ("nature-live-wallpapers", "Nature"),
        ("abstract-live-wallpapers", "Abstract"),
        ("cars-live-wallpapers", "Cars"),
        ("pixel-art-live-wallpapers", "Pixel Art"),
    ],
    "motionbgs": [
        ("", "All Live Wallpapers"),
        ("anime", "Anime"),
        ("gaming", "Gaming"),
        ("cyberpunk", "Cyberpunk"),
        ("nature", "Nature"),
        ("sci-fi", "Sci-Fi"),
        ("fantasy", "Fantasy"),
        ("abstract", "Abstract"),
        ("cars", "Cars"),
        ("pixel-art", "Pixel Art"),
    ],
    "yandere": [
        ("all", "All Art & Anime"),
        ("landscape", "Landscape / Scenery"),
        ("original", "Original Art"),
        ("cyberpunk", "Cyberpunk / Sci-Fi"),
        ("night", "Night / City"),
        ("fantasy", "Fantasy"),
    ],
    "wikimedia": [
        ("Category:Featured_pictures_on_Wikimedia_Commons", "Featured Pictures"),
        ("Category:Featured_pictures_of_landscapes", "Landscapes"),
        ("Category:Featured_pictures_of_astronomy", "Space & Astronomy"),
        ("Category:Featured_pictures_of_architecture", "Architecture"),
        ("Category:Featured_pictures_of_animals", "Wildlife"),
    ],
}


@dataclass
class RemoteWallpaper:
    id: str
    source: str
    title: str
    thumb_url: str
    download_url: str
    is_live: bool = False
    is_nsfw: bool = False
    resolution: str = ""
    ext: str = ".jpg"
    slug: str = ""  # Used by DesktopHut to resolve full download_url lazily


def _http_get(url: str, ua: str = BROWSER_UA, timeout: int = 15) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _safe_slug(text: str, max_len: int = 48) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return (s[:max_len].strip("-")) or "wallpaper"


def cache_thumb(thumb_url: str, cache_dir: str, ua: str = BROWSER_UA) -> Optional[str]:
    """Download and cache a remote thumbnail image (or extract a video frame for MP4 previews)."""
    if not thumb_url:
        return None
    os.makedirs(cache_dir, exist_ok=True)
    h = hashlib.sha1(thumb_url.encode("utf-8")).hexdigest()
    path_ext = os.path.splitext(urllib.parse.urlparse(thumb_url).path)[1].lower()

    # Extract a real frame from preview video clips (used when DesktopHut hides NSFW behind nsfw_min.png)
    if path_ext in (".mp4", ".webm", ".m4v"):
        out = os.path.join(cache_dir, f"remote-{h}.jpg")
        if os.path.isfile(out) and os.path.getsize(out) > 0:
            return out
        tmp = out + ".tmp.jpg"
        try:
            subprocess.run(
                [
                    "ffmpeg",
                    "-loglevel", "error",
                    "-y",
                    "-user_agent", ua,
                    "-ss", "0.5",
                    "-i", thumb_url,
                    "-frames:v", "1",
                    "-vf", "scale=480:270:force_original_aspect_ratio=increase,crop=480:270",
                    tmp,
                ],
                capture_output=True,
                timeout=20,
            )
            if os.path.isfile(tmp) and os.path.getsize(tmp) > 0:
                os.replace(tmp, out)
                return out
        except Exception:
            pass
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        return None

    ext = path_ext if path_ext in (".jpg", ".jpeg", ".png", ".webp") else ".jpg"
    out = os.path.join(cache_dir, f"remote-{h}{ext}")
    if os.path.isfile(out) and os.path.getsize(out) > 0:
        return out
    try:
        data = _http_get(thumb_url, ua=ua, timeout=12)
        tmp = out + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, out)
        return out
    except Exception:
        return None


# ---------------------------------------------------------------------- Fetchers
def fetch_wallhaven(
    query: str,
    category: str,
    purity: str,
    allow_nsfw: bool,
    page: int,
    api_key: str = "",
) -> List[RemoteWallpaper]:
    cats = category if category in {"111", "100", "010", "001"} else "111"
    if not allow_nsfw:
        pur_bits = "100"
    else:
        if purity == "sfw":
            pur_bits = "100"
        elif purity == "sketchy":
            pur_bits = "010"
        elif purity == "nsfw":
            pur_bits = "001" if api_key else "010"
        else:
            pur_bits = "111" if api_key else "110"

    params = {
        "categories": cats,
        "purity": pur_bits,
        "sorting": "relevance" if query.strip() else "toplist",
        "page": str(page),
        "atleast": "1920x1080",
    }
    if query.strip():
        params["q"] = query.strip()
    if api_key.strip():
        params["apikey"] = api_key.strip()

    url = "https://wallhaven.cc/api/v1/search?" + urllib.parse.urlencode(params)
    raw = json.loads(_http_get(url))
    items: List[RemoteWallpaper] = []
    for row in raw.get("data", []):
        path = row.get("path", "")
        thumbs = row.get("thumbs") or {}
        thumb = thumbs.get("large") or thumbs.get("original") or thumbs.get("small") or ""
        if not path or not thumb:
            continue
        ext = os.path.splitext(urllib.parse.urlparse(path).path)[1].lower() or ".jpg"
        pur = row.get("purity", "sfw")
        items.append(
            RemoteWallpaper(
                id=str(row.get("id", "")),
                source="wallhaven",
                title=f"Wallhaven {row.get('id', '')}",
                thumb_url=thumb,
                download_url=path,
                is_live=False,
                is_nsfw=(pur != "sfw"),
                resolution=str(row.get("resolution", "")),
                ext=ext,
            )
        )
    return items


def fetch_yandere(
    query: str,
    category: str,
    purity: str,
    allow_nsfw: bool,
    page: int,
) -> List[RemoteWallpaper]:
    tags: List[str] = []
    if not allow_nsfw or purity == "sfw":
        tags.append("rating:s")
    elif purity == "sketchy":
        tags.append("rating:q")
    elif purity == "nsfw":
        tags.append("rating:e")
    # else "all" with allow_nsfw=True -> no rating filter

    if category and category != "all":
        tags.append(category)
    if query.strip():
        # Yande.re expects underscore-separated tags
        for tok in query.strip().split():
            tags.append(tok.lower())

    params = {
        "limit": "30",
        "page": str(page),
        "tags": " ".join(tags),
    }
    url = "https://yande.re/post.json?" + urllib.parse.urlencode(params)
    raw = json.loads(_http_get(url))
    items: List[RemoteWallpaper] = []
    for row in raw:
        w = int(row.get("width") or 0)
        h = int(row.get("height") or 0)
        # Keep desktop-friendly landscape images
        if w < 1280 or h < 720 or w < h:
            continue
        rating = row.get("rating", "s")
        is_nsfw = rating != "s"
        if not allow_nsfw and is_nsfw:
            continue
        file_url = row.get("file_url") or row.get("sample_url") or ""
        thumb = row.get("preview_url") or row.get("sample_url") or ""
        if not file_url or not thumb:
            continue
        ext = os.path.splitext(urllib.parse.urlparse(file_url).path)[1].lower() or ".jpg"
        tag_words = (row.get("tags") or "").split()[:3]
        title = " ".join(t.replace("_", " ").title() for t in tag_words) or f"Yandere {row.get('id')}"
        items.append(
            RemoteWallpaper(
                id=str(row.get("id", "")),
                source="yandere",
                title=title,
                thumb_url=thumb,
                download_url=file_url,
                is_live=False,
                is_nsfw=is_nsfw,
                resolution=f"{w}x{h}",
                ext=ext,
            )
        )
    return items


def fetch_desktophut(
    query: str,
    category: str,
    allow_nsfw: bool,
    page: int,
) -> List[RemoteWallpaper]:
    if query.strip():
        params = {"q": query.strip(), "page": str(page), "limit": "24"}
        url = "https://www.desktophut.com/api/wallpapers/search?" + urllib.parse.urlencode(params)
    else:
        params = {"page": str(page), "limit": "24"}
        if category:
            params["category"] = category
        url = "https://www.desktophut.com/api/wallpapers?" + urllib.parse.urlencode(params)

    raw = json.loads(_http_get(url))
    items: List[RemoteWallpaper] = []
    for row in raw.get("data", []):
        if row.get("type_name") not in (None, "video"):
            continue
        thumb = row.get("thumbnail_url") or ""
        preview = row.get("preview_clip_url") or ""
        slug = row.get("slug") or ""
        title = str(row.get("title", "Live Wallpaper")).replace(" Live Wallpaper", "")
        if not thumb or not slug:
            continue
        is_placeholder = "nsfw_min" in thumb.lower()
        is_nsfw = is_placeholder or ("nsfw" in title.lower())
        if not allow_nsfw and is_nsfw:
            continue
        # DesktopHut serves a generic blurred 'NSFW' placeholder image (nsfw_min.png);
        # use the real MP4 preview clip so cache_thumb() extracts an actual video frame.
        effective_thumb = preview if (is_placeholder and preview) else thumb
        items.append(
            RemoteWallpaper(
                id=str(row.get("id", slug)),
                source="desktophut",
                title=title,
                thumb_url=effective_thumb,
                download_url=preview,  # Resolved to full 4K MP4 on download via slug detail API
                is_live=True,
                is_nsfw=is_nsfw,
                resolution=str(row.get("resolution", "HD")),
                ext=".mp4",
                slug=slug,
            )
        )
    return items


def fetch_motionbgs(
    query: str,
    category: str,
    page: int,
) -> List[RemoteWallpaper]:
    if query.strip():
        q = urllib.parse.quote_plus(query.strip())
        url = f"https://motionbgs.com/search?q={q}&page={page}"
    elif category:
        url = f"https://motionbgs.com/tag:{urllib.parse.quote(category)}/page/{page}" if page > 1 else f"https://motionbgs.com/tag:{urllib.parse.quote(category)}/"
    else:
        url = f"https://motionbgs.com/page/{page}" if page > 1 else "https://motionbgs.com/"

    html = _http_get(url).decode("utf-8", "ignore")
    # MotionBGs media paths follow /media/<id>/<slug>.<res>.jpg
    matches = re.findall(r"/media/(\d+)/([a-zA-Z0-9_-]+)\.(\d+x\d+)\.jpg", html)
    seen: set[str] = set()
    items: List[RemoteWallpaper] = []
    for wid, slug, res in matches:
        if wid in seen:
            continue
        seen.add(wid)
        thumb = f"https://motionbgs.com/media/{wid}/{slug}.{res}.jpg"
        video_url = f"https://motionbgs.com/media/{wid}/{slug}.960x540.mp4"
        items.append(
            RemoteWallpaper(
                id=wid,
                source="motionbgs",
                title=slug.replace("-", " ").title(),
                thumb_url=thumb,
                download_url=video_url,
                is_live=True,
                is_nsfw=False,
                resolution=res,
                ext=".mp4",
                slug=slug,
            )
        )
    return items[:24]


def fetch_wikimedia(
    query: str,
    category: str,
    page: int,
) -> List[RemoteWallpaper]:
    offset = max(0, (page - 1) * 20)
    if query.strip():
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": f"filetype:bitmap {query.strip()}",
            "gsrnamespace": "6",
            "gsrlimit": "24",
            "gsroffset": str(offset),
            "prop": "imageinfo",
            "iiprop": "url|size",
            "iiurlwidth": "480",
            "format": "json",
        }
    else:
        cat = category or "Category:Featured_pictures_on_Wikimedia_Commons"
        params = {
            "action": "query",
            "generator": "categorymembers",
            "gcmtitle": cat,
            "gcmtype": "file",
            "gcmlimit": "24",
            "prop": "imageinfo",
            "iiprop": "url|size",
            "iiurlwidth": "480",
            "format": "json",
        }
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
    raw = json.loads(_http_get(url, ua=WIKI_UA))
    pages = (raw.get("query") or {}).get("pages") or {}
    items: List[RemoteWallpaper] = []
    for pid, pdata in pages.items():
        infos = pdata.get("imageinfo") or []
        if not infos:
            continue
        info = infos[0]
        w = int(info.get("width") or 0)
        h = int(info.get("height") or 0)
        if w < 1280 or h < 720 or w < h:
            continue
        full_url = info.get("url") or ""
        thumb = info.get("thumburl") or full_url
        ext = os.path.splitext(urllib.parse.urlparse(full_url).path)[1].lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            continue
        title = str(pdata.get("title", "")).replace("File:", "")
        title = os.path.splitext(title)[0].replace("_", " ")
        items.append(
            RemoteWallpaper(
                id=str(pid),
                source="wikimedia",
                title=title[:48],
                thumb_url=thumb,
                download_url=full_url,
                is_live=False,
                is_nsfw=False,
                resolution=f"{w}x{h}",
                ext=ext,
            )
        )
    return items


def fetch_wallpapers(
    source: str,
    query: str = "",
    category: str = "",
    purity: str = "all",
    allow_nsfw: bool = False,
    page: int = 1,
    wallhaven_api_key: str = "",
) -> List[RemoteWallpaper]:
    if source == "wallhaven":
        return fetch_wallhaven(query, category, purity, allow_nsfw, page, wallhaven_api_key)
    if source == "yandere":
        return fetch_yandere(query, category, purity, allow_nsfw, page)
    if source == "desktophut":
        return fetch_desktophut(query, category, allow_nsfw, page)
    if source == "motionbgs":
        return fetch_motionbgs(query, category, page)
    if source == "wikimedia":
        return fetch_wikimedia(query, category, page)
    return []


def resolve_download_url(item: RemoteWallpaper) -> str:
    """Resolve full-resolution download URL (e.g. DesktopHut 4K MP4 or MotionBGs HD MP4)."""
    if item.source == "desktophut" and item.slug:
        try:
            detail_url = f"https://www.desktophut.com/api/wallpapers/{urllib.parse.quote(item.slug)}"
            data = json.loads(_http_get(detail_url)).get("data") or {}
            full = data.get("download_url") or data.get("video_url") or data.get("preview_clip_url")
            if full:
                return str(full)
        except Exception:
            pass
    if item.source == "motionbgs" and item.id and item.slug:
        # Try HD download endpoint first; fall back to media mp4
        hd_url = f"https://motionbgs.com/dl/hd/{item.id}"
        try:
            req = urllib.request.Request(hd_url, method="HEAD", headers={"User-Agent": BROWSER_UA})
            with urllib.request.urlopen(req, timeout=8) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if "video" in ctype or "octet-stream" in ctype:
                    return hd_url
        except Exception:
            pass
    return item.download_url


def download_wallpaper(
    item: RemoteWallpaper,
    dest_dir: str,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> str:
    """Download a remote wallpaper into dest_dir with clean Enishi naming prefixes."""
    os.makedirs(dest_dir, exist_ok=True)
    url = resolve_download_url(item)
    ua = WIKI_UA if item.source == "wikimedia" else BROWSER_UA

    prefixes: List[str] = []
    if item.is_nsfw:
        prefixes.append("nsfw")
    if item.is_live:
        prefixes.append("live")
    prefixes.append(item.source)

    slug = _safe_slug(item.title, 36)
    ext = item.ext if item.ext.startswith(".") else f".{item.ext}"
    filename = f"{'-'.join(prefixes)}-{slug}-{item.id[:8]}{ext}"
    dest = os.path.join(dest_dir, filename)
    tmp = dest + ".part"

    req = urllib.request.Request(url, headers={"User-Agent": ua})
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        with open(tmp, "wb") as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if on_progress:
                    on_progress(done, total)
    os.replace(tmp, dest)
    return dest
