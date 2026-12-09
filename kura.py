import tkinter as tk
from tkinter import font, messagebox, simpledialog
import random
import re
import shutil
import datetime
import threading
import asyncio
import queue
import os
import glob
import io
import urllib.request
import urllib.parse
import json
import base64
import zlib
import csv
import colorsys
import time
import sys
import math
from concurrent.futures import ThreadPoolExecutor
import yt_dlp
from PIL import Image, ImageTk, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageChops, ImageEnhance

# ==========================================
# DISCORD RICH PRESENCE (pip install -U pypresence)
# ==========================================
try:
    from pypresence import Presence
    try:
        from pypresence import ActivityType
    except ImportError:
        ActivityType = None
    PYPRESENCE_AVAILABLE = True
except ImportError:
    PYPRESENCE_AVAILABLE = False
    ActivityType = None
    print("pypresence not installed. Run: pip install pypresence")

DISCORD_CLIENT_ID = "1577665626686885998"

# ==========================================
# SETTINGS
# ==========================================
USE_BG_IMAGE = False

SEARCH_DEBOUNCE_MS = 350
ROWS_PER_BATCH = 5
STREAM_CACHE_SECONDS = 1200
CHART_COUNTRIES = {"sg": "Singapore", "us": "USA", "gb": "UK", "jp": "Japan", "kr": "Korea"}

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
UI_FONT = "Segoe UI" if IS_WIN else "Helvetica Neue" if IS_MAC else "DejaVu Sans"
MOD_NAME = "Cmd" if IS_MAC else "Ctrl"

def open_path(path):
    """Opens a file or folder with the system's default app."""
    import subprocess
    if IS_WIN:
        os.startfile(path)
    elif IS_MAC:
        subprocess.run(["open", path], check=False)
    else:
        subprocess.run(["xdg-open", path], check=False)

if IS_MAC:
    # Macs have no right mouse button on many mice and trackpads: right-click also means two-finger click / Ctrl+click
    _orig_bind = tk.Misc.bind
    def _bind_mac(self, sequence=None, func=None, add=None):
        result = _orig_bind(self, sequence, func, add)
        if sequence == "<Button-3>" and func is not None:
            _orig_bind(self, "<Button-2>", func, add)
            _orig_bind(self, "<Control-Button-1>", func, add)
        return result
    tk.Misc.bind = _bind_mac

# ==========================================
# VLC INITIALIZATION
# ==========================================
# Use the VLC packed with the installed app; otherwise the one installed on this PC
_here = os.path.dirname(sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__))
vlc_path = os.path.join(_here, "vlc")
if os.path.exists(os.path.join(vlc_path, "libvlc.dll")):
    os.environ["PYTHON_VLC_LIB_PATH"] = os.path.join(vlc_path, "libvlc.dll")
    os.environ["PYTHON_VLC_MODULE_PATH"] = vlc_path
    os.environ["VLC_PLUGIN_PATH"] = os.path.join(vlc_path, "plugins")
elif IS_MAC:
    vlc_path = "/Applications/VLC.app/Contents/MacOS"
    if os.path.exists(vlc_path):
        os.environ.setdefault("PYTHON_VLC_LIB_PATH", os.path.join(vlc_path, "lib", "libvlc.dylib"))
        os.environ.setdefault("PYTHON_VLC_MODULE_PATH", os.path.join(vlc_path, "lib"))
        os.environ.setdefault("VLC_PLUGIN_PATH", os.path.join(vlc_path, "plugins"))
else:
    vlc_path = r"C:\Program Files\VideoLAN\VLC"
if os.path.exists(vlc_path):
    if hasattr(os, 'add_dll_directory'):
        os.add_dll_directory(vlc_path)

def offer_vlc_install():
    """Asks first, then installs 64-bit VLC with Windows' own installer tool (winget)."""
    import subprocess, webbrowser
    window = tk.Tk()
    window.withdraw()
    installed = False
    if not IS_WIN:
        messagebox.showinfo("Kura needs VLC", "Kura plays music with VLC. Install it from the VLC website "
                            "(or run: brew install --cask vlc), then start Kura again.")
        webbrowser.open("https://www.videolan.org/vlc/")
        window.destroy()
        return False
    if messagebox.askyesno("Kura needs VLC", "Kura couldn't load VLC, which it uses to play music.\n\n"
                           "Install VLC (64-bit) now? Windows may ask for your permission."):
        try:
            result = subprocess.run(["winget", "install", "-e", "--id", "VideoLAN.VLC", "--architecture", "x64"],
                                    creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
            installed = result.returncode == 0
        except OSError as e:
            print(f"winget unavailable: {e}")
        if not installed:
            messagebox.showinfo("Install VLC", "Automatic install didn't finish. The VLC website will open; "
                                "install the 64-bit version, then start Kura again.")
            webbrowser.open("https://www.videolan.org/vlc/")
    window.destroy()
    return installed

try:
    import vlc
except Exception as e:
    print(f"VLC couldn't be loaded: {e}")
    if not offer_vlc_install():
        sys.exit(1)
    # drop the settings for the copy that failed, and use the freshly installed one
    for name in ("PYTHON_VLC_LIB_PATH", "PYTHON_VLC_MODULE_PATH", "VLC_PLUGIN_PATH"):
        os.environ.pop(name, None)
    installed_path = r"C:\Program Files\VideoLAN\VLC"
    if os.path.exists(installed_path) and hasattr(os, 'add_dll_directory'):
        os.add_dll_directory(installed_path)
    import vlc

try:
    instance = vlc.Instance(
        '--no-video',
        '--quiet',
        '--network-caching=5000',
        '--file-caching=3000',
        '--no-video-title-show',
    )
    player = instance.media_player_new()
except Exception as e:
    print(f"VLC Initialization Error: {e}")
    instance = None
    player = None

def boost_priority():
    try:
        if sys.platform == "win32":
            import ctypes
            ABOVE_NORMAL_PRIORITY_CLASS = 0x00008000
            ctypes.windll.kernel32.SetPriorityClass(
                ctypes.windll.kernel32.GetCurrentProcess(), ABOVE_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass

# ==========================================
# CONFIGURATION
# ==========================================
# A windowed .exe has no console, so give print() and libraries somewhere to write
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

FROZEN = getattr(sys, 'frozen', False)
if FROZEN:
    app_dir = os.path.dirname(sys.executable)
else:
    app_dir = os.path.dirname(os.path.abspath(__file__))

def find_deno():
    """Looks beside the program, inside a packed .exe, then on the system PATH."""
    name = "deno.exe" if IS_WIN else "deno"
    folders = [app_dir, os.path.join(app_dir, "lib"), os.path.join(app_dir, "..", "Resources"), getattr(sys, "_MEIPASS", app_dir)]
    for folder in folders:
        path = os.path.normpath(os.path.join(folder, name))
        if os.path.exists(path):
            if not IS_WIN and not os.access(path, os.X_OK):
                try:
                    os.chmod(path, 0o755)
                except OSError:
                    pass
            return path
    found = shutil.which("deno")
    if not found and IS_MAC:        # apps started from Finder don't see Homebrew's folders
        found = next((p for p in ("/opt/homebrew/bin/deno", "/usr/local/bin/deno", os.path.expanduser("~/.deno/bin/deno"))
                      if os.path.exists(p)), None)
    return found or os.path.join(app_dir, name)

deno_path = find_deno()

# An installed app can't write into its own install folder, so user files go in %APPDATA%\Kura
if FROZEN:
    if IS_MAC:
        data_dir = os.path.join(os.path.expanduser("~/Library/Application Support"), "Kura")
    else:
        data_dir = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Kura")
    os.makedirs(data_dir, exist_ok=True)
    old_db = os.path.join(app_dir, "kura_data.json")
    if os.path.exists(old_db) and not os.path.exists(os.path.join(data_dir, "kura_data.json")):
        try:
            shutil.copyfile(old_db, os.path.join(data_dir, "kura_data.json"))
        except OSError as e:
            print(f"Couldn't move old data: {e}")
else:
    data_dir = app_dir
DB_PATH = os.path.join(data_dir, "kura_data.json")

YDL_OPTS = {
    'format': 'bestaudio/best',
    'noplaylist': True,
    'quiet': True,
    'no_warnings': True,
    'extract_flat': False,
    'js_runtimes': {'deno': {'path': deno_path}},
}

# --- Neon Night UI Colors ---
BG_APP = "#07070D"
BG_SIDEBAR = "#0D0D18"
BG_MAIN = "#11111F"
BG_CARD = "#191930"
BG_HOVER = "#27274A"
BG_PLAYER = "#0B0B15"
BG_ROW_HOVER = "#1C1C34"
BG_ROW_SELECTED = "#26214A"
BG_INPUT = "#1A1A2E"
BORDER = "#2A2A48"
TEXT_MAIN = "#F5F5FF"
TEXT_SUB = "#9D9DC0"
TEXT_DIM = "#4C4C6E"
ACCENT = "#8B5CF6"
ACCENT_HOVER = "#A78BFA"
ACCENT_2 = "#22D3EE"
ACCENT_3 = "#F472B6"
SLIDER_TRACK = "#2E2E4F"

PLAYLIST_GRADIENTS = [
    ("#4A5568", "#2D3748"), ("#6B4F4F", "#4A3535"), ("#4F6B5A", "#35493D"),
    ("#5A5A7A", "#3C3C55"), ("#7A6A4F", "#544935"), ("#4F6B7A", "#364955"),
]

def _theme(app, side, main, card, hover, player, row, sel, inp, border, sub, dim, a, ah, a2, a3, track):
    return dict(BG_APP=app, BG_SIDEBAR=side, BG_MAIN=main, BG_CARD=card, BG_HOVER=hover, BG_PLAYER=player,
                BG_ROW_HOVER=row, BG_ROW_SELECTED=sel, BG_INPUT=inp, BORDER=border, TEXT_SUB=sub, TEXT_DIM=dim,
                ACCENT=a, ACCENT_HOVER=ah, ACCENT_2=a2, ACCENT_3=a3, SLIDER_TRACK=track)

THEMES = {
    # the one look Kura ships with: neutral greys and a crisp near-white highlight
    "Kura": _theme("#080808", "#0E0E0E", "#131313", "#1F1F1F", "#353535", "#0C0C0C", "#262626", "#3D3D3D",
                   "#212121", "#383838", "#B7B7B7", "#606060", "#EDEDED", "#FFFFFF", "#EDEDED", "#EDEDED", "#3A3A3A"),
}

# ------------------------------------------
# PICTURE THEME (colours are taken from your picture)
# ------------------------------------------
PICTURE_URL = "https://i.pinimg.com/736x/b5/5e/94/b55e94b8377d752355884f8da910dc1c.jpg"
PICTURE_PATH = os.path.join(data_dir, "theme_picture.png")
PICTURE_FULL_PATH = os.path.join(data_dir, "theme_picture_full.png")   # uncropped original
THEME_PICTURE = None          # set while the Picture banner is on
BANNER_STYLE = "Waves"
BANNER_STYLES = ("Picture", "Waves", "Grid", "Mist", "Grain", "Plain")

def picture_palette(img):
    small = img.convert("RGB").resize((80, 80)).quantize(colors=8).convert("RGB")
    found = []
    for count, rgb in small.getcolors(6400):
        h, l, sat = colorsys.rgb_to_hls(*(v / 255 for v in rgb))
        score = (count / 6400) ** 0.4 * (0.08 + sat) * (1 - abs(l - 0.55))
        found.append((score, h, sat))
    found.sort(reverse=True)
    _, hue, sat = found[0]
    other = next(((h, x) for _, h, x in found[1:] if min(abs(h - hue), 1 - abs(h - hue)) > 0.08 and x > 0.15),
                 ((hue + 0.1) % 1, sat))

    def colour(h, l, x):
        return "#%02x%02x%02x" % tuple(int(v * 255) for v in colorsys.hls_to_rgb(h % 1, l, x))

    grey = sat < 0.12          # black and white pictures stay neutral
    tint = 0 if grey else 0.32
    vivid = 0 if grey else max(0.55, min(0.85, sat))
    shade = lambda l: colour(hue, l, tint)
    return _theme(shade(0.035), shade(0.058), shade(0.075), shade(0.125), shade(0.21), shade(0.048),
                  shade(0.15), shade(0.24), shade(0.13), shade(0.22), colour(hue, 0.72, tint * 0.8),
                  shade(0.38), colour(hue, 0.52, vivid), colour(hue, 0.66, vivid),
                  colour(other[0], 0.62, vivid), colour(hue - 0.09, 0.68, vivid), shade(0.23))

def load_picture():
    """Adds the Picture theme if a picture has been saved. Returns the picture, or None."""
    try:
        with Image.open(PICTURE_PATH) as f:
            img = f.convert("RGB")
        return img
    except Exception:
        return None

def save_picture(source):
    """Keeps a copy of a picture (a file path or file object) for the Picture theme."""
    with Image.open(source) as f:
        img = f.convert("RGB")
    img.thumbnail((2000, 2000))
    img.save(PICTURE_FULL_PATH, "PNG")
    img.save(PICTURE_PATH, "PNG")

CROP_RATIO = 3.0

def crop_box(iw, ih, ratio, zoom, cx, cy):
    """The crop rectangle (in picture pixels) for a given zoom and centre, kept inside the picture."""
    cw = min(iw, ih * ratio) * max(0.15, min(1.0, zoom))
    ch = cw / ratio
    x = max(0.0, min(iw - cw, cx - cw / 2))
    y = max(0.0, min(ih - ch, cy - ch / 2))
    return x, y, x + cw, y + ch

def picture_art(w, h):
    """The picture cropped to fill a banner, darkened on the left so text stays readable."""
    img = ImageOps.fit(THEME_PICTURE, (w, h), Image.Resampling.LANCZOS, centering=(0.5, 0.4)).convert("RGBA")
    shade = Image.new("L", (256, 1))
    shade.putdata([int(205 - 165 * min(1, x / 200)) for x in range(256)])
    dark = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dark.putalpha(shade.resize((w, h)))
    img.alpha_composite(dark)
    return img

def apply_theme(name="Kura"):
    """The colours never change; only the banner style does."""
    global THEME_PICTURE, BANNER_STYLE
    picture = load_picture()
    style = load_data().get("banner") or ("Picture" if picture is not None else "Waves")
    if style not in BANNER_STYLES or (style == "Picture" and picture is None):
        style = "Waves"
    BANNER_STYLE = style
    THEME_PICTURE = picture if style == "Picture" else None
    globals().update(THEMES["Kura"])
    base = globals()["ACCENT"]
    globals().update(ACCENT_2=shift_colour(base, 0.03, -0.03), ACCENT_3=shift_colour(base, -0.05, 0.02))

_BANNER_CACHE = {}

def banner_style_art(w, h):
    """The banner for the chosen style (never a picture): drawn from scratch, all in greys."""
    key = (BANNER_STYLE, w, h)
    if key in _BANNER_CACHE:
        return _BANNER_CACHE[key].copy()
    base = diagonal_gradient("#262626", "#0B0B0B", w, h).convert("RGBA")
    style = BANNER_STYLE
    S = 2
    if style == "Waves":
        layer = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        for i in range(9):
            amp = h * S * (0.07 + 0.012 * i)
            phase = i * 0.55
            y0 = h * S * (0.30 + 0.065 * i)
            alpha = 26 + 9 * i
            pts = [(x, y0 + amp * math.sin(x / (w * S) * 6.2 + phase) + amp * 0.5 * math.sin(x / (w * S) * 13 + phase * 2))
                   for x in range(0, w * S + 8, 8)]
            d.line(pts, fill=(255, 255, 255, min(150, alpha)), width=2 * S, joint="curve")
        base.alpha_composite(layer.resize((w, h), Image.Resampling.LANCZOS))
    elif style == "Grid":
        layer = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        vx, vy = w * S * 0.72, -h * S * 0.9
        for i in range(-16, 17):
            d.line([(vx + i * w * S * 0.10, h * S), (vx, vy)], fill=(255, 255, 255, 46), width=S)
        for i in range(1, 12):
            y = vy + (h * S - vy) * (i / 11) ** 1.7
            d.line([(0, y), (w * S, y)], fill=(255, 255, 255, 46), width=S)
        fade = Image.linear_gradient("L").resize((w * S, h * S))       # fades the grid out toward the top
        layer.putalpha(Image.composite(layer.getchannel("A"), Image.new("L", layer.size, 0), fade))
        base.alpha_composite(layer.resize((w, h), Image.Resampling.LANCZOS))
    elif style == "Mist":
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        for fx, fy, fr, a in ((0.78, 0.25, 0.55, 78), (0.55, 0.95, 0.60, 60), (0.98, 0.85, 0.45, 56), (0.35, 0.10, 0.40, 36)):
            r = h * fr
            d.ellipse((w * fx - r * 1.6, h * fy - r, w * fx + r * 1.6, h * fy + r), fill=(255, 255, 255, a))
        base.alpha_composite(layer.filter(ImageFilter.GaussianBlur(max(8, h * 0.18))))
    elif style == "Grain":
        noise = Image.effect_noise((w, h), 40).convert("RGBA")
        base = Image.blend(base, noise, 0.10)
    # darker on the left so the title stays readable
    shade = Image.new("L", (256, 1))
    shade.putdata([int(150 - 120 * min(1, x / 200)) for x in range(256)])
    dark = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dark.putalpha(shade.resize((w, h)))
    base.alpha_composite(dark)
    if len(_BANNER_CACHE) > 24:
        _BANNER_CACHE.clear()
    _BANNER_CACHE[key] = base
    return base.copy()

# ==========================================
# CACHES / WORKERS
# ==========================================
SEARCH_CACHE = {}      # query -> (songs, artists)
STREAM_CACHE = {}      # search_query -> (stream_url, timestamp)
IMG_BYTES_CACHE = {}   # url -> raw bytes
ROW_IMG_CACHE = {}     # url -> PIL image (rounded, 48px)
CIRCLE_CACHE = {}      # (url, size) -> PIL circle image
ARTIST_ART_CACHE = {}  # artist_id -> artwork url
IMG_POOL = ThreadPoolExecutor(max_workers=6)
PREFETCH_POOL = ThreadPoolExecutor(max_workers=1)

def fetch_bytes(url, timeout=10):
    if url in IMG_BYTES_CACHE:
        return IMG_BYTES_CACHE[url]
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        data = response.read()
    if len(IMG_BYTES_CACHE) > 300:
        IMG_BYTES_CACHE.clear()
    IMG_BYTES_CACHE[url] = data
    return data

def itunes_json(url, timeout=10):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode())

def track_to_song(track):
    small = track.get('artworkUrl100', '') or ''
    title = track.get('trackName', 'Unknown')
    artist = track.get('artistName', 'Unknown Artist')
    return {
        'title': title,
        'artist': artist,
        'artist_id': track.get('artistId'),
        'thumb_small': small,
        'thumbnail': small.replace('100x100bb', '400x400bb'),
        'search_query': f"{title} {artist} audio",
        'duration_ms': track.get('trackTimeMillis') or 0,
    }

def get_artist_art(artist_id):
    """iTunes has no artist photos, so use the artwork of the artist's top song."""
    if artist_id in ARTIST_ART_CACHE:
        return ARTIST_ART_CACHE[artist_id]
    url = None
    try:
        data = itunes_json(f"https://itunes.apple.com/lookup?id={artist_id}&entity=song&limit=2")
        for r in data.get('results', []):
            art = r.get('artworkUrl100')
            if art:
                url = art.replace('100x100bb', '400x400bb')
                break
    except Exception:
        pass
    ARTIST_ART_CACHE[artist_id] = url
    return url

WRONG_VERSION_WORDS = ("live", "remix", "cover", "sped up", "slowed", "reverb", "instrumental",
                       "karaoke", "nightcore", "8d", "loop", "1 hour", "reaction", "video")

def youtube_page_search(query, limit=5):
    """Backup search: reads video ids straight from YouTube's results page, for when yt-dlp's own search comes back empty."""
    try:
        request = urllib.request.Request(
            "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": query, "hl": "en", "gl": "US"}),
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                                   "Chrome/124.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9",
                     "Cookie": "CONSENT=YES+1; SOCS=CAI"})
        with urllib.request.urlopen(request, timeout=10) as response:
            page = response.read().decode("utf-8", "ignore")
        ids = []
        for video_id in re.findall(r'"videoRenderer":\{"videoId":"([\w-]{11})"', page) or re.findall(r'"videoId":"([\w-]{11})"', page):
            if video_id not in ids:
                ids.append(video_id)
        return [f"https://www.youtube.com/watch?v={i}" for i in ids[:limit]]
    except Exception as e:
        play_log(f"Backup YouTube search failed: {e}")
        return []

def describe_info(info):
    """A short note on what yt-dlp found, so a failed play can be explained from the log."""
    try:
        formats = info.get('formats') or []
        audio = [f for f in formats if f.get('acodec') not in (None, 'none')]
        return (f"[formats: {len(formats)}, with audio: {len(audio)}, availability: {info.get('availability')}, "
                f"live: {info.get('live_status')}]")
    except Exception:
        return ""

def rank_videos(entries, search_query, duration_ms):
    """Search results ordered best-first: closest to the real release, so the audio lines up with the lyrics."""
    want = (duration_ms or 0) / 1000
    query = search_query.lower()
    def score(pair):
        position, e = pair
        title = (e.get('title') or '').lower()
        channel = (e.get('channel') or e.get('uploader') or '').lower()
        length = e.get('duration') or 0
        points = position * 1.5
        if want:
            points += min(abs(length - want), 120) if length else 60
        for word in WRONG_VERSION_WORDS:
            if re.search(rf"\b{word}\b", title) and not re.search(rf"\b{word}\b", query.replace(" audio", "")):
                points += 15
        if channel.endswith("- topic"):
            points -= 6
        if "official audio" in title:
            points -= 4
        return points
    return [e for _, e in sorted(enumerate(entries), key=score)]

def pick_video(entries, search_query, duration_ms):
    return rank_videos(entries, search_query, duration_ms)[0]

STREAM_HEADERS = {}    # stream_url -> headers YouTube expects for it
PLAY_STATE = {"download_first": False}   # switches on once direct streaming has failed
AUDIO_CACHE_FILES = 20                   # downloaded songs kept on disk
QUERY_LOCKS = {}                         # stops two threads downloading the same song

def play_modes():
    return ["download", "stream"] if PLAY_STATE["download_first"] else ["stream", "download"]

def trim_audio_cache(folder):
    try:
        files = sorted((os.path.join(folder, n) for n in os.listdir(folder)), key=os.path.getmtime, reverse=True)
        for path in files[AUDIO_CACHE_FILES:]:
            os.remove(path)
    except OSError:
        pass       # a file still in use gets removed another time

LAST_PLAY_PROBLEM = [""]

def play_log(msg):
    if "failed" in msg or "didn't play" in msg or "error" in msg.lower():
        LAST_PLAY_PROBLEM[0] = msg.split("): ", 1)[-1] if "VLC state" not in msg else msg
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line)
    try:
        with open(os.path.join(data_dir, "kura_play_log.txt"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

class YDLLog:
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): play_log(f"yt-dlp warning: {msg}")
    def error(self, msg): play_log(f"yt-dlp error: {msg}")

def get_stream_url(search_query, duration_ms=0, mode=None):
    """Returns something VLC can play: a YouTube link ("stream") or a local file ("download")."""
    mode = mode or play_modes()[0]
    with QUERY_LOCKS.setdefault(search_query, threading.Lock()):
        cached = STREAM_CACHE.get(search_query)
        if cached:
            source, when = cached
            is_link = source.startswith("http")
            if mode == "download" and not is_link and os.path.exists(source):
                return source
            if mode == "stream" and is_link and time.time() - when < STREAM_CACHE_SECONDS:
                return source
        opts = dict(YDL_OPTS, no_warnings=False, logger=YDLLog())
        targets = []
        if duration_ms:
            try:
                with yt_dlp.YoutubeDL(dict(opts, extract_flat='in_playlist')) as ydl:
                    found = ydl.extract_info(f"ytsearch6:{search_query}", download=False)
                entries = [e for e in found.get('entries', []) if e and e.get('url')]
                targets = [e['url'] for e in rank_videos(entries, search_query, duration_ms)[:4]]
            except Exception as e:
                play_log(f"Best-match search failed, using first result: {e}")
        if not targets:
            targets = youtube_page_search(search_query)
            if targets:
                play_log(f"yt-dlp's search found nothing; using {len(targets)} results from YouTube's page")
        targets.append(f"ytsearch1:{search_query}")
        folder = os.path.join(data_dir, "kura_cache")
        if mode == "download":
            os.makedirs(folder, exist_ok=True)
            opts.update(format='bestaudio[ext=m4a]/bestaudio/best', noprogress=True,
                        outtmpl=os.path.join(folder, '%(id)s.%(ext)s'), updatetime=False)
        source, last_error = None, None
        # the best match is also tried through other YouTube "player clients", which often work when the default one doesn't
        attempts = [(targets[0], None), (targets[0], "android_vr"), (targets[0], "tv")]
        attempts += [(t, None) for t in targets[1:]] + [(t, "android_vr") for t in targets[1:3]]
        for target, client in attempts:     # a result that's blocked or removed just moves on to the next best one
            try:
                tried = dict(opts, extractor_args={'youtube': {'player_client': [client]}}) if client else opts
                with yt_dlp.YoutubeDL(tried) as ydl:
                    info = ydl.extract_info(target, download=(mode == "download"))
                    if info.get('entries'):
                        info = info['entries'][0]
                    if mode == "download":
                        done = info.get('requested_downloads') or [{}]
                        found_file = done[0].get('filepath') or ydl.prepare_filename(info)
                        if not os.path.exists(found_file):      # the extension can differ from what was expected
                            matches = glob.glob(os.path.join(folder, f"{info.get('id', '*')}.*"))
                            matches = [m for m in matches if not m.endswith((".part", ".ytdl"))]
                            if not matches:
                                raise Exception("Download didn't produce a file " + describe_info(info))
                            found_file = max(matches, key=os.path.getmtime)
                        trim_audio_cache(folder)
                        source = found_file
                    else:
                        source = info.get('url')
                        if not source:                           # some videos only list their formats
                            wanted = (info.get('requested_formats') or []) + sorted(
                                [f for f in info.get('formats') or [] if f.get('url') and f.get('acodec') not in (None, 'none')],
                                key=lambda f: (f.get('vcodec') in (None, 'none'), f.get('abr') or 0), reverse=True)
                            source = next((f['url'] for f in wanted if f.get('url')), None)
                        if not source:
                            raise Exception("No stream URL " + describe_info(info))
                        STREAM_HEADERS[source] = info.get('http_headers') or {}
                break
            except Exception as e:
                last_error = e
                play_log(f"{mode} source {target} ({client or 'default client'}) failed: {e}")
        if not source:
            raise last_error or Exception("No playable result")
        STREAM_CACHE[search_query] = (source, time.time())
        return source

LYRICS_CACHE = {}      # search_query -> {"synced": [(ms, line)], "plain": str} / None if not found

def parse_lrc(text):
    lines = []
    for raw in (text or "").splitlines():
        stamps = re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", raw)
        words = re.sub(r"\[[^\]]*\]", "", raw).strip()
        for m, sec in stamps:
            lines.append((int(int(m) * 60000 + float(sec) * 1000), words or "♪"))
    return sorted(lines)

def plain_name(text):
    text = re.sub(r"[\(\[].*?[\)\]]", " ", (text or "").lower())
    text = re.split(r"\s-\s|\bfeat\b|\bft\.", text)[0]
    return " ".join(re.sub(r"[^\w\s]", "", text).split())

def rank_lyrics(versions, seconds):
    """Timed lyrics first, then the version whose length is closest to the audio."""
    def score(v):
        gap = abs(v['duration'] - seconds) if seconds and v['duration'] else 30
        return (not v['synced'], not v['exact'], round(gap))
    return sorted(versions, key=score)

def fetch_lyrics(song):
    """Looks the song up on lrclib.net (free, no key). Raises if the service can't be reached.
    Results by a different artist or with a different title are thrown away."""
    title = re.sub(r"\s*[\(\[](feat|ft|with)\b[^\)\]]*[\)\]]", "", song['title'], flags=re.I)
    artist = song.get('artist', '')
    first_artist = re.split(r",|&| feat| ft\.", artist)[0].strip()
    searches = [{"track_name": title, "artist_name": artist},
                {"track_name": title, "artist_name": first_artist},
                {"q": f"{plain_name(title)} {first_artist}"}]
    versions, seen = [], set()
    for params in searches:
        for r in itunes_json("https://lrclib.net/api/search?" + urllib.parse.urlencode(params)):
            text = r.get('syncedLyrics') or r.get('plainLyrics')
            name, by = plain_name(r.get('trackName')), plain_name(r.get('artistName'))
            if not text or text in seen:
                continue
            if name != plain_name(title) or not (plain_name(first_artist) in by or (by and by in plain_name(artist))):
                continue
            seen.add(text)
            versions.append({"id": r.get('id'), "duration": r.get('duration') or 0,
                             "exact": (r.get('trackName') or '').lower() == song['title'].lower(),
                             "synced": parse_lrc(r.get('syncedLyrics')), "plain": r.get('plainLyrics') or ""})
        if any(v['synced'] for v in versions):
            break
    if not versions:
        return None
    versions = rank_lyrics(versions, (song.get('duration_ms') or 0) / 1000)
    return {"synced": versions[0]["synced"], "plain": versions[0]["plain"], "versions": versions, "choice": 0}

def fmt_ms(ms):
    if not ms or ms < 0:
        return ""
    s = int(ms / 1000)
    return f"{s // 60}:{s % 60:02d}"

# ==========================================
# TOP CHARTS / ACHIEVEMENTS / SONG CARDS
# ==========================================
CHART_CACHE = {}       # country -> (songs, timestamp)

def fetch_chart(country, limit=25):
    """Top songs on the iTunes Store for one country, in chart order."""
    cached = CHART_CACHE.get(country)
    if cached and time.time() - cached[1] < 3600:
        return cached[0]
    feed = itunes_json(f"https://itunes.apple.com/{country}/rss/topsongs/limit={limit}/json")
    entries = feed.get("feed", {}).get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]
    ids = [e["id"]["attributes"]["im:id"] for e in entries]
    if not ids:
        return []
    data = itunes_json(f"https://itunes.apple.com/lookup?id={','.join(ids)}&country={country}")
    tracks = {str(t.get("trackId")): t for t in data.get("results", [])}
    songs = [track_to_song(tracks[i]) for i in ids if i in tracks]
    if songs:
        CHART_CACHE[country] = (songs, time.time())
    return songs

def achievements(stats, days, liked):
    """(name, what to do, progress, goal) for every badge."""
    plays = sum(i["count"] for i in stats.values())
    artists = len({i["song"].get("artist") for i in stats.values()})
    minutes = int(sum(days.values()) // 60)
    best_run, run, last = 0, 0, None
    for day in sorted(datetime.date.fromisoformat(k) for k, v in days.items() if v >= 60):
        run = run + 1 if last and (day - last).days == 1 else 1
        best_run, last = max(best_run, run), day
    favourite = max((i["count"] for i in stats.values()), default=0)
    return [("First spin", "Play a song", plays, 1),
            ("Regular", "Play 100 songs", plays, 100),
            ("Explorer", "Hear 25 artists", artists, 25),
            ("Obsessed", "Play one song 20 times", favourite, 20),
            ("Marathon", "Listen for 10 hours", minutes, 600),
            ("On fire", "7-day streak", best_run, 7),
            ("Collector", "Like 30 songs", liked, 30)]

def card_font(size, text="", bold=False):
    if re.search(r"[\uac00-\ud7af]", text):                  # Korean
        names = ["malgunbd.ttf" if bold else "malgun.ttf"]
    elif re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", text):   # Japanese / Chinese
        names = ["msyhbd.ttc" if bold else "msyh.ttc", "msgothic.ttc"]
    else:
        names = []
    names += ["segoeuib.ttf" if bold else "segoeui.ttf", "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"]
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)

def wrap_text(text, fnt, width, max_lines):
    """Wraps by pixel width, splitting long words (or text with no spaces) by character."""
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if fnt.getlength(trial) <= width:
            line = trial
            continue
        if line:
            lines.append(line)
        line = ""
        for ch in word:
            if fnt.getlength(line + ch) > width:
                lines.append(line)
                line = ""
            line += ch
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and fnt.getlength(lines[-1] + "…") > width:
            lines[-1] = lines[-1][:-1]
        lines[-1] += "…"
    return lines

def make_song_card(song, art_bytes, lyric=""):
    """A 1080x1350 picture of the song, ready to post."""
    w, h = 1080, 1350
    card = make_backdrop(art_bytes, w, h).convert("RGB")
    if art_bytes:
        art = ImageOps.fit(Image.open(io.BytesIO(art_bytes)).convert("RGB"), (640, 640), Image.Resampling.LANCZOS)
    else:
        art = diagonal_gradient(ACCENT, ACCENT_2, 640, 640)
    art = round_corners(art, 36)
    card.paste(art, (220, 110), art)
    d = ImageDraw.Draw(card)
    y = 800
    def block(text, size, fill, bold, max_lines, gap):
        nonlocal y
        fnt = card_font(size, text, bold)
        for line in wrap_text(text, fnt, 920, max_lines):
            d.text((w / 2, y), line, font=fnt, fill=fill, anchor="ma")
            y += int(size * 1.3)
        y += gap
    block(song["title"], 56, "white", True, 2, 6)
    block(song.get("artist", ""), 36, "#C8C8DC", False, 1, 34)
    if lyric:
        block(f"“{lyric}”", 40, ACCENT_2, True, 3, 0)
    d.text((w / 2, h - 60), "♪ Kura", font=card_font(30, bold=True), fill=ACCENT_HOVER, anchor="ms")
    return card

# ==========================================
# IMPORT / RECAP / GAME HELPERS
# ==========================================
def video_to_song(entry):
    """Turns one YouTube playlist entry into a Kura song. None for private or deleted videos."""
    title = (entry.get("title") or "").strip()
    if not title or title in ("[Private video]", "[Deleted video]"):
        return None
    artist = re.sub(r"\s*(- Topic|VEVO)$", "", entry.get("channel") or entry.get("uploader") or "").strip()
    title = re.sub(r"\s*[\(\[][^\)\]]*\b(official|lyrics?|video|audio|visuali[sz]er|mv|m/v)\b[^\)\]]*[\)\]]", "",
                   title, flags=re.I).strip() or title
    if " - " in title:
        artist, title = (part.strip() for part in title.split(" - ", 1))
    thumb = f"https://i.ytimg.com/vi/{entry['id']}/mqdefault.jpg" if entry.get("id") else ""
    return {"title": title, "artist": artist or "Unknown Artist", "artist_id": None,
            "thumb_small": thumb, "thumbnail": thumb, "search_query": f"{title} {artist} audio",
            "duration_ms": int((entry.get("duration") or 0) * 1000)}

def fetch_youtube_playlist(url, limit=200):
    opts = dict(YDL_OPTS, extract_flat="in_playlist", noplaylist=False, playlistend=limit)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    songs = [s for s in (video_to_song(e) for e in info.get("entries", []) if e) if s]
    return info.get("title") or "Imported playlist", songs

def make_song(title, artist, duration_ms=0):
    """A song without artwork; Kura looks the picture up the first time it plays."""
    return {"title": title, "artist": artist or "Unknown Artist", "artist_id": None,
            "thumb_small": "", "thumbnail": "", "search_query": f"{title} {artist} audio",
            "duration_ms": duration_ms}

def spotify_link(text):
    """('playlist' or 'album', id) from a Spotify link or URI, else None."""
    m = re.search(r"(?:open\.spotify\.com/(?:intl-[\w-]+/)?(?:embed/)?|^spotify:)(playlist|album)[/:]([A-Za-z0-9]{10,})",
                  text.strip())
    return (m.group(1), m.group(2)) if m else None

def parse_spotify_embed(page):
    """(name, songs) from the page Spotify serves for embedded players."""
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        raise ValueError("Spotify page had no song data")
    stack, entity = [json.loads(m.group(1))], None
    while stack and entity is None:
        node = stack.pop()
        if isinstance(node, dict):
            if isinstance(node.get("trackList"), list):
                entity = node
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    if entity is None:
        raise ValueError("No song list (private or removed playlist?)")
    songs = []
    for t in entity["trackList"]:
        title = (t.get("title") or "").strip()
        if not title or t.get("entityType", "track") != "track":
            continue
        # several artists are joined by a comma and a no-break space; keep the first
        artist = (t.get("subtitle") or "").split(",\xa0")[0].strip()
        songs.append(make_song(title, artist, int(t.get("duration") or 0)))
    return entity.get("name") or entity.get("title") or "Spotify playlist", songs

def fetch_spotify_playlist(kind, ident):
    req = urllib.request.Request(f"https://open.spotify.com/embed/{kind}/{ident}",
                                 headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=15) as response:
        return parse_spotify_embed(response.read().decode("utf-8", "replace"))

def read_playlist_csv(path):
    """Songs from a CSV file, such as an Exportify export or one saved by Kura."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    songs = []
    for row in rows:
        low = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if isinstance(v, str)}
        def first(*names):
            return next((low[n] for n in names if low.get(n)), "")
        title = first("track name", "title", "name", "song")
        if not title:
            continue
        artist = first("artist name(s)", "artist name", "artist").split(";")[0].strip()
        length = first("duration (ms)", "track duration (ms)", "duration_ms")
        songs.append(make_song(title, artist, int(length) if length.isdigit() else 0))
    return songs

def write_playlist_csv(path, songs):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f)
        out.writerow(["Track Name", "Artist Name(s)", "Duration (ms)"])
        out.writerows([x["title"], x.get("artist", ""), x.get("duration_ms") or 0] for x in songs)

def find_art(song):
    """Artwork details from iTunes for a song that has none, or {} if there is no good match."""
    term = urllib.parse.quote(f"{song['title']} {song.get('artist', '')}")
    data = itunes_json(f"https://itunes.apple.com/search?term={term}&entity=song&limit=5")
    wanted = plain_name(song.get('artist'))
    for track in data.get('results', []):
        found = track_to_song(track)
        name = plain_name(found['artist'])
        if found['thumbnail'] and wanted and name and (wanted in name or name in wanted):
            return {k: found[k] for k in ("thumb_small", "thumbnail", "artist_id")}
    return {}

def find_preview(song):
    """The 30 second iTunes preview for a song, or None."""
    term = urllib.parse.quote(f"{song['title']} {song.get('artist', '')}")
    data = itunes_json(f"https://itunes.apple.com/search?term={term}&entity=song&limit=5")
    by = plain_name(song.get("artist"))
    for r in data.get("results", []):
        other = plain_name(r.get("artistName"))
        if (r.get("previewUrl") and plain_name(r.get("trackName")) == plain_name(song["title"])
                and (by in other or other in by)):
            return r["previewUrl"]
    return None

def make_recap_card(stats, days, today=None):
    """A 1080x1350 picture summing up your listening."""
    today = today or datetime.date.today()
    w, h = 1080, 1350
    card = make_backdrop(None, w, h).convert("RGB")
    d = ImageDraw.Draw(card)
    def line(y, text, size, fill="white", bold=True, x=80):
        fnt = card_font(size, text, bold)
        d.text((x, y), wrap_text(text, fnt, w - x - 80, 1)[0] if text else "", font=fnt, fill=fill)
    week = sum(days.get((today - datetime.timedelta(days=n)).isoformat(), 0) for n in range(7))
    line(80, "My Kura recap", 72)
    line(185, today.strftime("%d %B %Y"), 32, "#C8C8DC", False)
    line(280, f"{int(week // 60)} min", 110, ACCENT_2)
    line(420, f"in the last 7 days  ·  {listening_streak(days, today)}-day streak", 34, "#C8C8DC", False)
    songs = sorted(stats.values(), key=lambda i: -i["count"])[:5]
    artists = {}
    for item in stats.values():
        name = item["song"].get("artist", "Unknown Artist")
        artists[name] = artists.get(name, 0) + item["count"]
    line(520, "Top songs (all time)", 40, ACCENT_HOVER)
    for n, item in enumerate(songs):
        line(590 + n * 58, f"{n + 1}.  {item['song']['title']}", 36)
    line(920, "Top artists (all time)", 40, ACCENT_HOVER)
    for n, name in enumerate(sorted(artists, key=lambda a: -artists[a])[:3]):
        line(990 + n * 58, f"{n + 1}.  {name}", 36)
    line(1260, "♪ Kura", 30, ACCENT_HOVER)
    return card

# ==========================================
# DATABASE FUNCTIONS
# ==========================================
def load_data():
    for path in (DB_PATH, DB_PATH + ".bak"):
        if os.path.exists(path):
            try:
                with open(path, "r") as f:
                    return json.load(f)
            except Exception as e:
                print(f"Couldn't read {path}: {e}")
    return {"playlists": {"Liked Songs": []}}

def save_data(data):
    """Writes to a temp file first, and keeps the previous version as a backup."""
    try:
        tmp = DB_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=4)
        if os.path.exists(DB_PATH):
            try:
                with open(DB_PATH, "r") as f:
                    json.load(f)               # never back up a damaged file
                shutil.copyfile(DB_PATH, DB_PATH + ".bak")
            except ValueError:
                pass
        os.replace(tmp, DB_PATH)
    except Exception as e:
        print(f"Database save error: {e}")

def listening_streak(days, today=None):
    """Days in a row with at least a minute of music. Today doesn't break it until it's over."""
    day = today or datetime.date.today()
    if days.get(day.isoformat(), 0) < 60:
        day -= datetime.timedelta(days=1)
    count = 0
    while days.get(day.isoformat(), 0) >= 60:
        count += 1
        day -= datetime.timedelta(days=1)
    return count

# ==========================================
# DISCORD RPC WRAPPER
# ==========================================
RPC_LOG_PATH = os.path.join(data_dir, "kura_rpc_log.txt")

def rpc_log(msg):
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line)
    try:
        with open(RPC_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

class DiscordRPC:
    """All Discord work happens on ONE dedicated thread (pypresence uses asyncio,
    which breaks when the connection is shared across threads)."""

    def __init__(self, client_id):
        self.client_id = client_id
        rpc_log("[RPC] ---- Kura RPC build 4 started ----")
        try:
            import pypresence
            rpc_log(f"[RPC] pypresence version: {getattr(pypresence, '__version__', 'unknown')}, ActivityType available: {ActivityType is not None}")
        except Exception as ex:
            rpc_log(f"[RPC] pypresence import problem: {ex}")
        rpc_log(f"[RPC] Application ID set: {bool(client_id) and 'YOUR_APPLICATION_ID' not in client_id}")
        self.q = queue.Queue()
        self.thread = None
        self.enabled = bool(PYPRESENCE_AVAILABLE and client_id and "YOUR_APPLICATION_ID" not in client_id)
        if not self.enabled:
            rpc_log("[RPC] Disabled (pypresence missing or Application ID not set).")
            return
        self.thread = threading.Thread(target=self._worker, daemon=True)
        self.thread.start()

    @staticmethod
    def _fix(text, fallback="Unknown"):
        text = (text or fallback).strip() or fallback
        if len(text) < 2:
            text = text.ljust(2, ".")
        return text[:128]

    def _apply(self, rpc, job):
        if job[0] == "clear":
            rpc.clear()
            return
        d = job[1]
        kwargs = dict(
            details=self._fix(d["title"]),
            state=self._fix(f"{d['artist']} (Paused)" if d["paused"] else d["artist"]),
            large_text=self._fix(d["title"]),
        )
        if ActivityType is not None:
            kwargs["activity_type"] = ActivityType.LISTENING
        if not d["paused"] and d.get("start"):
            kwargs["start"] = int(d["start"])
            if d.get("end"):
                kwargs["end"] = int(d["end"])
        rpc_log(f"[RPC] Sending: {d['title']} - {d['artist']}" + (" (paused)" if d["paused"] else ""))
        if d.get("image"):
            try:
                rpc.update(large_image=d["image"], **kwargs)
                return
            except Exception as e:
                rpc_log(f"[RPC] Update with artwork failed ({e}); retrying without artwork.")
        rpc.update(**kwargs)

    def _worker(self):
        asyncio.set_event_loop(asyncio.new_event_loop())
        rpc = None
        pending = None
        warned = False
        while True:
            try:
                job = self.q.get(timeout=5)
            except queue.Empty:
                job = None

            quitting = (job == "quit")
            while not quitting:
                try:
                    nxt = self.q.get_nowait()
                except queue.Empty:
                    break
                if nxt == "quit":
                    quitting = True
                else:
                    job = nxt

            if quitting:
                try:
                    if rpc:
                        rpc.clear()
                        rpc.close()
                except Exception:
                    pass
                return

            if job is not None:
                pending = job
            if pending is None:
                continue

            if rpc is None:
                try:
                    rpc = Presence(self.client_id)
                    rpc.connect()
                    rpc_log("[RPC] Connected to Discord.")
                    warned = False
                except Exception as e:
                    rpc = None
                    if not warned:
                        rpc_log(f"[RPC] Could not connect to Discord ({e}). Will keep retrying.")
                        warned = True
                    continue

            try:
                self._apply(rpc, pending)
                pending = None
            except Exception as e:
                rpc_log(f"[RPC] Update failed: {e}. Reconnecting...")
                try:
                    rpc.close()
                except Exception:
                    pass
                rpc = None

    def update(self, title, artist, image=None, start=None, end=None, paused=False):
        if self.enabled:
            self.q.put(("update", dict(title=title, artist=artist, image=image,
                                       start=start, end=end, paused=paused)))

    def clear(self):
        if self.enabled:
            self.q.put(("clear",))

    def close(self):
        if self.enabled and self.thread:
            self.q.put("quit")
            self.thread.join(timeout=3)

# ==========================================
# IMAGE HELPERS
# ==========================================
def make_rounded_pil(image_data, size=(48, 48), radius=4):
    try:
        img = Image.open(io.BytesIO(image_data)).convert("RGBA")
        img = ImageOps.fit(img, size, Image.Resampling.LANCZOS)
        mask = Image.new("L", size, 0)
        draw = ImageDraw.Draw(mask)
        draw.rounded_rectangle((0, 0, size[0], size[1]), radius=radius, fill=255)
        output = Image.new("RGBA", size, (0, 0, 0, 0))
        output.paste(img, (0, 0), mask=mask)
        return output
    except:
        return None

def make_circle_pil(image_data, size=(130, 130)):
    """Square-crop then cut into a smooth (anti-aliased) circle."""
    try:
        img = Image.open(io.BytesIO(image_data)).convert("RGBA")
        w, h = img.size
        m = min(w, h)
        left, top = (w - m) // 2, (h - m) // 2
        img = img.crop((left, top, left + m, top + m)).resize(size, Image.Resampling.LANCZOS)
        big = Image.new("L", (size[0] * 4, size[1] * 4), 0)
        ImageDraw.Draw(big).ellipse((0, 0, size[0] * 4 - 1, size[1] * 4 - 1), fill=255)
        mask = big.resize(size, Image.Resampling.LANCZOS)
        out = Image.new("RGBA", size, (0, 0, 0, 0))
        out.paste(img, (0, 0), mask)
        return out
    except Exception:
        return None

def average_color(image_data):
    """Dominant-ish colour of the artwork, darkened for use as a header gradient."""
    try:
        img = Image.open(io.BytesIO(image_data)).convert("RGB")
        r, g, b = img.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
        return tuple(max(30, min(150, int(c * 0.65))) for c in (r, g, b))
    except Exception:
        return (60, 60, 60)

def make_gradient(color, w=1600, h=250, bottom=None):
    bottom = bottom or hex_rgb(BG_MAIN)
    strip = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / (h - 1)
        strip.putpixel((0, y), tuple(int(color[i] * (1 - t) + bottom[i] * t) for i in range(3)))
    return strip.resize((w, h))

def hex_rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))

def mix(c1, c2, t):
    a, b = hex_rgb(c1), hex_rgb(c2)
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

def round_corners(img, radius):
    """Anti-aliased rounded corners. Squarer than before (only true circles stay round)."""
    w, h = img.size
    if radius < min(w, h) / 2 - 1:
        radius = max(4, int(radius * 0.5))
    big = Image.new("L", (w * 3, h * 3), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * 3 - 1, h * 3 - 1), radius=radius * 3, fill=255)
    out = img.convert("RGBA")
    out.putalpha(big.resize((w, h), Image.Resampling.LANCZOS))
    return out

def diagonal_gradient(c1, c2, w, h, radius=0):
    c2 = mix(c1, c2, 0.85)   # soft, same-family shading
    small = Image.new("RGB", (64, 64))
    small.putdata([hex_rgb(mix(c1, c2, (x + y) / 126)) for y in range(64) for x in range(64)])
    img = small.resize((w, h), Image.Resampling.BICUBIC)
    return round_corners(img, radius) if radius else img

def shift_colour(c, hue=0.0, light=0.0):
    r, g, b = (v / 255 for v in hex_rgb(c))
    hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
    r, g, b = colorsys.hls_to_rgb((hh + hue) % 1.0, max(0.0, min(1.0, ll + light)), ss)
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))

def hero_art(w, h):
    """Home banner: your picture, or a plain card."""
    if THEME_PICTURE is not None:
        return picture_art(w, h).convert("RGB")
    if BANNER_STYLE == "Plain":
        return diagonal_gradient(mix(BG_CARD, "#ffffff", 0.07), BG_MAIN, w, h).convert("RGB")
    return banner_style_art(w, h).convert("RGB")

def make_vinyl(art_bytes, size=300):
    """A record with grooves and the album art as its label."""
    big = size * 2
    disc = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(disc)
    d.ellipse((0, 0, big - 1, big - 1), fill=(12, 12, 16, 255), outline=hex_rgb(ACCENT) + (255,), width=4)
    for r in range(int(big * 0.34), int(big * 0.49), 9):
        d.ellipse((big / 2 - r, big / 2 - r, big / 2 + r, big / 2 + r), outline=(44, 44, 54, 255), width=2)
    for start in (20, 200):   # light reflections, so the spin is visible
        d.arc((40, 40, big - 40, big - 40), start, start + 35, fill=(110, 110, 135, 255), width=10)
    label = int(big * 0.62)
    art = make_circle_pil(art_bytes, (label, label)) if art_bytes else None
    if art is None:
        art = make_circle_pil_from(diagonal_gradient(ACCENT, ACCENT_2, label, label), label)
    disc.alpha_composite(art, ((big - label) // 2, (big - label) // 2))
    d.ellipse((big / 2 - 14, big / 2 - 14, big / 2 + 14, big / 2 + 14), fill=hex_rgb(BG_APP) + (255,))
    return disc.resize((size, size), Image.Resampling.LANCZOS)

def make_circle_pil_from(img, size):
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return make_circle_pil(buf.getvalue(), (size, size))

def make_backdrop(art_bytes, w, h):
    """Blurred, darkened album art used behind the Now Playing screen."""
    if art_bytes:
        img = Image.open(io.BytesIO(art_bytes)).convert("RGB")
        side = max(w, h)
        img = img.resize((side, side)).crop(((side - w) // 2, (side - h) // 2, (side - w) // 2 + w, (side - h) // 2 + h))
        img = img.filter(ImageFilter.GaussianBlur(38))
    else:
        img = diagonal_gradient(ACCENT, ACCENT_2, w, h).convert("RGB")
    img = Image.blend(img, Image.new("RGB", (w, h), hex_rgb(BG_APP)), 0.62)
    return round_corners(img, 22)


def lyric_backdrop(art_bytes, w, h):
    """Big soft colour wash taken from the album art, like Apple Music's lyrics screen."""
    if art_bytes:
        img = Image.open(io.BytesIO(art_bytes)).convert("RGB")
        img = ImageOps.fit(img, (w, h), Image.Resampling.BICUBIC)
        img = img.resize((max(8, w // 8), max(8, h // 8)), Image.Resampling.BILINEAR)   # tiny first: cheap blur
        img = ImageEnhance.Color(img).enhance(1.7)
        img = img.filter(ImageFilter.GaussianBlur(6)).resize((w, h), Image.Resampling.BICUBIC)
        img = ImageEnhance.Brightness(img).enhance(0.82)
    else:
        img = diagonal_gradient(mix(BG_APP, ACCENT, 0.5), mix(BG_APP, ACCENT_2, 0.3), w, h).convert("RGB")
    return Image.blend(img, Image.new("RGB", (w, h), hex_rgb(BG_APP)), 0.36)

def corner_tiles(r, colour):
    """Four small corner pieces that round off a canvas (small items, so they never block clicks)."""
    s = 4
    big = Image.new("L", (2 * r * s, 2 * r * s), 255)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, 2 * r * s - 1, 2 * r * s - 1), radius=r * s, fill=0)
    mask = big.resize((2 * r, 2 * r), Image.Resampling.LANCZOS)
    tiles = []
    for qx, qy in ((0, 0), (1, 0), (0, 1), (1, 1)):
        tile = Image.new("RGBA", (r, r), hex_rgb(colour) + (0,))
        tile.putalpha(mask.crop((qx * r, qy * r, qx * r + r, qy * r + r)))
        tiles.append(tile)
    return tiles

# ==========================================
# UI COMPONENTS
# ==========================================
_CORNERS = {}

def neon_box(w, h, radius, fill, outer, colour):
    """Rounded panel with a bright edge and a soft light that bleeds inward (used for hover)."""
    base = rounded_box(w, h, radius, fill, outer, None)
    r = max(2, min(radius, w // 2, h // 2))
    shape = Image.new("L", (w, h), 0)
    ImageDraw.Draw(shape).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, fill=255)
    ring = Image.new("L", (w, h), 0)
    ImageDraw.Draw(ring).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, outline=255, width=3)
    sigma = max(1.2, min(4.5, min(w, h) / 10))           # small buttons get a tight glow, so their text stays readable
    strength = 0.75 if min(w, h) < 50 else 1.4
    glow = ring.filter(ImageFilter.GaussianBlur(sigma)).point(lambda v: min(190, int(v * strength)))
    edge = Image.new("L", (w, h), 0)
    ImageDraw.Draw(edge).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, outline=255, width=2)
    mask = ImageChops.lighter(ImageChops.multiply(glow, shape), edge)
    return Image.composite(Image.new("RGB", (w, h), colour), base, mask)

def rounded_box(w, h, radius, fill, outer, border=None):
    """A smooth-edged rectangle. Only the corners are supersampled, so large panels stay fast."""
    if isinstance(border, str) and border.startswith("neon:"):
        return neon_box(w, h, radius, fill, outer, border[5:])
    r = max(2, min(radius, w // 2, h // 2))
    key = (r, fill, outer, border)
    tile = _CORNERS.get(key)
    if tile is None:
        n = (2 * r + 2) * 4
        big = Image.new("RGB", (n, n), outer)
        ImageDraw.Draw(big).rounded_rectangle((0, 0, n - 1, n - 1), radius=r * 4, fill=fill,
                                              outline=border, width=4 if border else 0)
        tile = _CORNERS[key] = big.resize((n // 4, n // 4), Image.Resampling.LANCZOS)
    img = Image.new("RGB", (w, h), fill)
    if border:
        ImageDraw.Draw(img).rectangle((0, 0, w - 1, h - 1), outline=border)
    t = tile.size[0]
    for sx, dx in ((0, 0), (t - r, w - r)):
        for sy, dy in ((0, 0), (t - r, h - r)):
            img.paste(tile.crop((sx, sy, sx + r, sy + r)), (dx, dy))
    return img

_PHOTOS = {}

def rounded_photo(w, h, radius, fill, outer, border=None):
    key = (w, h, radius, fill, outer, border)
    photo = _PHOTOS.get(key)
    if photo is None:
        if len(_PHOTOS) > 400:
            _PHOTOS.clear()          # widgets keep their own reference, so this is safe
        photo = _PHOTOS[key] = ImageTk.PhotoImage(rounded_box(*key))
    return photo

def pointer_inside(widget):
    """True while the mouse is still over the widget or one of its children."""
    try:
        under = widget.winfo_containing(*widget.winfo_pointerxy())
    except (tk.TclError, KeyError):
        return False
    return under is not None and (str(under) == str(widget) or str(under).startswith(str(widget) + "."))

class RoundedFrame(tk.Frame):
    """A normal frame with a rounded background drawn behind its contents."""
    def __init__(self, parent, fill, outer, radius=16, border=None, **kwargs):
        super().__init__(parent, bg=outer, **kwargs)
        radius = max(6, int(radius * 0.55))
        self.fill, self.outer, self.radius, self.border = fill, outer, radius, border
        self.size = (0, 0)
        self.pending = False
        self.back = tk.Label(self, bd=0, highlightthickness=0, bg=outer)
        self.back.place(x=0, y=0, relwidth=1, relheight=1, bordermode="outside")
        self.back.lower()
        self.bind("<Configure>", self.on_size)

    def on_size(self, e):
        if (e.width, e.height) != self.size:
            self.size = (e.width, e.height)
            if not self.pending:        # one redraw per burst of resize events
                self.pending = True
                self.after_idle(self.redraw)

    def paint(self, fill=None, border=False):
        fill = fill or self.fill
        border = self.border if border is False else border
        if (fill, border) == (self.fill, self.border):
            return
        self.fill, self.border = fill, border
        self.redraw()

    def redraw(self):
        self.pending = False
        w, h = self.size
        if w < 4 or h < 4 or not self.winfo_exists():
            return
        self.photo = rounded_photo(w, h, self.radius, self.fill, self.outer, self.border)
        self.back.configure(image=self.photo)

class RoundButton(tk.Canvas):
    """Pill-shaped button. configure(text=, fg=, bg=) works like on a label."""
    def __init__(self, parent, text, command=None, fnt=(UI_FONT, 10, "bold"), fill=None, fg=None,
                 outer=None, border=None, hover=None, padx=16, pady=7, radius=None, grad=None):
        self.grad = grad
        self.text, self.fnt, self.padx = text, fnt, padx
        self.fill, self.fg = fill or BG_CARD, fg or TEXT_MAIN
        self.outer, self.border = outer or BG_MAIN, border
        self.hover, self.radius = hover or BG_HOVER, radius or 8
        self.hovering = False
        self.fade, self.fade_job = 0.0, None
        self.measure = font.Font(font=fnt)
        self.bh = int(self.measure.metrics("linespace")) + pady * 2
        self.bw = int(self.measure.measure(text)) + padx * 2
        super().__init__(parent, width=self.bw, height=self.bh, bg=self.outer, highlightthickness=0, cursor="hand2")
        self.bind("<Configure>", lambda e: self.redraw(e.width))
        self.bind("<Enter>", lambda e: self.set_hover(True))
        self.bind("<Leave>", lambda e: self.set_hover(False))
        if command:
            self.bind("<Button-1>", lambda e: self.after(10, command))
        self.redraw()

    def set_hover(self, value):
        self.hovering = value
        self.step_fade()

    def step_fade(self):
        goal = 1.0 if self.hovering else 0.0
        if self.fade_job:
            self.after_cancel(self.fade_job)
            self.fade_job = None
        if abs(goal - self.fade) < 0.01:
            self.fade = goal
        else:
            self.fade += (goal - self.fade) * 0.5
            self.fade_job = self.after(24, self.step_fade)
        self.redraw()

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            self.text = kw.pop("text")
            self.bw = int(self.measure.measure(self.text)) + self.padx * 2
            super().configure(width=self.bw)
        self.fg = kw.pop("fg", self.fg)
        self.fill = kw.pop("bg", self.fill)
        if kw or cnf:
            super().configure(cnf, **kw)
        self.redraw()
    config = configure

    def redraw(self, width=None):
        actual = width or self.winfo_width()
        w = actual if actual > 1 else self.bw
        try:
            fill = mix(self.fill, self.hover, self.fade)
        except Exception:
            fill = self.hover if self.hovering else self.fill
        border = self.border
        if self.hovering and not self.grad:
            border = ("neon:" + ACCENT) if (self.fade > 0.35 and self.fill != ACCENT) else mix(fill, ACCENT, 0.75)
        if self.grad:
            c1, c2 = self.grad
            if self.hovering:
                c1, c2 = mix(c1, "#ffffff", 0.18), mix(c2, "#ffffff", 0.18)
            pill = diagonal_gradient(c1, c2, w, self.bh, self.radius)
            base = Image.new("RGBA", pill.size, self.outer)
            base.alpha_composite(pill)
            self.photo = ImageTk.PhotoImage(base)
        else:
            self.photo = rounded_photo(w, self.bh, self.radius, fill, self.outer, border)
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=self.photo)
        label = TEXT_MAIN if (self.hovering and self.fade > 0.35 and self.fill != ACCENT and not self.grad) else self.fg
        self.create_text(w / 2, self.bh / 2, text=self.text, font=self.fnt, fill=label)

ART_BOX, ART_PAD = 84, 8

def framed_art(art, ring):
    """Cover art for the player bar: rounded corners and a soft glow in the cover's own colour."""
    out = Image.new("RGBA", (ART_BOX, ART_BOX), hex_rgb(BG_PLAYER) + (255,))
    if art is None:
        out.alpha_composite(rounded_box(68, 68, 8, BG_CARD, BG_PLAYER).convert("RGBA"), (ART_PAD, ART_PAD))
        return out
    r, g, b = art.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))[:3]
    tint = ImageEnhance.Color(Image.new("RGB", (1, 1), (r, g, b))).enhance(1.8).getpixel((0, 0))
    mask = Image.new("L", (ART_BOX, ART_BOX), 0)
    ImageDraw.Draw(mask).rounded_rectangle((ART_PAD + 2, ART_PAD + 4, ART_BOX - ART_PAD - 3, ART_BOX - ART_PAD - 1),
                                           radius=10, fill=235)
    mask = mask.filter(ImageFilter.GaussianBlur(7))
    out.paste(Image.new("RGB", (ART_BOX, ART_BOX), tint), (0, 0), mask)
    out.alpha_composite(round_corners(art.resize((68, 68), Image.Resampling.LANCZOS), 14), (ART_PAD, ART_PAD))
    return out

class ModernSlider(tk.Canvas):
    def __init__(self, parent, command=None, initial_val=0, height=16, **kwargs):
        super().__init__(parent, height=height, bg=BG_PLAYER, highlightthickness=0, cursor="hand2", **kwargs)
        self.command = command
        self.value = initial_val
        self.is_dragging = False
        self.bind("<Configure>", self.draw)
        self.bind("<Button-1>", self.on_click)
        self.bind("<B1-Motion>", self.on_drag)
        self.bind("<ButtonRelease-1>", self.on_release)

    def draw(self, event=None):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        cy, pad = h / 2, 7
        span = max(1, w - pad * 2)
        self.create_line(pad, cy, pad + span, cy, fill=SLIDER_TRACK, width=4, capstyle=tk.ROUND)
        fill_x = pad + self.value * span
        if self.value > 0:
            self.create_line(pad, cy, fill_x, cy, fill=TEXT_MAIN, width=4, capstyle=tk.ROUND)
        self.create_oval(fill_x - 5, cy - 5, fill_x + 5, cy + 5, fill=TEXT_MAIN, outline="")

    def on_click(self, event):
        self.is_dragging = True
        self.update_value(event.x)
    def refresh(self):
        self.draw()
    def on_drag(self, event):
        if self.is_dragging: self.update_value(event.x)
    def on_release(self, event):
        self.is_dragging = False
        if self.command: self.command(self.value)
    def update_value(self, x):
        w = self.winfo_width()
        if w > 14:
            self.value = max(0.0, min(1.0, (x - 7) / (w - 14)))
            self.refresh()
            if self.command and self.is_dragging: self.command(self.value)
    def set_value(self, val):
        if not self.is_dragging:
            val = max(0.0, min(1.0, val))
            if abs(val - self.value) > 0.0005:
                self.value = val
                self.refresh()

DUNE_LAYERS = ((6.0, 260, 0.5, 24, 0.15), (4.5, 180, -0.7, 17, 0.25), (3.0, 120, 1.0, 10, 0.38))   # amplitude, wavelength, speed, base height, tint

def dune_weight(x, c0, c1, reach=140.0):
    """1 across the middle column, easing to a low swell toward the sides."""
    d = max(c0 - x, x - c1, 0.0)
    f = 1.0 - min(1.0, d / reach)
    return f * f * (3 - 2 * f)

def dune_y(layer, x, bar_h, phase, energy, px, c0, c1):
    amp, wl, speed, base, tint = layer
    env = 0.5 + 0.5 * dune_weight(x, c0, c1)
    swell = 8.0 * energy * math.exp(-((x - px) / 95.0) ** 2) * (1.0 if speed > 0 else 0.75)
    return bar_h - (base + 4) * env + amp * env * math.sin(x * 6.2832 / wl + phase * speed) - swell

def dune_tint(x, bar_w, tint):
    edge = max(0.0, min(1.0, (x + 1) / 40.0, (bar_w - x) / 40.0))
    return mix(BG_PLAYER, mix(BG_PLAYER, ACCENT, tint), edge)

class DuneBackdrop(tk.Canvas):
    """The dunes along the bottom of the player bar, outside the seek bar."""
    H, INSET, STEP = 46, 12, 8
    def __init__(self, parent):
        super().__init__(parent, bg=BG_PLAYER, height=self.H, highlightthickness=0, bd=0)
        self.key, self.layers = None, []

    def build(self, w, c0, c1, bar_w):
        self.delete("all")
        self.layers = []
        xs = [x for x in range(0, w, self.STEP) if not (x + self.INSET >= c0 and x + self.INSET + self.STEP <= c1)]
        for layer in DUNE_LAYERS:
            items = [(x, self.create_rectangle(x, self.H, x + self.STEP, self.H, outline="",
                                               fill=dune_tint(x + self.INSET, bar_w, layer[4]))) for x in xs]
            self.layers.append(items)

    def render(self, bar_w, bar_h, phase, energy, px, c0, c1):
        w = bar_w - 2 * self.INSET
        if w < 50:
            return
        key = (w, int(c0), int(c1))
        if key != self.key:
            self.key = key
            self.build(w, c0, c1, bar_w)
        top = bar_h - self.H
        for layer, items in zip(DUNE_LAYERS, self.layers):
            for x, item in items:
                y = dune_y(layer, x + self.INSET + self.STEP / 2, bar_h, phase, energy, px, c0, c1) - top
                self.coords(item, x, max(0, y), x + self.STEP, self.H)

class PeakMeter:
    """Reads how loud the sound coming out of this PC is right now (Windows audio meter).
    Used to make the seek wave pulse with the music. If it isn't available, ok stays False."""
    CLSID = "BCDE0395-E52F-467C-8E3D-C4579291692E"
    IID_ENUM = "A95664D2-9614-4F35-A746-DE8DB63617E6"
    IID_METER = "C02216F6-8C67-4B5B-9D00-D008E73E0064"

    def __init__(self):
        self.ok, self.meter = False, None
        self.floor = 0.05
        if sys.platform != "win32":
            return
        try:
            import ctypes, uuid
            from ctypes import byref, c_void_p, c_float, c_long, c_ulong, c_ushort, c_ubyte, Structure
            class GUID(Structure):
                _fields_ = [("a", c_ulong), ("b", c_ushort), ("c", c_ushort), ("d", c_ubyte * 8)]
            def guid(text):
                g = GUID()
                ctypes.memmove(byref(g), uuid.UUID(text).bytes_le, 16)
                return g
            self.ctypes, self.byref, self.c_float = ctypes, byref, c_float
            ole = ctypes.windll.ole32
            ole.CoInitialize(None)
            enum = c_void_p()
            if ole.CoCreateInstance(byref(guid(self.CLSID)), None, 23, byref(guid(self.IID_ENUM)), byref(enum)) != 0:
                return
            dev = c_void_p()
            if self.call(enum, 4, [c_long, c_long, c_void_p], 0, 1, byref(dev)) != 0:
                return
            meter = c_void_p()
            if self.call(dev, 3, [c_void_p, c_ulong, c_void_p, c_void_p], byref(guid(self.IID_METER)), 23, None, byref(meter)) != 0:
                return
            self.meter, self.ok = meter, True
        except Exception as e:
            print(f"Audio meter unavailable: {e}")

    def call(self, obj, index, argtypes, *args):
        ct = self.ctypes if hasattr(self, "ctypes") else __import__("ctypes")
        table = ct.cast(obj, ct.POINTER(ct.POINTER(ct.c_void_p))).contents
        fn = ct.WINFUNCTYPE(ct.c_long, ct.c_void_p, *argtypes)(table[index])
        return fn(obj, *args)

    def peak(self):
        if not self.ok:
            return 0.0
        try:
            value = self.c_float()
            if self.call(self.meter, 3, [self.ctypes.c_void_p], self.byref(value)) != 0:
                return 0.0
            return max(0.0, min(1.0, value.value))
        except Exception:
            self.ok = False
            return 0.0

METER = None

class SliderText:
    """Stands in for the old time labels: the numbers are drawn inside the wave bar now."""
    def __init__(self, slider, key):
        self.slider, self.key = slider, key
    def config(self, **kw):
        if "text" in kw:
            self.slider.set_text(self.key, kw["text"])
    configure = config
    def cget(self, name):
        return self.slider.texts[self.key] if name == "text" else ""

class WaveSlider(ModernSlider):
    """Plain seek bar across the middle of the player: a thin track, a filled part and a knob.
    No animation loop, so it costs nothing while music plays. Hover to preview the time you'd jump to."""
    INSET = 12
    PAD = 58
    LINE_Y = 16
    TRACK = 4

    def __init__(self, parent, seed, command=None, length=None, span=None):
        self.seed = seed
        self.length = length
        self.span_fn = span
        super().__init__(parent, command=command, height=36)
        self.texts = {"left": "0:00", "right": "0:00"}
        self.built = None
        self.beat = 0.0
        self.hover = False
        self.is_active = lambda: False
        self.bind("<Motion>", self.on_motion)
        self.bind("<Leave>", self.on_leave)
        self.after(200, self.poll_beat)

    def set_text(self, key, text):
        self.texts[key] = text
        if self.built is not None:
            self.itemconfig(self.txt[key], text=text)

    def column(self, w):
        """Where the middle column of the player bar sits on this canvas."""
        try:
            x0, x1 = self.span_fn()
        except Exception:
            x0, x1 = 0, w
        return max(0, x0), min(w, x1)

    def seek_range(self, w):
        c0, c1 = self.column(w)
        return c0 + self.PAD, max(c0 + self.PAD + 40, c1 - self.PAD)

    def build(self, w, key, sx0, sx1):
        self.delete("all")
        self.built = key
        cy, t = self.LINE_Y, self.TRACK
        self.create_line(sx0, cy, sx1, cy, width=t, capstyle=tk.ROUND, fill=SLIDER_TRACK)
        self.fill = self.create_line(sx0, cy, sx0 + 1, cy, width=t, capstyle=tk.ROUND, fill=ACCENT)
        self.knob = self.create_oval(0, 0, 1, 1, fill="#ffffff", outline="")
        self.txt = {
            "left": self.create_text(sx0 - 12, cy, anchor="e", text=self.texts["left"], font=(UI_FONT, 9), fill=TEXT_SUB),
            "right": self.create_text(sx1 + 12, cy, anchor="w", text=self.texts["right"], font=(UI_FONT, 9), fill=TEXT_SUB),
        }

    def draw(self, event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 300 or h < 20:
            return
        sx0, sx1 = self.seek_range(w)
        key = (w, int(sx0), int(sx1), ACCENT, SLIDER_TRACK, TEXT_SUB)
        if key != self.built:
            self.build(w, key, sx0, sx1)
        px = sx0 + self.value * (sx1 - sx0)
        cy = self.LINE_Y
        self.coords(self.fill, sx0, cy, max(sx0 + 0.5, px), cy)
        r = 7 if (self.hover or self.is_dragging) else 0
        self.coords(self.knob, px - r, cy - r, px + r, cy + r)

    def refresh(self):
        self.draw()

    def poll_beat(self):
        """Feeds the little equalizer on the right. Only reads the volume meter, never draws."""
        global METER
        try:
            if not self.winfo_exists():
                return
            if self.is_active():
                if METER is None:
                    METER = PeakMeter()
                if METER.ok:
                    peak = METER.peak()
                    self.loud = max(peak, getattr(self, "loud", 0.2) * 0.99, 0.08)
                    self.beat = max(min(1.0, peak / self.loud), self.beat * 0.7)
                else:
                    self.beat = 0.7
            else:
                self.beat *= 0.6
        except tk.TclError:
            return
        self.after(80, self.poll_beat)

    def inside(self, e, w):
        sx0, sx1 = self.seek_range(w)
        return sx0 - 8 <= e.x <= sx1 + 8 and abs(e.y - self.LINE_Y) <= 12

    def on_motion(self, e):
        w = self.winfo_width()
        hot = w >= 300 and self.inside(e, w)
        if hot != self.hover:
            self.hover = hot
            self.draw()
        self.show_tip(e)

    def on_leave(self, e):
        self.delete("tip")
        if self.hover:
            self.hover = False
            self.draw()

    def on_click(self, event):
        w = self.winfo_width()
        if w < 300 or not self.inside(event, w):
            return
        self.is_dragging = True
        self.update_value(event.x)

    def update_value(self, x):
        w = self.winfo_width()
        if w > 300:
            sx0, sx1 = self.seek_range(w)
            self.value = max(0.0, min(1.0, (x - sx0) / max(1, sx1 - sx0)))
            self.refresh()
            if self.command and self.is_dragging:
                self.command(self.value)

    def show_tip(self, e):
        self.delete("tip")
        total = self.length() if self.length else 0
        w = self.winfo_width()
        if total <= 0 or w < 300 or not self.inside(e, w):
            return
        sx0, sx1 = self.seek_range(w)
        frac = max(0.0, min(1.0, (e.x - sx0) / max(1, sx1 - sx0)))
        s = int(total * frac / 1000)
        x = max(18, min(w - 18, e.x))
        self.create_rectangle(x - 17, 0, x + 17, 13, fill=BG_CARD, outline=BORDER, tags="tip")
        self.create_text(x, 6, text=f"{s // 60}:{s % 60:02d}", fill=TEXT_MAIN, font=(UI_FONT, 8, "bold"), tags="tip")

APP_VERSION = "3.22.0"
CREATOR = "conv"

def window_handle(root):
    import ctypes
    return ctypes.windll.user32.GetParent(root.winfo_id())

WINDOW_RADIUS = 14

def round_window(root):
    """Gives the borderless window rounded outer corners (square again when maximized)."""
    if sys.platform != "win32" or not getattr(root, "kura_clean", False):
        return
    try:
        import ctypes
        w, h = root.winfo_width(), root.winfo_height()
        if w < 50 or h < 50 or getattr(root, "kura_shape", None) == (w, h):
            return
        root.kura_shape = (w, h)
        user32, gdi = ctypes.windll.user32, ctypes.windll.gdi32
        hwnd = window_handle(root)
        full = w >= root.winfo_screenwidth() - 2 or h >= root.winfo_screenheight() - 2
        if full:
            user32.SetWindowRgn(hwnd, 0, True)
        else:
            r = WINDOW_RADIUS * 2
            user32.SetWindowRgn(hwnd, gdi.CreateRoundRectRgn(0, 0, w + 1, h + 1, r, r), True)
    except Exception as e:
        print(f"Rounded corners failed: {e}")

def set_title_bar(root, hidden):
    """Hides or restores the Windows title bar, keeping Kura on the taskbar."""
    if sys.platform != "win32" or getattr(root, "kura_clean", False) == hidden:
        return
    try:
        import ctypes
        root.kura_clean = hidden          # set first: remapping below fires <Map> again
        root.withdraw()
        root.overrideredirect(hidden)     # Tk then sizes the contents correctly
        root.update_idletasks()
        if hidden:
            user32 = ctypes.windll.user32
            hwnd = window_handle(root)
            style = user32.GetWindowLongW(hwnd, -20)
            user32.SetWindowLongW(hwnd, -20, (style & ~0x00000080) | 0x00040000)   # show on taskbar
            root.withdraw()
        root.deiconify()
        root.focus_force()
        root.kura_shape = None
        if hidden:
            if not getattr(root, "kura_round_bound", False):
                root.kura_round_bound = True
                root.bind("<Configure>", lambda e: round_window(root) if e.widget is root else None, add="+")
            root.after(60, lambda: round_window(root))
        else:
            ctypes.windll.user32.SetWindowRgn(window_handle(root), 0, True)
    except Exception as e:
        print(f"Title bar change failed: {e}")
        root.deiconify()

def minimize_window(root):
    if getattr(root, "kura_clean", False):
        try:
            import ctypes
            ctypes.windll.user32.ShowWindow(window_handle(root), 6)
            return
        except Exception as e:
            print(f"Minimize failed: {e}")
    root.iconify()

def fit_window(root, width=1400, height=850):
    """Opens centred, and never bigger than the screen."""
    x, y, aw, ah = work_area(root)
    w, h = min(width, aw - 20), min(height, ah - 50)
    root.geometry(f"{w}x{h}+{x + (aw - w) // 2}+{y + max(0, (ah - h) // 2 - 15)}")

def work_area(root):
    """The screen minus the taskbar."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            r = wintypes.RECT()
            ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0)
            return r.left, r.top, r.right - r.left, r.bottom - r.top
        except Exception:
            pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()

# ------------------------------------------
# SMOOTH ICONS (drawn large on a 24x24 grid, then shrunk, so edges aren't jagged)
# ------------------------------------------
def draw_icon_art(name, size, colour):
    k = size * 4 / 24
    img = Image.new("RGBA", (size * 4, size * 4), hex_rgb(colour) + (0,))
    d = ImageDraw.Draw(img)
    c = hex_rgb(colour) + (255,)
    clear = hex_rgb(colour) + (0,)

    def pts(points):
        return [(x * k, y * k) for x, y in points]

    def line(*points, w=2.0):
        d.line(pts(points), fill=c, width=max(1, int(w * k)), joint="curve")
        r = w * k / 2
        for x, y in pts((points[0], points[-1])):      # round ends
            d.ellipse((x - r, y - r, x + r, y + r), fill=c)

    def poly(*points):
        d.polygon(pts(points), fill=c)
        line(*points, points[0], w=1.4)                # softens the corners

    def box(x0, y0, x1, y1, r=1.5, fill=c):
        d.rounded_rectangle((x0 * k, y0 * k, x1 * k, y1 * k), radius=r * k, fill=fill)

    def ring(cx, cy, r, w=2.0, start=None, end=None):
        area = ((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k)
        if start is None:
            d.ellipse(area, outline=c, width=int(w * k))
        else:
            d.arc(area, start, end, fill=c, width=int(w * k))

    def dot(cx, cy, r, fill=c):
        d.ellipse(((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k), fill=fill)

    def heart():
        dot(8.2, 9, 4.8)
        dot(15.8, 9, 4.8)
        d.polygon(pts(((3.8, 11), (12, 8), (20.2, 11), (12, 20.5))), fill=c)

    if name == "home":
        poly((12, 3.5), (21, 11), (18.5, 11), (18.5, 20), (5.5, 20), (5.5, 11), (3, 11))
        box(10, 14, 14, 21, 1, clear)
    elif name == "search":
        ring(10.5, 10.5, 7, 2.4)
        line((15.8, 15.8), (20.5, 20.5), w=2.6)
    elif name == "library":
        box(3.5, 4, 7, 20)
        box(9, 4, 12.5, 20)
        line((15.8, 5.5), (19.8, 19), w=3)
    elif name == "play":
        poly((7, 4.5), (20, 12), (7, 19.5))
    elif name == "pause":
        box(6, 4.5, 10, 19.5)
        box(14, 4.5, 18, 19.5)
    elif name == "next":
        poly((4.5, 5.5), (15, 12), (4.5, 18.5))
        box(16.5, 4.8, 19.5, 19.2, 1.2)
    elif name == "prev":
        poly((19.5, 5.5), (9, 12), (19.5, 18.5))
        box(4.5, 4.8, 7.5, 19.2, 1.2)
    elif name in ("volume", "mute"):
        poly((3.5, 9), (7.5, 9), (12.5, 4.5), (12.5, 19.5), (7.5, 15), (3.5, 15))
        if name == "volume":
            ring(12, 12, 4.5, 2, -48, 48)
            ring(12, 12, 8.8, 2, -48, 48)
        else:
            line((15.5, 9), (21, 15))
            line((21, 9), (15.5, 15))
    elif name == "plus":
        line((12, 5), (12, 19), w=2.4)
        line((5, 12), (19, 12), w=2.4)
    elif name == "disc":
        ring(12, 12, 9.5, 2.2)
        dot(12, 12, 3.2)
    elif name == "queue":
        for y in (6, 12):
            line((4, y), (20, y), w=2.4)
        line((4, 18), (11, 18), w=2.4)
        poly((15, 15), (20.5, 18), (15, 21))
    elif name == "lyrics":
        for y, end in ((6, 20), (12, 15), (18, 18)):
            line((4, y), (end, y), w=2.8)
    elif name == "stats":
        box(3.5, 12, 7.5, 21)
        box(10, 3, 14, 21)
        box(16.5, 8, 20.5, 21)
    elif name == "chart":
        line((3.5, 18), (9, 11.5), (13.5, 15), (20.5, 6), w=2.4)
        line((15, 6), (20.5, 6), (20.5, 11.5), w=2.4)
    elif name == "game":
        ring(12, 12, 9.5, 2)
        ring(12, 9.7, 3, 2.2, 180, 70)
        line((13, 12.4), (12, 14), w=2.2)
        dot(12, 17.3, 1.5)
    elif name == "bolt":
        poly((13, 2.5), (5, 13.5), (11, 13.5), (9.5, 21.5), (19, 9.5), (13, 9.5))
    elif name == "back":
        line((15, 5.5), (8.5, 12), (15, 18.5), w=2.8)
    elif name == "settings":
        for y, x in ((6, 15), (12, 8), (18, 13)):
            line((4, y), (20, y), w=2)
            dot(x, y, 3.2)
    elif name == "clock":
        ring(12, 12, 9.5, 2.2)
        line((12, 7), (12, 12), (15.5, 14), w=2.2)
    elif name == "heart":
        heart()
    elif name == "repeat":
        ring(12, 12, 8, 2.4, 20, 320)
        poly((16, 3.5), (20.5, 8.5), (14, 9.5))
    elif name == "download":
        line((12, 4), (12, 15), w=2.4)
        line((7, 10.5), (12, 15.5), (17, 10.5), w=2.4)
        line((5, 20), (19, 20), w=2.4)
    elif name == "sun":
        dot(12, 12, 4.5)
        for i in range(8):
            a = math.pi * i / 4
            line((12 + 7.5 * math.cos(a), 12 + 7.5 * math.sin(a)), (12 + 9.8 * math.cos(a), 12 + 9.8 * math.sin(a)), w=2)
    elif name == "spark":
        poly((12, 3), (14.2, 9.8), (21, 12), (14.2, 14.2), (12, 21), (9.8, 14.2), (3, 12), (9.8, 9.8))
    elif name == "card":
        d.rounded_rectangle((3 * k, 4 * k, 21 * k, 20 * k), radius=3 * k, outline=c, width=int(2 * k))
        dot(9, 10, 2)
        line((6.5, 16.5), (11, 13.5), (14, 15.5), (17.5, 12.5), w=1.8)
    elif name == "note":
        dot(7.5, 17.5, 3.3)
        dot(17, 15.5, 3.3)
        line((9.8, 17), (9.8, 6), (19.3, 4), (19.3, 15), w=2)
    return img.resize((size, size), Image.Resampling.LANCZOS)

_ICONS = {}

def icon_photo(name, size, colour):
    key = (name, size, colour)
    if key not in _ICONS:
        _ICONS[key] = ImageTk.PhotoImage(draw_icon_art(name, size, colour))
    return _ICONS[key]

_CHIPS = {}

def chip_photo(symbol, size, fill, icon_colour):
    """A rounded-square icon badge with transparent corners, so it blends with any card colour."""
    key = (symbol, size, fill, icon_colour)
    if key not in _CHIPS:
        big = size * 4
        img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        ImageDraw.Draw(img).rounded_rectangle((0, 0, big - 1, big - 1), radius=int(big * 0.30),
                                              fill=hex_rgb(fill) + (255,))
        img = img.resize((size, size), Image.Resampling.LANCZOS)
        mark = int(size * 0.52)
        img.alpha_composite(draw_icon_art(symbol, mark, icon_colour), ((size - mark) // 2, (size - mark) // 2))
        _CHIPS[key] = ImageTk.PhotoImage(img)
    return _CHIPS[key]

def ellipsize(text, limit):
    """Cuts long text with a proper ellipsis instead of chopping it mid-word."""
    text = text or ""
    return text if len(text) <= limit else text[:max(1, limit - 1)].rstrip() + "…"

def disc_art(size, c1, c2, symbol="play"):
    """A round gradient button with a smooth symbol in the middle."""
    out = diagonal_gradient(c1, c2, size * 3, size * 3, size * 3 // 2).resize((size, size), Image.Resampling.LANCZOS)
    mark = int(size * 0.5)
    if symbol == "dots":
        d = ImageDraw.Draw(out)
        for i in (-1, 0, 1):
            x, r = size / 2 + i * size * 0.19, size * 0.055
            d.ellipse((x - r, size / 2 - r, x + r, size / 2 + r), fill="#141414")
    else:
        out.alpha_composite(draw_icon_art(symbol, mark, "#141414"), ((size - mark) // 2, (size - mark) // 2))
    return out

def cover_art(name, size, radius=18):
    """A generated playlist cover: gradient, record rings and an icon."""
    c1, c2 = PLAYLIST_GRADIENTS[sum(map(ord, name)) % len(PLAYLIST_GRADIENTS)]
    big = size * 2
    img = diagonal_gradient(c1, c2, big, big).convert("RGBA")
    mark = int(big * 0.4)
    symbol = "heart" if name == "Liked Songs" else "note"
    img.alpha_composite(draw_icon_art(symbol, mark, "#ffffff"), ((big - mark) // 2, (big - mark) // 2))
    return round_corners(img.resize((size, size), Image.Resampling.LANCZOS), radius)

def banner_art(w, h, colour):
    """Page header background: your picture, or the page's colour fading into the app background."""
    if THEME_PICTURE is not None:
        return round_corners(picture_art(w, h), 24)
    if BANNER_STYLE == "Plain":
        img = diagonal_gradient(mix(BG_CARD, "#ffffff", 0.07), BG_MAIN, w, h).convert("RGBA")
    else:
        img = banner_style_art(w, h)
    return round_corners(img, 24)

def display_font(size, weight="bold"):
    """Windows 11's display face for big headings, Segoe UI elsewhere."""
    global _DISPLAY_FAMILY
    if _DISPLAY_FAMILY is None:
        try:
            names = set(font.families())
        except Exception:
            names = set()
        _DISPLAY_FAMILY = "Segoe UI Variable Display" if "Segoe UI Variable Display" in names else UI_FONT
    return (_DISPLAY_FAMILY, size, weight)

_DISPLAY_FAMILY = None

class SleekIcon(tk.Canvas):
    def __init__(self, parent, icon_type, size=20, fg=TEXT_SUB, bg=BG_SIDEBAR, command=None, hover_bg=None):
        super().__init__(parent, width=size, height=size, bg=bg, highlightthickness=0, cursor="hand2" if command else "arrow")
        self.icon_type = icon_type
        self.fg = fg
        self.size = size
        self.command = command
        self.bg_color = bg
        self.hover_bg = hover_bg if hover_bg else bg
        self.draw_icon()
        if self.command:
            self.bind("<Button-1>", self.on_click)
            self.bind("<Enter>", self.on_enter)
            self.bind("<Leave>", self.on_leave)

    def draw_icon(self):
        self.delete("all")
        self.photo = icon_photo(self.icon_type, self.size, self.fg)
        self.create_image(self.size / 2, self.size / 2, image=self.photo)

    def on_click(self, event):
        if self.command: self.command()
    def on_enter(self, event): self.configure(bg=self.hover_bg)
    def on_leave(self, event): self.configure(bg=self.bg_color)

class Equalizer(tk.Canvas):
    """Little dancing bars that move while music is playing (decorative)."""
    def __init__(self, parent, is_active, bars=5, height=28):
        super().__init__(parent, width=bars * 7, height=height, bg=BG_PLAYER, highlightthickness=0)
        self.is_active = is_active
        self.h = height
        self.phase = 0.0
        self.beat_source = lambda: 1.0
        self.bars = [self.create_rectangle(i * 7, height - 3, i * 7 + 4, height,
                     fill=mix(BG_PLAYER, mix(ACCENT, ACCENT_2, i / (bars - 1)), 0.65), outline="") for i in range(bars)]
        self.tick()

    def tick(self):
        if not self.winfo_exists():
            return
        active = self.is_active()
        if active:
            self.phase += 0.55
        for i, bar in enumerate(self.bars):
            level = abs(math.sin(self.phase * (1 + i * 0.23) + i * 1.7)) * (0.3 + 0.7 * self.beat_source()) if active else 0
            self.coords(bar, i * 7, self.h - 3 - level * (self.h - 5), i * 7 + 4, self.h)
        self.after(70 if active else 300, self.tick)

class ScrollableFrame(tk.Frame):
    def __init__(self, container, bg_color):
        super().__init__(container, bg=bg_color)
        self.wheel, self.wheel_job, self.settle_job = 0, None, None
        self.scrolling, self.on_settle = False, None
        self.canvas = tk.Canvas(self, bg=bg_color, highlightthickness=0)
        self.scrollbar = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.scrollable_frame = tk.Frame(self.canvas, bg=bg_color)
        self.scrollable_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas_window = self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)
        self.canvas.bind('<Configure>', lambda e: self.canvas.itemconfig(self.canvas_window, width=e.width))

    def _on_wheel(self, e):
        self.wheel += e.delta * 12 if IS_MAC else e.delta
        if not self.wheel_job:
            self.wheel_job = self.after(15, self._scroll)

    def _scroll(self):
        delta, self.wheel, self.wheel_job = self.wheel, 0, None
        try:
            bbox = self.canvas.bbox("all")
            view = self.canvas.winfo_height()
            if not delta or not bbox or (bbox[3] - bbox[1]) <= view:
                return
            total = bbox[3] - bbox[1]
            start = self.canvas.yview()[0]
            self.scrolling = True
            self.canvas.yview_moveto(max(0.0, min(1 - view / total, start - (delta / 120) * 90 / total)))
            if self.settle_job:
                self.after_cancel(self.settle_job)
            self.settle_job = self.after(120, self._settle)
        except tk.TclError:
            pass

    def _settle(self):
        """Scrolling stopped: let the page put hover highlights where the mouse really is."""
        self.settle_job, self.scrolling = None, False
        if self.on_settle:
            self.on_settle()

    def scroll_to_top(self):
        self.wheel = 0
        self.canvas.yview_moveto(0)

# ==========================================
# SPLASH SCREEN
# ==========================================
class SplashScreen(tk.Toplevel):
    W, H = 460, 290
    BARS = 7

    def __init__(self, parent, on_complete):
        super().__init__(parent)
        self.overrideredirect(True)
        self.configure(bg=BG_APP)
        self.on_complete = on_complete
        W, H = self.W, self.H
        self.geometry(f"{W}x{H}+{(self.winfo_screenwidth() - W) // 2}+{(self.winfo_screenheight() - H) // 2}")
        try:
            self.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        c = tk.Canvas(self, width=W, height=H, bg=BG_APP, highlightthickness=0)
        c.pack()
        self.c = c
        # soft light from the top in the accent colour, fading into the background
        self.backdrop = ImageTk.PhotoImage(diagonal_gradient(mix(BG_APP, ACCENT, 0.16), BG_APP, W, H))
        c.create_image(0, 0, anchor="nw", image=self.backdrop)
        c.create_rectangle(0, 0, W - 1, H - 1, outline=mix(BG_APP, ACCENT, 0.35))
        self.bars = [c.create_line(0, 0, 0, 0, width=6, capstyle=tk.ROUND, fill=BG_APP) for _ in range(self.BARS)]
        self.word = c.create_text(W / 2, 168, text="Kura", font=display_font(40), fill=BG_APP)
        self.tag = c.create_text(W / 2, 208, text="Your music, your way", font=(UI_FONT, 10), fill=BG_APP)
        self.track = c.create_line(70, H - 36, W - 70, H - 36, fill=mix(BG_APP, TEXT_DIM, 0.5), width=2)
        self.bar = c.create_line(70, H - 36, 70, H - 36, fill=ACCENT, width=2)
        self.ver = c.create_text(W - 16, H - 14, anchor="e", text=f"v{APP_VERSION}", font=(UI_FONT, 8), fill=BG_APP)
        self.start = time.monotonic()
        self.after(30, self.round_corners)
        self.tick()

    def round_corners(self):
        if sys.platform != "win32":
            return
        try:
            import ctypes
            hwnd = window_handle(self)
            r = WINDOW_RADIUS * 2
            ctypes.windll.user32.SetWindowRgn(hwnd, ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, self.W + 1, self.H + 1, r, r), True)
        except Exception:
            pass

    def tick(self):
        t = time.monotonic() - self.start
        W, H, c = self.W, self.H, self.c
        ease = lambda v: 1 - (1 - max(0.0, min(1.0, v))) ** 3
        window = ease(t / 0.3)
        logo = ease((t - 0.05) / 0.5)
        word = ease((t - 0.45) / 0.5)
        extra = ease((t - 0.8) / 0.5)
        # equaliser mark: bars rise one after another, then keep moving
        mid = W / 2
        for i, item in enumerate(self.bars):
            rise = ease((t - 0.08 * i) / 0.45)
            beat = 0.55 + 0.45 * math.sin(t * 6.0 + i * 0.9)
            height = 8 + 40 * rise * (0.35 + 0.65 * beat) * (1 - 0.18 * abs(i - self.BARS // 2))
            x = mid + (i - self.BARS // 2) * 16
            c.coords(item, x, 100 + 24 - height / 2 - 24 + 24, x, 100 + 24 + height / 2 - 24 + 24)
            c.itemconfig(item, fill=mix(BG_APP, ACCENT if i % 2 == 0 else ACCENT_2, logo))
        c.itemconfig(self.word, fill=mix(BG_APP, TEXT_MAIN, word))
        c.coords(self.word, mid, 176 - 8 * word)
        c.itemconfig(self.tag, fill=mix(BG_APP, TEXT_SUB, extra))
        c.itemconfig(self.ver, fill=mix(BG_APP, TEXT_DIM, extra))
        c.coords(self.bar, 70, H - 36, 70 + (W - 140) * min(1.0, t / 1.7), H - 36)
        fade_out = 1.0 - ease((t - 1.8) / 0.25)
        try:
            self.attributes("-alpha", min(window, fade_out))
        except tk.TclError:
            pass
        if t < 2.08:
            self.after(15, self.tick)
        else:
            self.finish()

    def finish(self):
        self.destroy()
        self.on_complete()

# ==========================================
# MAIN APP
# ==========================================
class MainApp(tk.Frame):
    def __init__(self, parent, root):
        super().__init__(parent, bg=BG_APP)
        self.pack(fill="both", expand=True)
        self.root = root

        # playback state
        self.queue_list = []
        self.selected_song = None
        self.selected_idx = -1
        self.is_playing = False
        self.current_stream_url = None
        self.current_volume = 0.7
        self.is_muted = False
        self.play_token = 0
        self.shuffle = False
        self.repeat_mode = "all"      # "all" / "one" / "off"
        self.next_idx = None          # pre-picked next song (so prefetch matches shuffle)
        self.history = []             # previously played positions, for "previous" in shuffle
        self.sleep_minutes = 0
        self.sleep_end = False
        self.sleep_timer = None
        self.toast_label = None
        self.user_queue = []          # songs added with "Play next" / "Add to queue"
        self.from_queue = False       # current song came from that queue
        self.art_bytes = None         # artwork of the current song
        self.art_version = 0
        self.mini = None

        # page / search state
        self.search_gen = 0           # increments on every page change (cancels stale loads)
        self.last_query = ""
        self.search_timer = None
        self.current_results = []
        self.current_view = None      # ("home",) / ("playlist", name) / ("search", q) / ("artist", id, name)
        self.back_stack = []
        self.sidebar_labels = {}
        self.nav_rows = {}
        self.artist_hdr = None

        self.song_rows = {}           # idx -> (widgets, source_list, title_label)

        self.ui_queue = queue.Queue()

        self.rpc = DiscordRPC(DISCORD_CLIENT_ID)

        self.db_data = load_data()
        self.playlists = self.db_data.get("playlists", {"Liked Songs": []})

        if USE_BG_IMAGE:
            self.setup_background_image()
        self.theme_name = "Kura"
        self.palette = None
        self.sound = self.db_data.get("sound", "Normal")
        self.restore_geometry = None          # set while the window is maximised
        self.drag_from = None
        self.before_full = None
        self.focus_mode = False
        self.resume_pending = False
        self.radio_request = 0
        self.resume_position = 0
        self.pending_seek = None      # (search_query, ms) to jump to once the song starts
        self.save_ticks = 0
        self.media_down = set()
        self.speed = 1.0
        self.sleep_fade = None
        self.autoplay = self.db_data.get("autoplay", False)
        self.game_player = None
        self.game_round = 0
        self.float_win = None
        self.alarm_at = None
        self.alarm_job = None
        self.wake_token = None
        session = self.db_data.get("session", {})
        self.current_volume = session.get("volume", self.current_volume)
        self.shuffle = session.get("shuffle", False)
        self.repeat_mode = session.get("repeat", "all")
        self.setup_ui()
        self.resume_position = session.get("position", 0)
        self.restore_session(session.get("song"))
        if sys.platform == "win32":
            self.poll_media_keys()
        self.after(30, self._pump_ui)
        self.after(500, self.update_player_state)
        self.clock = (-1, 0.0)
        self.after(60, self.glide_progress)
        self.bind_shortcuts()

    # ------------------------------------------
    # THREAD-SAFE UI HELPERS
    # ------------------------------------------
    def ui(self, fn):
        self.ui_queue.put(fn)

    def _pump_ui(self):
        try:
            for _ in range(25):
                fn = self.ui_queue.get_nowait()
                try:
                    fn()
                except tk.TclError:
                    pass
                except Exception as e:
                    print(f"UI task error: {e}")
        except queue.Empty:
            pass
        self.after(30, self._pump_ui)

    # ------------------------------------------
    # BACKGROUND (optional)
    # ------------------------------------------
    def setup_background_image(self):
        img_url = "https://i.pinimg.com/736x/f2/6b/4a/f26b4ab7ce3f2d79a1760641771e975e.jpg"
        img_path = os.path.join(data_dir, "bg_image.jpg")

        if not os.path.exists(img_path):
            try:
                req = urllib.request.Request(img_url, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req, timeout=8) as response, open(img_path, 'wb') as out_file:
                    out_file.write(response.read())
            except Exception as e:
                print(f"Failed to download image: {e}")

        if os.path.exists(img_path):
            try:
                img = Image.open(img_path).convert("RGBA")
                img = img.resize((1400, 850), Image.Resampling.LANCZOS)
                img = img.filter(ImageFilter.GaussianBlur(15))
                dark_overlay = Image.new("RGBA", img.size, (0, 0, 0, 180))
                img = Image.alpha_composite(img, dark_overlay)

                self.bg_photo = ImageTk.PhotoImage(img)
                self.bg_label = tk.Label(self, bg=BG_APP, image=self.bg_photo)
                self.bg_label.place(x=0, y=0, relwidth=1, relheight=1)
            except Exception as e:
                print(f"Error loading image: {e}")

    # ------------------------------------------
    # UI LAYOUT
    # ------------------------------------------
    def setup_ui(self):
        self.font_logo = font.Font(family=UI_FONT, size=18, weight="bold")
        self.font_h1 = font.Font(family=UI_FONT, size=32, weight="bold")
        self.font_body = font.Font(family=UI_FONT, size=11)
        self.font_small = font.Font(family=UI_FONT, size=9)

        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)
        self.grid_rowconfigure(2, weight=0)
        self.grid_columnconfigure(0, weight=0, minsize=260)
        self.grid_columnconfigure(1, weight=1)
        self.grid_columnconfigure(2, weight=0)

        self.build_title_strip()

        # SIDEBAR
        self.sidebar = RoundedFrame(self, BG_SIDEBAR, BG_APP, radius=22, padx=20, pady=20)
        self.sidebar.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=(4, 8))

        logo = tk.Canvas(self.sidebar, width=180, height=46, bg=BG_SIDEBAR, highlightthickness=0)
        logo.pack(anchor="w", pady=(0, 26))
        logo.create_text(2, 23, text="Kura", anchor="w", fill=TEXT_MAIN, font=self.font_logo)
        self.make_draggable(logo)

        nav_frame = tk.Frame(self.sidebar, bg=BG_SIDEBAR)
        nav_frame.pack(fill="x", pady=(0, 14))

        self.nav_rows = {}

        def add_nav(text, icon_type, command, kind):
            row = RoundedFrame(nav_frame, BG_SIDEBAR, BG_SIDEBAR, radius=14, cursor="hand2", padx=10, pady=6)
            row.pack(fill="x", pady=1)
            icon = SleekIcon(row, icon_type, size=22, fg=TEXT_SUB, bg=BG_SIDEBAR)
            icon.pack(side="left")
            lbl = tk.Label(row, text=text, font=(UI_FONT, 11), bg=BG_SIDEBAR, fg=TEXT_MAIN)
            lbl.pack(side="left", padx=14)
            marker = tk.Frame(row, bg=ACCENT, width=3)
            def rest():
                return BG_ROW_SELECTED if self.current_view and self.current_view[0] == kind else BG_SIDEBAR
            def paint(color):
                active = bool(self.current_view) and self.current_view[0] == kind
                row.paint(color, ("neon:" + ACCENT) if color == BG_HOVER else None)
                if active:
                    marker.place(x=0, rely=0.22, relheight=0.56, width=3)
                    marker.lift()
                else:
                    marker.place_forget()
                icon.fg = ACCENT if active else TEXT_SUB
                icon.draw_icon()
                for w in (icon, lbl):
                    w.configure(bg=color)
            for w in (row, icon, lbl):
                w.bind("<Enter>", lambda e: paint(BG_HOVER))
                w.bind("<Leave>", lambda e: None if pointer_inside(row) else paint(rest()))
                w.bind("<Button-1>", lambda e: command())
            self.nav_rows[kind] = (paint, rest)

        add_nav("Home", "home", lambda: self.change_page("Home"), "home")
        add_nav("Search", "search", lambda: self.search_entry.focus_set(), "search")
        add_nav("Now Playing", "disc", lambda: self.show_view(("nowplaying",)), "nowplaying")
        add_nav("Lyrics", "lyrics", lambda: self.show_view(("lyrics",)), "lyrics")
        add_nav("Queue", "queue", lambda: self.show_view(("queue",)), "queue")
        add_nav("Top Charts", "chart", lambda: self.show_view(("charts", "sg")), "charts")
        add_nav("Guess the Song", "game", lambda: self.show_view(("game",)), "game")
        add_nav("Your Stats", "stats", lambda: self.show_view(("stats",)), "stats")

        # theme picker and mini player live at the bottom of the sidebar
        mini_btn = RoundButton(self.sidebar, "Mini player", self.open_mini, outer=BG_SIDEBAR)
        mini_btn.pack(side="bottom", fill="x", pady=(8, 0))
        tk.Label(self.sidebar, text="YOUR LIBRARY", font=(UI_FONT, 9, "bold"), bg=BG_SIDEBAR, fg=TEXT_SUB).pack(anchor="w", pady=(10, 15))

        new_btn = RoundButton(self.sidebar, "New playlist", self.create_playlist, fg=ACCENT, outer=BG_SIDEBAR)
        new_btn.pack(fill="x", pady=(0, 10))
        self.playlist_frame = tk.Frame(self.sidebar, bg=BG_SIDEBAR)
        self.playlist_frame.pack(fill="x")
        self.refresh_sidebar_playlists()

        # MAIN CONTENT
        self.main_content = RoundedFrame(self, BG_MAIN, BG_APP, radius=22, padx=30, pady=20)
        self.main_content.grid(row=1, column=1, sticky="nsew", padx=(4, 8), pady=(4, 8))

        top_bar = tk.Frame(self.main_content, bg=BG_MAIN)
        self.top_bar = top_bar
        top_bar.pack(fill="x", pady=(0, 20))

        self.back_btn = SleekIcon(top_bar, "back", size=26, fg=TEXT_DIM, bg=BG_MAIN, hover_bg=BG_HOVER, command=self.go_back)
        self.back_btn.pack(side="left", padx=(0, 14))

        # packed before the search box so it keeps its place on the right
        RoundButton(top_bar, "Settings", lambda: self.show_view(("settings",)), padx=14, pady=10).pack(side="right", padx=(14, 0))
        RoundButton(top_bar, "Panel", self.toggle_panel, padx=14, pady=10).pack(side="right", padx=(14, 0))
        self.make_draggable(top_bar)

        search_frame = RoundedFrame(top_bar, BG_INPUT, BG_MAIN, radius=24, border=BORDER, padx=18, pady=9)
        search_frame.pack(side="left", fill="x", expand=True, ipady=4)
        SleekIcon(search_frame, "search", size=16, fg=ACCENT_2, bg=BG_INPUT).pack(side="left")
        self.search_entry = tk.Entry(search_frame, font=self.font_body, bg=BG_INPUT, fg=TEXT_MAIN, insertbackground="white", relief="flat")
        self.search_entry.pack(side="left", fill="x", expand=True, padx=10)
        self.search_entry.insert(0, "What do you want to listen to?")
        self.search_entry.bind("<KeyRelease>", self.on_search_type)
        self.search_entry.bind("<Return>", lambda e: self.trigger_search(force=True))
        self.search_entry.bind("<FocusIn>", lambda e: self.search_entry.delete(0, tk.END) if "What do" in self.search_entry.get() else None)
        self.search_entry.bind("<FocusOut>", self.on_search_focus_out)
        self.search_entry.bind("<FocusIn>", lambda e: search_frame.paint(border="neon:" + ACCENT), add="+")
        self.search_entry.bind("<FocusOut>", lambda e: search_frame.paint(border=BORDER), add="+")

        self.dashboard_scroll = ScrollableFrame(self.main_content, BG_MAIN)
        self.dashboard_scroll.pack(fill="both", expand=True)
        self.dashboard_frame = self.dashboard_scroll.scrollable_frame
        self.dashboard_scroll.on_settle = self.sync_hover

        # BOTTOM PLAYER BAR
        self.player_frame = RoundedFrame(self, BG_PLAYER, BG_APP, radius=22, border=BORDER, height=104, padx=2, pady=2)
        self.player_frame.grid(row=2, column=0, columnspan=3, sticky="nsew", padx=8, pady=(0, 8))

        # thin neon line along the top of the player (takes its middle colour from the album art)
        glow = tk.Canvas(self.player_frame, height=1, bg=BG_PLAYER, highlightthickness=0)
        glow.place(x=24, y=0, relwidth=1, width=-48)
        def paint_glow(e=None):
            width = glow.winfo_width()
            if width < 10:
                return
            glow.delete("all")
        self.paint_glow = paint_glow
        glow.bind("<Configure>", paint_glow)
        self.player_frame.pack_propagate(False)

        self.player_frame.grid_columnconfigure(0, weight=3, minsize=300)
        self.player_frame.grid_columnconfigure(1, weight=4, minsize=400)
        self.player_frame.grid_columnconfigure(2, weight=3, minsize=300)

        left_frame = tk.Frame(self.player_frame, bg=BG_PLAYER)
        left_frame.grid(row=0, column=0, sticky="nsw", padx=14, pady=8)

        art_shadow = tk.Frame(left_frame, bg=BG_PLAYER, width=ART_BOX, height=ART_BOX)
        art_shadow.pack(side="left")
        art_shadow.pack_propagate(False)
        self.art_label = tk.Label(art_shadow, bg=BG_PLAYER, bd=0, highlightthickness=0)
        self.art_label.pack(fill="both", expand=True)
        self.art_ring, self.art_small = ACCENT, None
        self.set_album_art(None)

        info_frame = tk.Frame(left_frame, bg=BG_PLAYER)
        info_frame.pack(side="left", padx=15)
        self.title_label = tk.Label(info_frame, text="Nothing playing", font=(UI_FONT, 12, "bold"), bg=BG_PLAYER, fg=TEXT_MAIN)
        self.title_label.pack(anchor="w")
        self.artist_label = tk.Label(info_frame, text="Artist", font=(UI_FONT, 10), bg=BG_PLAYER, fg=TEXT_SUB, cursor="hand2")
        self.artist_label.pack(anchor="w", pady=(2, 0))
        # clicking the artist name in the player bar opens the artist page
        self.artist_label.bind("<Enter>", lambda e: self.artist_label.configure(font=(UI_FONT, 10, "underline"), fg=TEXT_MAIN) if self.selected_song else None)
        self.artist_label.bind("<Leave>", lambda e: self.artist_label.configure(font=(UI_FONT, 10), fg=TEXT_SUB))
        self.artist_label.bind("<Button-1>", lambda e: self.open_current_artist())

        self.like_btn = tk.Label(left_frame, text="♡", font=(UI_FONT, 18), bg=BG_PLAYER, fg=TEXT_SUB, cursor="hand2")
        self.like_btn.pack(side="left")
        self.like_btn.bind("<Button-1>", lambda e: self.toggle_like())
        for w in (self.art_label, self.title_label):
            w.configure(cursor="hand2")
            w.bind("<Button-1>", lambda e: self.show_view(("nowplaying",)))

        center_frame = tk.Frame(self.player_frame, bg=BG_PLAYER)
        center_frame.grid(row=0, column=1, sticky="n", pady=(3, 0))

        controls_frame = tk.Frame(center_frame, bg=BG_PLAYER)
        controls_frame.pack(pady=(5, 0))

        self.shuffle_btn = self.make_toggle(controls_frame, "SHUFFLE", self.toggle_shuffle)
        SleekIcon(controls_frame, "prev", size=20, fg=TEXT_MAIN, bg=BG_PLAYER, hover_bg=BG_HOVER, command=self.play_previous).pack(side="left", padx=12)

        self.play_btn_canvas = tk.Canvas(controls_frame, width=48, height=48, bg=BG_PLAYER, highlightthickness=0, cursor="hand2")
        self.play_btn_canvas.pack(side="left", padx=12)
        self.play_btn_canvas.bind("<Button-1>", lambda e: self.toggle_play())

        SleekIcon(controls_frame, "next", size=20, fg=TEXT_MAIN, bg=BG_PLAYER, hover_bg=BG_HOVER, command=self.play_next).pack(side="left", padx=12)
        self.repeat_btn = self.make_toggle(controls_frame, "REPEAT ALL", self.cycle_repeat)
        self.repeat_btn.configure(fg=ACCENT_2)

        def middle_column():
            x, _, width, _ = self.player_frame.grid_bbox(1, 0)
            return x - WaveSlider.INSET, x + width - WaveSlider.INSET
        self.progress_slider = WaveSlider(self.player_frame, lambda: self.selected_song['search_query'] if self.selected_song else "kura",
                                          command=self.on_progress_change,
                                          length=lambda: player.get_length() if player and self.current_stream_url else 0,
                                          span=middle_column)
        self.progress_slider.place(x=WaveSlider.INSET, rely=1.0, y=-2, relwidth=1.0, width=-2 * WaveSlider.INSET,
                                   height=36, anchor="sw")
        self.progress_slider.is_active = lambda: self.is_playing
        self.time_lbl = SliderText(self.progress_slider, "left")
        self.dur_lbl = SliderText(self.progress_slider, "right")

        right_frame = tk.Frame(self.player_frame, bg=BG_PLAYER)
        right_frame.grid(row=0, column=2, sticky="nse", padx=20, pady=15)

        self.make_toggle(right_frame, "LYRICS", lambda: self.show_view(("lyrics",)))
        self.sleep_btn = self.make_toggle(right_frame, "SLEEP", self.cycle_sleep)

        eq = Equalizer(right_frame, lambda: self.is_playing, bars=9, height=30)
        eq.pack(side="left", padx=(6, 14))
        eq.beat_source = lambda: self.progress_slider.beat

        self.vol_icon = SleekIcon(right_frame, "volume", size=18, fg=TEXT_SUB, bg=BG_PLAYER, hover_bg=BG_HOVER, command=self.toggle_mute)
        self.vol_icon.pack(side="left", padx=(0, 10))

        self.vol_slider = ModernSlider(right_frame, command=self.on_volume_change, initial_val=self.current_volume, height=16, width=100)
        self.vol_slider.pack(side="left", fill="x", expand=True, pady=10)
        self.vol_slider.bind("<MouseWheel>", lambda e: self.nudge_volume(0.05 if e.delta > 0 else -0.05))

        for part in (left_frame, center_frame, right_frame):      # the seek canvas sits underneath the three columns
            tk.Misc.lift(part)
        self.update_play_icon("play")
        self.build_now_panel()
        self.show_view(("home",), push=False)

    # ------------------------------------------
    # DISCORD PRESENCE
    # ------------------------------------------
    def push_presence(self, paused=False):
        if not self.selected_song or not self.pref("discord"):
            return
        cur_ms = player.get_time() if player else 0
        len_ms = player.get_length() if player else 0
        pos = cur_ms / 1000 if cur_ms and cur_ms > 0 else 0
        length = len_ms / 1000 if len_ms and len_ms > 0 else 0
        start = time.time() - pos
        end = start + length if length > 0 else None
        self.rpc.update(
            title=self.selected_song['title'],
            artist=self.selected_song.get('artist', 'Unknown Artist'),
            image=self.selected_song.get('thumbnail'),
            start=start,
            end=end,
            paused=paused,
        )

    # ------------------------------------------
    # NAVIGATION
    # ------------------------------------------
    def show_view(self, view, push=True):
        """Single entry point for every page. Handles history, cancels stale loads."""
        cur = self.current_view
        if push and cur and cur != view and not (cur[0] == "search" and view[0] == "search"):
            self.back_stack.append(cur)
            if len(self.back_stack) > 50:
                self.back_stack.pop(0)
        self.stop_game()
        self.current_view = view
        self.search_gen += 1
        gen = self.search_gen
        self.last_query = view[1] if view[0] == "search" else ""
        self.clear_dashboard()

        kind = view[0]
        if kind == "home":
            self.build_home_page()
        elif kind == "playlist":
            self.build_playlist_page(view[1])
        elif kind == "search":
            self.begin_search(view[1], gen)
        elif kind == "artist":
            self.build_artist_page(view[1], view[2], gen)
        elif kind == "nowplaying":
            self.build_now_playing()
        elif kind == "lyrics":
            self.build_lyrics_page()
        elif kind == "queue":
            self.build_queue_page()
        elif kind == "recent":
            self.build_recent_page()
        elif kind == "settings":
            self.build_settings_page()
        elif kind == "stats":
            self.build_stats_page()
        elif kind == "game":
            self.build_game_page()
        elif kind == "charts":
            self.build_charts_page(view[1], gen)
        self.update_nav_state()
        self.reveal_page()

    def reveal_page(self):
        """A quick wipe that uncovers the new page from the top."""
        old = getattr(self, "cover", None)
        if old is not None:
            try: old.destroy()
            except tk.TclError: pass
        try:
            cover = tk.Frame(self.dashboard_scroll.master, bg=BG_MAIN)
            cover.place(in_=self.dashboard_scroll, relx=0, rely=1, relwidth=1, relheight=1, anchor="sw")
        except tk.TclError:
            return
        self.cover = cover
        def step(i=0):
            if self.cover is not cover:
                return
            t = 1 - (1 - i / 9) ** 3
            if i >= 9:
                self.cover = None
                cover.destroy()
                return
            cover.place_configure(relheight=1 - t)
            self.after(14, lambda: step(i + 1))
        step()

    def go_back(self):
        if not self.back_stack:
            return
        view = self.back_stack.pop()
        self.show_view(view, push=False)

    def change_page(self, page_name):
        if page_name == "Home":
            self.show_view(("home",))
        elif page_name in self.playlists:
            self.show_view(("playlist", page_name))

    def update_nav_state(self):
        try:
            self.back_btn.fg = TEXT_MAIN if self.back_stack else TEXT_DIM
            self.back_btn.draw_icon()
            for paint, rest in self.nav_rows.values():
                paint(rest())
            for name, lbl in self.sidebar_labels.items():
                active = self.current_view == ("playlist", name)
                lbl.configure(fg=TEXT_MAIN if active else TEXT_SUB,
                              font=(UI_FONT, 11, "bold") if active else (UI_FONT, 11))
        except tk.TclError:
            pass

    def open_artist(self, artist_id, name):
        if not name:
            return
        self.show_view(("artist", artist_id, name))

    def open_current_artist(self):
        s = self.selected_song
        if s:
            self.open_artist(s.get('artist_id'), s.get('artist'))

    # ------------------------------------------
    # PLAYLISTS / SIDEBAR
    # ------------------------------------------
    def refresh_sidebar_playlists(self):
        for widget in self.playlist_frame.winfo_children():
            widget.destroy()
        self.sidebar_labels = {}
        for pl in self.playlists.keys():
            c1, _ = PLAYLIST_GRADIENTS[sum(map(ord, pl)) % len(PLAYLIST_GRADIENTS)]
            row = tk.Frame(self.playlist_frame, bg=BG_SIDEBAR)
            row.pack(fill="x", pady=2)
            tk.Label(row, text="●", font=(UI_FONT, 9), bg=BG_SIDEBAR, fg=c1).pack(side="left", padx=(10, 8))
            lbl = tk.Label(row, text=pl, font=(UI_FONT, 11), bg=BG_SIDEBAR, fg=TEXT_SUB, anchor="w", cursor="hand2", pady=5)
            lbl.pack(side="left", fill="x", expand=True)
            lbl.bind("<Button-1>", lambda e, name=pl: self.change_page(name))
            lbl.bind("<Enter>", lambda e, l=lbl: l.configure(fg=ACCENT_2))
            lbl.bind("<Leave>", lambda e, l=lbl, name=pl: l.configure(
                fg=TEXT_MAIN if self.current_view == ("playlist", name) else TEXT_SUB))
            lbl.bind("<Button-3>", lambda e, name=pl: self.delete_playlist(name))
            self.sidebar_labels[pl] = lbl

    def show_add_menu(self, event, song_data):
        menu = tk.Menu(self, tearoff=0, bg=BG_CARD, fg=TEXT_MAIN, activebackground=ACCENT, activeforeground="white")
        menu.add_command(label="Go to artist", command=lambda: self.go_to_artist(song_data))
        menu.add_command(label="Start artist radio", command=lambda: self.start_radio(song_data))
        menu.add_command(label="Play next", command=lambda: self.enqueue(song_data, front=True))
        menu.add_command(label="Add to queue", command=lambda: self.enqueue(song_data))
        menu.add_separator()
        menu.add_command(label="Add to Playlist...", state="disabled")
        menu.add_separator()

        for pl_name in self.playlists.keys():
            menu.add_command(label=pl_name, command=lambda n=pl_name: self.add_song_to_playlist(n, song_data))

        try: menu.tk_popup(event.x_root, event.y_root)
        finally: menu.grab_release()

    def add_song_to_playlist(self, playlist_name, song_data):
        if not any(s['search_query'] == song_data['search_query'] for s in self.playlists[playlist_name]):
            self.playlists[playlist_name].append(song_data)
            self.db_data["playlists"] = self.playlists
            save_data(self.db_data)
            self.toast(f"Added to {playlist_name}")
        else:
            self.toast(f"Already in {playlist_name}")

    def save_playlists(self):
        self.db_data["playlists"] = self.playlists
        save_data(self.db_data)

    def create_playlist(self):
        name = (simpledialog.askstring("New playlist", "Playlist name:", parent=self) or "").strip()
        if not name:
            return
        if name in self.playlists:
            self.toast("That playlist already exists")
            return
        self.playlists[name] = []
        self.save_playlists()
        self.refresh_sidebar_playlists()
        self.change_page(name)
        self.toast(f"Created {name}")

    def delete_playlist(self, name):
        if not messagebox.askyesno("Delete playlist", f"Delete '{name}' and its song list?"):
            return
        self.playlists.pop(name, None)
        self.save_playlists()
        self.back_stack = [v for v in self.back_stack if v != ("playlist", name)]
        self.refresh_sidebar_playlists()
        if self.current_view == ("playlist", name):
            self.show_view(("home",), push=False)
        else:
            self.show_view(self.current_view, push=False)

    def remove_song(self, playlist_name, idx, refresh=True):
        songs = self.playlists[playlist_name]
        if self.queue_list is songs:
            if idx == self.selected_idx:
                # keep the current song playing; continue from the same spot afterwards
                self.queue_list = songs[:idx] + songs[idx + 1:]
                self.selected_idx = idx - 1
            elif idx < self.selected_idx:
                self.selected_idx -= 1
            self.history = []
            self.next_idx = None
        title = songs.pop(idx)['title']
        self.save_playlists()
        if refresh:
            self.show_view(("playlist", playlist_name), push=False)
        self.toast(f"Removed {title}")

    def dedupe_playlist(self, name):
        songs = self.playlists[name]
        seen, unique = set(), []
        for s in songs:
            key = (plain_name(s['title']), plain_name(s.get('artist')))
            if key not in seen:
                seen.add(key)
                unique.append(s)
        removed = len(songs) - len(unique)
        if not removed:
            self.toast("No duplicates found")
            return
        if self.queue_list is songs:
            self.queue_list = list(songs)     # the playing song carries on from a copy
        songs[:] = unique
        self.history, self.next_idx = [], None
        self.save_playlists()
        self.show_view(("playlist", name), push=False)
        self.toast(f"Removed {removed} duplicate(s)")

    def copy_playlist(self, songs):
        self.root.clipboard_clear()
        self.root.clipboard_append("\n".join(f"{s['title']} - {s.get('artist', '')}" for s in songs))
        self.toast(f"Copied {len(songs)} songs as text")

    # ------------------------------------------
    # QUEUE / LIKES
    # ------------------------------------------
    def enqueue(self, song, front=False):
        self.user_queue.insert(0 if front else len(self.user_queue), song)
        self.next_idx = None
        self.toast("Playing next" if front else "Added to queue")
        if self.current_view == ("queue",):
            self.show_view(("queue",), push=False)

    def clear_queue(self):
        self.user_queue.clear()
        self.show_view(("queue",), push=False)

    def build_queue_page(self):
        self.page_header("Up next", "Queue", f"{len(self.user_queue)} waiting to play", icon="queue")
        auto = RoundButton(self.dashboard_frame, f"Autoplay: {'on' if self.autoplay else 'off'}",
                           self.toggle_autoplay, fg=ACCENT_2 if self.autoplay else TEXT_SUB, border=BORDER)
        auto.pack(anchor="w", pady=(6, 2))
        tk.Label(self.dashboard_frame, text="When a list ends, keep going with more songs by the same artist (shuffle off).",
                 font=self.font_small, bg=BG_MAIN, fg=TEXT_SUB).pack(anchor="w", pady=(0, 8))
        if not self.user_queue:
            tk.Label(self.dashboard_frame, text="Nothing queued. Press '+' on any song, then 'Play next' or 'Add to queue'.",
                     font=self.font_body, bg=BG_MAIN, fg=TEXT_SUB).pack(anchor="w", pady=10)
            return
        tools = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        tools.pack(anchor="w", pady=(4, 14))
        for text, action in (("Clear queue", self.clear_queue), ("Shuffle queue", self.shuffle_queue),
                             ("Save as playlist", self.save_queue)):
            RoundButton(tools, text, action, fg=ACCENT_2).pack(side="left", padx=(0, 10))
        self.build_rows_batched(self.user_queue, self.search_gen, numbered=True)

    def is_liked(self, song):
        return bool(song) and any(x['search_query'] == song['search_query'] for x in self.playlists.get("Liked Songs", []))

    def update_like_button(self):
        liked = self.is_liked(self.selected_song)
        self.like_btn.configure(text="♥" if liked else "♡", fg=ACCENT_3 if liked else TEXT_SUB)
        try:
            self.panel_like.configure(text="♥" if liked else "♡", fg=ACCENT_3 if liked else TEXT_SUB)
        except (AttributeError, tk.TclError):
            pass

    def like_song(self, song):
        """Like or unlike any song (not just the one that's playing). Returns True if it is liked now."""
        liked = self.playlists.setdefault("Liked Songs", [])
        match = [i for i, x in enumerate(liked) if x['search_query'] == song['search_query']]
        if match:
            self.remove_song("Liked Songs", match[0], refresh=self.current_view == ("playlist", "Liked Songs"))
        else:
            liked.append(song)
            self.save_playlists()
            self.refresh_sidebar_playlists()
            self.toast("Added to Liked Songs")
            if self.current_view == ("playlist", "Liked Songs"):
                self.show_view(self.current_view, push=False)
        self.update_like_button()
        return self.is_liked(song)

    def toggle_like(self):
        song = self.selected_song
        if not song:
            return
        liked = self.playlists.setdefault("Liked Songs", [])
        match = [i for i, x in enumerate(liked) if x['search_query'] == song['search_query']]
        if not match:
            liked.append(song)
            self.save_playlists()
            self.refresh_sidebar_playlists()
            self.toast("Added to Liked Songs")
            self.pop_heart()
            if self.current_view == ("playlist", "Liked Songs"):
                self.show_view(self.current_view, push=False)
        else:
            self.remove_song("Liked Songs", match[0], refresh=self.current_view == ("playlist", "Liked Songs"))
        self.update_like_button()

    # ------------------------------------------
    # NOW PLAYING (spinning vinyl + visualizer)
    # ------------------------------------------
    def build_now_playing(self):
        self.sound_bar()
        height = 560
        c = tk.Canvas(self.dashboard_frame, height=height, bg=BG_MAIN, highlightthickness=0)
        c.pack(fill="x")
        state = {"version": None, "width": 0, "angle": 0, "phase": 0.0, "frames": {}, "disc": None, "disc_item": None, "bars": []}

        def rebuild(w):
            state.update(version=self.art_version, width=w, frames={})
            c.delete("all")
            c.backdrop = ImageTk.PhotoImage(make_backdrop(self.art_bytes, w, height))
            c.create_image(0, 0, anchor="nw", image=c.backdrop)
            state["disc"] = make_vinyl(self.art_bytes, 300)
            state["disc_item"] = c.create_image(w / 2, 180)
            song = self.selected_song
            title = song['title'] if song else "Nothing playing"
            if len(title) > 46:
                title = title[:45] + "…"
            c.create_text(w / 2, 362, text=title, fill="white", font=(UI_FONT, 22, "bold"))
            c.create_text(w / 2, 396, text=song['artist'] if song else "Search for a song to start", fill=TEXT_SUB, font=(UI_FONT, 13))
            count = 48
            step = min(14, (w - 60) / count)
            x0 = w / 2 - count * step / 2
            state["bars"] = [(x0 + i * step, c.create_line(x0 + i * step, 490, x0 + i * step, 489, width=max(3, step - 5),
                              capstyle=tk.ROUND, fill=mix(ACCENT_3, ACCENT_2, i / (count - 1)))) for i in range(count)]
            state["next_item"] = c.create_text(w / 2, 534, fill=TEXT_SUB, font=(UI_FONT, 10))

        def frame():
            if not c.winfo_exists():
                return
            w = c.winfo_width()
            if w > 100:
                if state["version"] != self.art_version or state["width"] != w:
                    rebuild(w)
                    drawn = False
                else:
                    drawn = True
                if self.is_playing:
                    state["angle"] = (state["angle"] + 4) % 360
                    state["phase"] += 0.21
                a = state["angle"]
                if a not in state["frames"]:
                    state["frames"][a] = ImageTk.PhotoImage(state["disc"].rotate(-a, resample=Image.Resampling.BICUBIC))
                c.itemconfig(state["disc_item"], image=state["frames"][a])
                upcoming = None
                if self.user_queue:
                    upcoming = self.user_queue[0]
                elif self.queue_list and self.next_idx is not None and self.next_idx < len(self.queue_list):
                    upcoming = self.queue_list[self.next_idx]
                c.itemconfig(state["next_item"], text=f"Up next: {upcoming['title'][:50]}" if upcoming else "")
                p = state["phase"]
                for i, (x, bar) in enumerate(state["bars"]):
                    level = abs(math.sin(p + i * 0.45) * math.sin(p * 0.6 + i * 0.17)) if self.is_playing else 0
                    c.coords(bar, x, 496 + level * 4, x, 494 - level * 58)
            self.after(33, frame)

        self.after(30, frame)

    # ------------------------------------------
    # SOUND MODES / SPEED / SHARE
    # ------------------------------------------
    SOUND_MODES = {"Normal": None, "Bass boost": "full bass", "Headphones": "headphones",
                   "Pop": "pop", "Rock": "rock", "Dance": "dance", "Classical": "classical"}
    SPEEDS = [1.0, 1.15, 1.25, 0.85]

    def apply_sound(self):
        if not player:
            return
        try:
            wanted, equalizer = self.SOUND_MODES.get(self.sound), None
            if wanted:
                for i in range(vlc.libvlc_audio_equalizer_get_preset_count()):
                    name = vlc.libvlc_audio_equalizer_get_preset_name(i)
                    name = name.decode() if isinstance(name, bytes) else str(name)
                    if name.lower() == wanted:
                        equalizer = vlc.libvlc_audio_equalizer_new_from_preset(i)
                        break
            player.set_equalizer(equalizer)
            player.set_rate(self.speed)
        except Exception as e:
            print(f"Sound mode error: {e}")

    def cycle_sound(self, button):
        names = list(self.SOUND_MODES)
        self.sound = names[(names.index(self.sound) + 1) % len(names)]
        self.db_data["sound"] = self.sound
        save_data(self.db_data)
        self.apply_sound()
        button.configure(text=f"Sound: {self.sound}")

    def cycle_speed(self, button):
        self.speed = self.SPEEDS[(self.SPEEDS.index(self.speed) + 1) % len(self.SPEEDS)]
        self.apply_sound()
        button.configure(text=f"Speed: {self.speed}x")

    def copy_song(self):
        song = self.selected_song
        if not song:
            self.toast("Play a song first")
            return
        link = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(f"{song['title']} {song.get('artist', '')}")
        self.root.clipboard_clear()
        self.root.clipboard_append(f"{song['title']} by {song.get('artist', '')}\n{link}")
        self.toast("Copied. Paste it to a friend")

    # ------------------------------------------
    # A-B LOOP / FORGOTTEN GEMS / DAILY GOAL
    # ------------------------------------------
    ab_loop = None          # (search_query, start_ms, end_ms or None)
    GOALS = (0, 15, 30, 60, 120)

    def toggle_ab_loop(self):
        """First press marks the start, the second the end, the third turns it off."""
        song = self.selected_song
        if not song or not player or not self.current_stream_url:
            self.toast("Play a song first")
            return
        query, now, length = song['search_query'], player.get_time(), player.get_length()
        loop = self.ab_loop if self.ab_loop and self.ab_loop[0] == query else None
        if loop is None:
            self.ab_loop = (query, max(0, now), None)
            self.toast(f"Loop starts at {fmt_ms(now) or '0:00'}. Press B again at the end")
        elif loop[2] is None:
            end = min(now, length - 1500) if length > 0 else now
            if end - loop[1] < 2000:
                self.toast("Make the loop at least 2 seconds long")
                return
            self.ab_loop = (query, loop[1], end)
            player.set_time(int(loop[1]))
            self.toast("Looping this part. Press B to stop")
            self.run_ab_loop(self.ab_loop)
        else:
            self.ab_loop = None
            self.toast("Loop off")

    def run_ab_loop(self, loop):
        song = self.selected_song
        if self.ab_loop is not loop:
            return
        if not song or song['search_query'] != loop[0]:
            self.ab_loop = None          # another song started
            return
        if self.is_playing and player and player.get_time() >= loop[2]:
            player.set_time(int(loop[1]))
        self.after(150, lambda: self.run_ab_loop(loop))

    def forgotten_gems(self):
        """Saved songs you have played the least."""
        saved = {x['search_query']: x for songs in self.playlists.values() for x in songs}
        if not saved:
            self.toast("Save some songs to a playlist first")
            return
        stats = self.db_data.get("stats", {})
        pool = list(saved.values())
        random.shuffle(pool)             # so equal play counts come out in a different order
        pool.sort(key=lambda x: stats.get(x['search_query'], {}).get('count', 0))
        songs = pool[:25]
        self.play_song_instant(songs[0], 0, songs)
        self.toast(f"Forgotten gems: {len(songs)} songs")

    def cycle_goal(self):
        goal = self.db_data.get("goal", 0)
        nxt = self.GOALS[(self.GOALS.index(goal) + 1) % len(self.GOALS)] if goal in self.GOALS else 0
        self.db_data["goal"] = nxt
        save_data(self.db_data)
        self.show_view(("settings",), push=False)

    def sound_bar(self):
        bar = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        bar.pack(anchor="w", pady=(0, 12))
        sound = RoundButton(bar, f"Sound: {self.sound}", border=BORDER)
        speed = RoundButton(bar, f"Speed: {self.speed}x", border=BORDER)
        sound.bind("<Button-1>", lambda e: self.cycle_sound(sound))
        speed.bind("<Button-1>", lambda e: self.cycle_speed(speed))
        sound.pack(side="left", padx=(0, 10))
        speed.pack(side="left", padx=(0, 10))
        RoundButton(bar, "Share song", self.copy_song, border=BORDER).pack(side="left", padx=(0, 10))
        RoundButton(bar, "Save card", self.save_card, border=BORDER).pack(side="left", padx=(0, 10))
        RoundButton(bar, "Lyrics", lambda: self.show_view(("lyrics",)), border=BORDER).pack(side="left", padx=(0, 10))
        RoundButton(bar, "Float lyrics", self.toggle_float_lyrics, border=BORDER).pack(side="left")
        RoundButton(self.dashboard_frame, "A-B loop  (B)", self.toggle_ab_loop, border=BORDER).pack(anchor="w", pady=(0, 12))

    # ------------------------------------------
    # MEDIA KEYS / ON REPEAT / SEARCH HISTORY / PLAYLIST TOOLS
    # ------------------------------------------
    def poll_media_keys(self):
        """Keyboard play/pause, next and previous keys, even when Kura isn't focused (Windows)."""
        if not IS_WIN:
            return
        try:
            import ctypes
            for code, action in ((0xB3, self.toggle_play), (0xB0, self.play_next), (0xB1, self.play_previous)):
                if ctypes.windll.user32.GetAsyncKeyState(code) & 0x8000:
                    if code not in self.media_down:
                        self.media_down.add(code)
                        action()
                else:
                    self.media_down.discard(code)
        except Exception as e:
            print(f"Media key error: {e}")
        self.after(60, self.poll_media_keys)

    def play_on_repeat(self):
        ranked = sorted(self.db_data.get("stats", {}).values(), key=lambda i: -i['count'])
        songs = [i['song'] for i in ranked[:25]]
        if not songs:
            self.toast("Play some songs first, then your favourites show up here")
            return
        self.play_song_instant(songs[0], 0, songs)
        self.toast(f"On repeat: your top {len(songs)}")

    def remember_search(self):
        view = self.current_view
        if view and view[0] == "search":
            old = [q for q in self.db_data.get("searches", []) if q.lower() != view[1].lower()]
            self.db_data["searches"] = [view[1]] + old[:5]

    def clear_searches(self):
        self.db_data["searches"] = []
        save_data(self.db_data)
        self.show_view(("home",), push=False)

    def shuffle_play(self, songs):
        if not songs:
            return
        if not self.shuffle:
            self.toggle_shuffle()
        idx = random.randrange(len(songs))
        self.play_song_instant(songs[idx], idx, songs)

    def rename_playlist(self, old):
        new = (simpledialog.askstring("Rename playlist", "New name:", initialvalue=old, parent=self) or "").strip()
        if not new or new == old:
            return
        if new in self.playlists:
            self.toast("That playlist already exists")
            return
        items = [(new if k == old else k, v) for k, v in self.playlists.items()]
        self.playlists.clear()
        self.playlists.update(items)
        self.save_playlists()
        self.back_stack = [("playlist", new) if v == ("playlist", old) else v for v in self.back_stack]
        self.refresh_sidebar_playlists()
        self.show_view(("playlist", new), push=False)

    def playlist_tools(self, name, songs):
        bar = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        bar.pack(fill="x", pady=(0, 14))
        self.make_play_button(bar, lambda: self.play_song_instant(songs[0], 0, songs), size=52).pack(side="left", padx=(0, 14))
        RoundButton(bar, "Shuffle play", lambda: self.shuffle_play(songs)).pack(side="left", padx=(0, 10))
        if name != "Liked Songs":
            RoundButton(bar, "Rename", lambda: self.rename_playlist(name)).pack(side="left", padx=(0, 10))
        RoundButton(bar, "Copy list", lambda: self.copy_playlist(songs)).pack(side="left", padx=(0, 10))
        RoundButton(bar, "Remove duplicates", lambda: self.dedupe_playlist(name)).pack(side="left", padx=(0, 10))
        box = RoundedFrame(bar, BG_INPUT, BG_MAIN, radius=20, border=BORDER, padx=16, pady=9)
        box.pack(side="right")
        SleekIcon(box, "search", size=18, fg=ACCENT_2, bg=BG_INPUT).pack(side="left")
        entry = tk.Entry(box, font=self.font_body, bg=BG_INPUT, fg=TEXT_MAIN, insertbackground="white", relief="flat", width=24)
        entry.pack(side="left", padx=(8, 0))
        tk.Label(bar, text="Find in playlist", font=(UI_FONT, 9), bg=BG_MAIN, fg=TEXT_SUB).pack(side="right", padx=8)
        extra = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        extra.pack(fill="x", pady=(0, 14))
        RoundButton(extra, "Queue all", lambda: self.queue_all(songs), border=BORDER).pack(side="left", padx=(0, 10))
        sort_btn = RoundButton(extra, "Sort", border=BORDER)
        sort_btn.bind("<Button-1>", lambda e: self.show_sort_menu(sort_btn, name))
        sort_btn.pack(side="left", padx=(0, 10))
        RoundButton(extra, "Export CSV", lambda: self.export_csv(name, songs), border=BORDER).pack(side="left", padx=(0, 10))
        RoundButton(extra, "Share", lambda: self.share_playlist(name, songs), fill=ACCENT, hover=ACCENT_HOVER,
                    fg="#141414").pack(side="left")
        state = {"timer": None, "run": 0}

        def apply():
            state["timer"] = None
            if not entry.winfo_exists():
                return
            text = str(entry.get()).strip().lower()
            for widgets, _, _ in list(self.song_rows.values()):
                widgets[0].destroy()
            self.song_rows.clear()
            matches = [i for i, x in enumerate(songs) if text in f"{x['title']} {x.get('artist', '')}".lower()]
            state["run"] += 1
            self.build_playlist_rows(songs, matches, self.search_gen, state, state["run"])

        def typed(e):
            if state["timer"]:
                self.after_cancel(state["timer"])
            state["timer"] = self.after(250, apply)

        entry.bind("<KeyRelease>", typed)
        self.build_playlist_rows(songs, list(range(len(songs))), self.search_gen, state, 0)

    def build_playlist_rows(self, songs, indexes, gen, state, run, start=0):
        if gen != self.search_gen or run != state["run"]:
            return
        for i in indexes[start:start + ROWS_PER_BATCH]:
            self.create_song_row(i, songs[i], songs)
        if start + ROWS_PER_BATCH < len(indexes):
            self.after(8, lambda: self.build_playlist_rows(songs, indexes, gen, state, run, start + ROWS_PER_BATCH))

    # ------------------------------------------
    # RADIO / MIX / FOCUS / SESSION / EFFECTS
    # ------------------------------------------
    def play_my_mix(self):
        pool = {}
        saved = [x for songs in self.playlists.values() for x in songs]
        played = [i['song'] for i in self.db_data.get("stats", {}).values()]
        for song in saved + played:
            pool[song['search_query']] = song
        if not pool:
            self.toast("Play or save a few songs first, then your mix is ready")
            return
        mix_list = random.sample(list(pool.values()), min(30, len(pool)))
        self.play_song_instant(mix_list[0], 0, mix_list)
        self.toast(f"Your mix: {len(mix_list)} songs")

    def start_radio(self, song):
        self.radio_request += 1
        request = self.radio_request
        self.toast(f"Tuning {song['artist']} radio…")
        def work():
            try:
                term = urllib.parse.quote(song['artist'])
                data = itunes_json(f"https://itunes.apple.com/search?term={term}&entity=song&limit=50")
                found = {}
                for t in data.get('results', []):
                    other = track_to_song(t)
                    if other['title'].lower() != song['title'].lower():
                        found.setdefault(other['title'].lower(), other)
                others = random.sample(list(found.values()), min(25, len(found)))
            except Exception as e:
                print(f"Radio failed: {e}")
                others = []
            def start():
                if request != self.radio_request:
                    return
                if not others:
                    self.toast("Couldn't start radio for this song")
                    return
                station = [song] + others
                self.play_song_instant(song, 0, station)
                self.toast(f"{song['artist']} radio: {len(station)} songs")
            self.ui(start)
        IMG_POOL.submit(work)

    def toggle_focus(self):
        """Full screen with the sidebar and search bar hidden."""
        self.focus_mode = not self.focus_mode
        if self.focus_mode:
            self.sidebar.grid_remove()
            self.grid_columnconfigure(0, minsize=0)
            self.top_bar.pack_forget()
            self.title_strip.grid_remove()
            self.grip.place_forget()
            if self.current_view not in (("lyrics",), ("nowplaying",)):
                self.show_view(("lyrics",))
        else:
            self.sidebar.grid()
            self.grid_columnconfigure(0, minsize=260)
            self.top_bar.pack(fill="x", pady=(0, 20), before=self.dashboard_scroll)
        self.set_fullscreen(self.focus_mode)
        if not self.focus_mode:
            self.after(120, self.apply_window_prefs)
        if self.focus_mode:
            self.toast("Focus mode · press Esc to exit")
        self.apply_panel_visibility()

    def escape(self):
        if self.focus_mode:
            self.toggle_focus()
        self.root.focus_set()

    def save_session(self):
        if self.resume_pending:
            position = self.resume_position
        elif self.current_stream_url and player:
            position = max(0, player.get_time())
        else:
            position = 0
        self.db_data["session"] = {"volume": self.current_volume, "shuffle": self.shuffle,
                                   "repeat": self.repeat_mode, "song": self.selected_song, "position": position}
        save_data(self.db_data)

    def restore_session(self, song):
        self.vol_slider.set_value(self.current_volume)
        self.shuffle_btn.configure(fg=ACCENT_2 if self.shuffle else TEXT_SUB)
        self.repeat_btn.configure(text=f"REPEAT {self.repeat_mode.upper()}", fg=TEXT_SUB if self.repeat_mode == "off" else ACCENT_2)
        if not song:
            return
        self.selected_song = song
        self.resume_pending = True
        self.time_lbl.config(text=self.format_time(self.resume_position))
        self.title_label.config(text=ellipsize(song['title'], 30))
        self.artist_label.config(text=song.get('artist', 'Unknown Artist'))
        self.animate_track_change()
        self.update_like_button()
        threading.Thread(target=self.load_thumbnail, args=(song.get('thumb_small') or song.get('thumbnail'), self.play_token), daemon=True).start()

    def fade_in(self, token, step=1, delay=50):
        if token != self.play_token or not player:
            return
        if delay > 50 and token != self.wake_token:     # volume was changed by hand
            return
        if delay <= 50 and not self.pref("fade"):
            step = 16
        player.audio_set_volume(0 if self.is_muted else int(self.current_volume * 100 * step / 16))
        if step < 16:
            self.after(delay, lambda: self.fade_in(token, step + 1, delay))

    def pop_heart(self, sizes=(24, 30, 26, 21, 18)):
        if sizes and self.like_btn.winfo_exists():
            self.like_btn.configure(font=(UI_FONT, sizes[0]))
            self.after(55, lambda: self.pop_heart(sizes[1:]))

    # ------------------------------------------
    # NOW PLAYING PANEL (right side)
    # ------------------------------------------
    PANEL_W = 300

    def build_now_panel(self):
        self.panel_on = self.db_data.get("panel", True)
        self.panel_key, self.panel_shown = None, None
        p = RoundedFrame(self, BG_SIDEBAR, BG_APP, radius=22, padx=18, pady=18, width=self.PANEL_W)
        p.pack_propagate(False)
        self.now_panel = p

        head = tk.Frame(p, bg=BG_SIDEBAR)
        head.pack(fill="x", pady=(0, 12))
        tk.Label(head, text="NOW PLAYING", font=(UI_FONT, 9, "bold"), bg=BG_SIDEBAR, fg=TEXT_SUB).pack(side="left")
        close = tk.Label(head, text="✕", font=(UI_FONT, 10), bg=BG_SIDEBAR, fg=TEXT_SUB, cursor="hand2")
        close.pack(side="right")
        close.bind("<Button-1>", lambda e: self.toggle_panel())

        self.panel_art = tk.Label(p, bg=BG_SIDEBAR, bd=0, cursor="hand2")
        self.panel_art.pack()
        self.panel_art.bind("<Button-1>", lambda e: self.show_view(("nowplaying",)))

        row = tk.Frame(p, bg=BG_SIDEBAR)
        row.pack(fill="x", pady=(14, 0))
        self.panel_like = tk.Label(row, text="♡", font=(UI_FONT, 18), bg=BG_SIDEBAR, fg=TEXT_SUB, cursor="hand2")
        self.panel_like.pack(side="right")
        self.panel_like.bind("<Button-1>", lambda e: self.toggle_like())
        info = tk.Frame(row, bg=BG_SIDEBAR)
        info.pack(side="left", fill="x", expand=True)
        self.panel_title = tk.Label(info, text="Nothing playing", font=(UI_FONT, 14, "bold"), bg=BG_SIDEBAR,
                                    fg=TEXT_MAIN, wraplength=210, justify="left", anchor="w")
        self.panel_title.pack(anchor="w")
        self.panel_artist = tk.Label(info, text="", font=(UI_FONT, 10), bg=BG_SIDEBAR, fg=TEXT_SUB,
                                     cursor="hand2", anchor="w")
        self.panel_artist.pack(anchor="w", pady=(2, 0))
        self.panel_artist.bind("<Button-1>", lambda e: self.open_current_artist())

        self.panel_lyric = tk.Label(p, text="", font=(UI_FONT, 11, "bold"), bg=BG_SIDEBAR, fg=ACCENT_2,
                                    wraplength=self.PANEL_W - 40, justify="left", anchor="nw", height=3)
        self.panel_lyric.pack(fill="x", pady=(14, 0))

        tk.Label(p, text="UP NEXT", font=(UI_FONT, 9, "bold"), bg=BG_SIDEBAR, fg=TEXT_SUB).pack(anchor="w", pady=(10, 6))
        self.panel_next = []
        for _ in range(3):
            lbl = tk.Label(p, text="", font=(UI_FONT, 10), bg=BG_SIDEBAR, fg=TEXT_MAIN, justify="left", anchor="w")
            lbl.pack(fill="x", pady=3)
            self.panel_next.append(lbl)

        self.panel_gen = getattr(self, "panel_gen", 0) + 1     # a theme change rebuilds the UI; stop the old loop
        self.apply_panel_visibility()
        self.refresh_now_panel(self.panel_gen)

    def toggle_panel(self):
        self.panel_on = not self.panel_on
        self.db_data["panel"] = self.panel_on
        save_data(self.db_data)
        self.apply_panel_visibility()

    def apply_panel_visibility(self):
        """Shown only when switched on, not in focus mode, and the window is wide enough."""
        show = bool(self.panel_on and not self.focus_mode and self.root.winfo_width() >= 1250)
        if show != self.panel_shown:
            self.panel_shown = show
            if show:
                self.now_panel.grid(row=1, column=2, sticky="nsew", padx=(0, 8), pady=(4, 8))
            else:
                self.now_panel.grid_remove()

    def upcoming_songs(self, n=3):
        out = list(self.user_queue[:n])
        q = self.queue_list
        if q and self.selected_idx >= 0:
            if self.shuffle:
                if self.next_idx is not None and self.next_idx < len(q):
                    out.append(q[self.next_idx])
            else:
                for k in range(1, len(q)):
                    if len(out) >= n:
                        break
                    out.append(q[(self.selected_idx + k) % len(q)])
        return out[:n]

    def refresh_now_panel(self, gen):
        if gen != self.panel_gen:
            return
        try:
            self.apply_panel_visibility()
            if self.panel_shown:
                song = self.selected_song
                size = max(150, min(self.PANEL_W - 36, self.root.winfo_height() - 560))
                key = (song['search_query'] if song else None, self.art_version, size)
                if key != self.panel_key:
                    self.panel_key = key
                    self.panel_title.config(text=ellipsize(song['title'], 60) if song else "Nothing playing")
                    self.panel_artist.config(text=song.get('artist', '') if song else "Search for a song to start")
                    pil = make_rounded_pil(self.art_bytes, (size, size), 16) if self.art_bytes else None
                    if pil is None:
                        pil = cover_art(song['title'] if song else "Kura", size, 16)
                    photo = ImageTk.PhotoImage(pil)
                    self.panel_art.config(image=photo)
                    self.panel_art.image = photo
                lyric = self.current_lyric()
                if self.panel_lyric.cget("text") != lyric:
                    self.panel_lyric.config(text=lyric)
                upcoming = self.upcoming_songs()
                for i, lbl in enumerate(self.panel_next):
                    text = ""
                    if i < len(upcoming):
                        s = upcoming[i]
                        text = f"{ellipsize(s['title'], 34)}\n{ellipsize(s.get('artist', ''), 38)}"
                    if lbl.cget("text") != text:
                        lbl.config(text=text)
        except tk.TclError:
            pass
        self.after(400, lambda: self.refresh_now_panel(gen))

    # ------------------------------------------
    # TIME OF DAY
    # ------------------------------------------
    def play_for_now(self):
        h = time.localtime().tm_hour
        if h < 6:
            name, term = "Late night", "late night chill"
        elif h < 12:
            name, term = "Morning", "morning acoustic"
        elif h < 18:
            name, term = "Afternoon", "feel good hits"
        elif h < 22:
            name, term = "Evening", "evening chill"
        else:
            name, term = "Night drive", "night drive"
        self.play_mood(name, term)

    # ------------------------------------------
    # LIVE LYRICS
    # ------------------------------------------
    def request_lyrics(self, song):
        key = song['search_query']
        def work():
            try:
                LYRICS_CACHE[key] = fetch_lyrics(song)
            except Exception as e:
                print(f"Lyrics failed: {e}")
                LYRICS_CACHE[key] = "error"
        IMG_POOL.submit(work)

    def build_lyrics_page(self):
        c = tk.Canvas(self.dashboard_frame, height=560, bg=BG_MAIN, highlightthickness=0)
        c.pack(fill="x")
        soft = mix(TEXT_SUB, "#ffffff", 0.4)
        track_col = mix(BG_APP, "#ffffff", 0.3)
        st = {"scene": None, "asked": None, "offset": 0, "scroll": None, "plain_scroll": 0, "plain_target": 0,
              "raw": -1, "base": 0, "wall": 0.0, "tick": 0, "lines": [], "g": None, "drag": None,
              "art_frames": [], "art_i": 0, "playing": None, "tl": None, "tr": None}

        def song_time():
            """VLC only reports time a few times a second, so fill in the gaps for smooth motion."""
            if not (player and self.current_stream_url):
                return 0
            raw, now = player.get_time(), time.monotonic()
            if raw != st["raw"] or not self.is_playing:
                st.update(raw=raw, base=raw, wall=now)
            extra = min(1000, (now - st["wall"]) * 1000 * self.speed) if self.is_playing else 0
            return st["base"] + extra

        def jump(ms):
            length = player.get_length() if player else 0
            if self.current_stream_url and length > 0:
                pos = max(0, min(length - 1000, ms - st["offset"]))
                player.set_time(int(pos))
                self.progress_slider.set_value(pos / length)
                self.after(500, self.push_presence)

        def button(x, y, text, action, anchor="center"):
            item = c.create_text(x, y, text=text, fill=soft, font=(UI_FONT, 10, "bold"), anchor=anchor)
            c.tag_bind(item, "<Button-1>", lambda e: action())
            c.tag_bind(item, "<Enter>", lambda e: c.itemconfig(item, fill="#ffffff"))
            c.tag_bind(item, "<Leave>", lambda e: c.itemconfig(item, fill=soft))
            return item

        def saved_fix():
            return self.db_data.setdefault("lyrics_fix", {}).setdefault(st["asked"], {})

        def set_offset(ms):
            st["offset"] = int(ms)
            saved_fix()["offset"] = st["offset"]
            save_data(self.db_data)
            c.itemconfig(st["offset_item"], text=f"{-st['offset'] / 1000:+.1f}s")

        def nudge(ms):
            set_offset(st["offset"] + ms)

        def sync_to(ms):
            if self.current_stream_url:
                set_offset(ms - song_time())
                self.toast("Lyrics synced and saved for this song")

        def use_version(data, index):
            version = data["versions"][index]
            data.update(choice=index, synced=version["synced"], plain=version["plain"])

        def next_version(data):
            use_version(data, (data["choice"] + 1) % len(data["versions"]))
            saved_fix().update(id=data["versions"][data["choice"]]["id"], offset=0)
            st["offset"] = 0
            save_data(self.db_data)

        def scroll_plain(d):
            st["plain_target"] = max(0, min(st["plain_max"], st["plain_target"] + d))

        # --- clicking and dragging the little seek / volume bars on the left ---
        def hit(e):
            g = st["g"]
            if not g:
                return None
            if g["ax"] - 8 <= e.x <= g["ax"] + g["art"] + 8 and abs(e.y - g["py"]) <= 10:
                return "seek"
            if g["vx0"] - 10 <= e.x <= g["vx1"] + 10 and abs(e.y - g["vy"]) <= 10:
                return "vol"
            return None

        def drag(e):
            kind, g = st["drag"], st["g"]
            if not kind or not g:
                return
            if kind == "seek":
                frac = max(0.0, min(1.0, (e.x - g["ax"]) / g["art"]))
                if self.current_stream_url and player:
                    self.on_progress_change(frac)
                    self.progress_slider.set_value(frac)
            else:
                frac = max(0.0, min(1.0, (e.x - g["vx0"]) / max(1, g["vx1"] - g["vx0"])))
                self.on_volume_change(frac)
                self.vol_slider.set_value(frac)

        def press(e):
            st["drag"] = hit(e)
            drag(e)

        def release(e):
            st["drag"] = None

        c.bind("<Button-1>", press)
        c.bind("<B1-Motion>", drag)
        c.bind("<ButtonRelease-1>", release)

        def fit(text, fnt, room):
            while len(text) > 1 and fnt.measure(text) > room:
                text = text[:-2] + "…"
            return text

        def build(w, h, song, data):
            c.delete("all")
            st.update(lines=[], scroll=None, message=None, plain=None, art_frames=[], tl=None, tr=None, playing=None, sig=None)

            # soft colour wash from the album art; it is larger than the page so it can drift
            c.backdrop = ImageTk.PhotoImage(lyric_backdrop(self.art_bytes, w, h))
            c.create_image(0, 0, anchor="nw", image=c.backdrop)

            # geometry: album card + player on the left, lyrics on the right
            art = max(200, min(380, int(w * 0.34), h - 270))
            ax = 44
            ay = max(24, (h - (art + 215)) // 2)
            rx = ax + art + 72
            rw = max(240, w - rx - 48)
            py, cy2, vy = ay + art + 98, ay + art + 160, ay + art + 204
            vx0, vx1 = ax + 26, ax + art - 26
            st["g"] = dict(ax=ax, ay=ay, art=art, py=py, vy=vy, vx0=vx0, vx1=vx1, rx=rx, rw=rw)

            # album card with a soft shadow; it shrinks a little while paused
            shadow = Image.new("RGBA", (art + 120, art + 120), (0, 0, 0, 0))
            ImageDraw.Draw(shadow).rounded_rectangle((60, 70, 60 + art, 70 + art), radius=22, fill=(0, 0, 0, 170))
            c.shadow = ImageTk.PhotoImage(shadow.filter(ImageFilter.GaussianBlur(26)))
            c.create_image(ax + art / 2, ay + art / 2, image=c.shadow)
            pil = make_rounded_pil(self.art_bytes, (art, art), 22) if self.art_bytes else None
            if pil is None:
                pil = round_corners(diagonal_gradient(ACCENT, ACCENT_2, art, art), 22)
            st["art_frames"] = [ImageTk.PhotoImage(pil.resize((int(art * s), int(art * s)), Image.Resampling.LANCZOS))
                                for s in (0.86, 0.89, 0.92, 0.95, 0.975, 1.0)]
            st["art_i"] = len(st["art_frames"]) - 1 if self.is_playing else 0
            st["art_item"] = c.create_image(ax + art / 2, ay + art / 2, image=st["art_frames"][st["art_i"]])

            # title and artist
            c.create_text(ax, ay + art + 36, anchor="w", fill="#ffffff", font=(UI_FONT, 15, "bold"),
                          text=fit(song["title"] if song else "Nothing playing", font.Font(font=(UI_FONT, 15, "bold")), art))
            c.create_text(ax, ay + art + 62, anchor="w", fill=soft, font=(UI_FONT, 12),
                          text=fit(song.get("artist", "") if song else "Search for a song to start", font.Font(font=(UI_FONT, 12)), art))

            # seek bar with times
            c.create_line(ax, py, ax + art, py, width=4, capstyle=tk.ROUND, fill=track_col)
            st["pfill"] = c.create_line(ax, py, ax + 1, py, width=4, capstyle=tk.ROUND, fill="#ffffff")
            st["pknob"] = c.create_oval(0, 0, 1, 1, fill="#ffffff", outline="")
            st["tl_item"] = c.create_text(ax, py + 18, anchor="w", text="0:00", fill=soft, font=(UI_FONT, 9))
            st["tr_item"] = c.create_text(ax + art, py + 18, anchor="e", text="0:00", fill=soft, font=(UI_FONT, 9))

            # previous / play-pause / next
            mid = ax + art / 2
            for dx, name, size, action in ((-64, "prev", 24, self.play_previous), (0, "pause", 34, self.toggle_play),
                                           (64, "next", 24, self.play_next)):
                item = c.create_image(mid + dx, cy2, image=icon_photo(name, size, "#ffffff"))
                c.tag_bind(item, "<Button-1>", lambda e, f=action: self.after(10, f))
                c.tag_bind(item, "<Enter>", lambda e: c.configure(cursor="hand2"))
                c.tag_bind(item, "<Leave>", lambda e: c.configure(cursor=""))
                if name == "pause":
                    st["play_item"] = item

            # volume
            c.create_image(ax + 8, vy, image=icon_photo("mute", 14, soft))
            c.create_image(ax + art - 8, vy, image=icon_photo("volume", 14, soft))
            c.create_line(vx0, vy, vx1, vy, width=4, capstyle=tk.ROUND, fill=track_col)
            st["vfill"] = c.create_line(vx0, vy, vx0 + 1, vy, width=4, capstyle=tk.ROUND, fill="#ffffff")
            st["vknob"] = c.create_oval(0, 0, 1, 1, fill="#ffffff", outline="")

            # lyrics on the right
            synced = isinstance(data, dict) and data["synced"]
            size = 30 if rw >= 560 else 26
            if synced:
                y = 0
                for ms, text in data["synced"]:
                    item = c.create_text(rx, -500, text=text, anchor="w", justify="left", width=rw,
                                         font=(UI_FONT, size, "bold"), fill=mix(BG_APP, "#ffffff", 0.4))
                    box = c.bbox(item)
                    height = box[3] - box[1]
                    line = {"ms": ms, "item": item, "y": y + height / 2, "h": height, "glow": 0.0, "look": None, "hover": False}
                    st["lines"].append(line)
                    c.itemconfig(item, state="hidden")
                    c.tag_bind(item, "<Button-1>", lambda e, t=ms: jump(t))
                    c.tag_bind(item, "<Button-3>", lambda e, t=ms: sync_to(t))
                    c.tag_bind(item, "<Enter>", lambda e, l=line: (l.update(hover=True), c.configure(cursor="hand2")))
                    c.tag_bind(item, "<Leave>", lambda e, l=line: (l.update(hover=False), c.configure(cursor="")))
                    y += height + 26
            elif isinstance(data, dict) and data["plain"]:
                st["plain"] = c.create_text(rx, 60, anchor="nw", text=data["plain"], fill=mix(BG_APP, "#ffffff", 0.85),
                                            font=(UI_FONT, 18, "bold"), justify="left", width=rw)
                st["plain_max"] = max(0, c.bbox(st["plain"])[3] - h + 70)
                st["plain_scroll"] = st["plain_target"] = 0
            else:
                st["message"] = c.create_text(rx + rw / 2, h / 2, fill="#ffffff", font=(UI_FONT, 16, "bold"),
                                              width=rw, justify="center")

            # small controls
            button(w - 44, 26, "Focus", lambda: self.after(10, self.toggle_focus), anchor="e")
            if isinstance(data, dict) and len(data.get("versions", [])) > 1:
                button(w - 130, 26, f"Other version ({data['choice'] + 1}/{len(data['versions'])})",
                       lambda: next_version(data), anchor="e")
            if synced:
                button(w - 44, h - 26, "later +", lambda: nudge(-500), anchor="e")
                st["offset_item"] = c.create_text(w - 112, h - 26, text=f"{-st['offset'] / 1000:+.1f}s", fill="#ffffff",
                                                  font=(UI_FONT, 10))
                button(w - 142, h - 26, "Earlier", lambda: nudge(500), anchor="e")
                button(w - 230, h - 26, "reset", lambda: set_offset(0), anchor="e")
                if rw >= 520:
                    c.create_text(rx, h - 26, anchor="w", fill=soft, font=(UI_FONT, 9),
                                  text="Out of sync? Right-click the line you're hearing.")
            elif st["plain"]:
                button(w - 140, h - 26, "Up", lambda: scroll_plain(-160), anchor="e")
                button(w - 60, h - 26, "Down", lambda: scroll_plain(160), anchor="e")

            # round the four corners to match the rest of the app
            c.corners = [ImageTk.PhotoImage(t) for t in corner_tiles(12, BG_MAIN)]
            for photo, (x, y, anchor) in zip(c.corners, ((0, 0, "nw"), (w, 0, "ne"), (0, h, "sw"), (w, h, "se"))):
                c.create_image(x, y, anchor=anchor, image=photo)

        def animate(w, h, song, data):
            st["tick"] += 1
            g = st["g"]

            # the album card breathes: smaller while paused
            frames = st["art_frames"]
            if frames:
                goal = len(frames) - 1 if self.is_playing else 0
                if st["art_i"] != goal and st["tick"] % 2 == 0:
                    st["art_i"] += 1 if goal > st["art_i"] else -1
                    c.itemconfig(st["art_item"], image=frames[st["art_i"]])

            # player widgets on the left
            if g:
                if st["playing"] != self.is_playing:
                    st["playing"] = self.is_playing
                    c.itemconfig(st["play_item"], image=icon_photo("pause" if self.is_playing else "play", 34, "#ffffff"))
                frac = self.progress_slider.value
                c.coords(st["pfill"], g["ax"], g["py"], g["ax"] + max(0.5, g["art"] * frac), g["py"])
                c.coords(st["pknob"], g["ax"] + g["art"] * frac - 5, g["py"] - 5, g["ax"] + g["art"] * frac + 5, g["py"] + 5)
                left, right = self.progress_slider.texts["left"], self.progress_slider.texts["right"]
                if left != st["tl"]:
                    st["tl"] = left
                    c.itemconfig(st["tl_item"], text=left)
                if right != st["tr"]:
                    st["tr"] = right
                    c.itemconfig(st["tr_item"], text=right)
                vol = 0.0 if self.is_muted else self.current_volume
                vx = g["vx0"] + (g["vx1"] - g["vx0"]) * vol
                c.coords(st["vfill"], g["vx0"], g["vy"], max(g["vx0"] + 0.5, vx), g["vy"])
                c.coords(st["vknob"], vx - 5, g["vy"] - 5, vx + 5, g["vy"] + 5)

            if st["message"] is not None:
                if not song:
                    text = "Play a song to see its lyrics."
                elif data == "loading":
                    text = "Finding lyrics" + "." * (st["tick"] // 12 % 4)
                elif data == "error":
                    text = "Couldn't reach the lyrics service. Open Lyrics again to retry."
                else:
                    text = "No lyrics found for this song."
                c.itemconfig(st["message"], text=text)
            elif st["plain"] is not None:
                st["plain_scroll"] += (st["plain_target"] - st["plain_scroll"]) * 0.16
                c.coords(st["plain"], g["rx"], 60 - st["plain_scroll"])
            elif st["lines"]:
                t = song_time() + st["offset"]
                lines = st["lines"]
                current = sum(1 for line in lines if line["ms"] <= t) - 1
                top = h * 0.36                                   # the line being sung sits in the upper third
                target = lines[max(0, current)]["y"]
                st["scroll"] = target - 60 if st["scroll"] is None else st["scroll"] + (target - st["scroll"]) * 0.12
                moving = abs(target - st["scroll"]) > 0.5
                for i, line in enumerate(lines):
                    goal = 1.0 if i == current else 0.0
                    line["glow"] += (goal - line["glow"]) * 0.16
                    if abs(goal - line["glow"]) > 0.01:
                        moving = True
                sig = (current, next((i for i, l in enumerate(lines) if l["hover"]), -1))
                if not moving and sig == st.get("sig"):
                    return                                   # nothing changed: do no drawing at all
                st["sig"] = sig
                for i, line in enumerate(lines):
                    y = top + line["y"] - st["scroll"]
                    half = line["h"] / 2
                    if y + half < 16 or y - half > h - 16:
                        if line["look"] != "hidden":
                            c.itemconfig(line["item"], state="hidden")
                            line["look"] = "hidden"
                        continue
                    glow = max(line["glow"], 0.45 if line["hover"] else 0.0)
                    dist = abs(i - current) if current >= 0 else i + 1
                    base = 0.42 - min(0.18, 0.05 * max(0, dist - 1))        # how white a resting line is
                    amount = base + (1 - base) * glow
                    edge = max(0.0, min(1.0, (y - 20) / 80, (h - 20 - y) / 80))   # fade out at top and bottom
                    colour = mix(BG_APP, "#ffffff", amount * (0.25 + 0.75 * edge))
                    c.coords(line["item"], g["rx"], y)
                    if colour != line["look"]:
                        c.itemconfig(line["item"], state="normal", fill=colour)
                        line["look"] = colour

        def frame():
            if not c.winfo_exists():
                return
            started = time.monotonic()
            w = c.winfo_width()
            if w > 100:
                h = max(480, self.dashboard_scroll.canvas.winfo_height() - 4)
                song = self.selected_song
                key = song['search_query'] if song else None
                if key != st["asked"]:
                    fix = self.db_data.get("lyrics_fix", {}).get(key, {})
                    st.update(asked=key, offset=fix.get("offset", 0), raw=-1)
                    if song and LYRICS_CACHE.get(key, "error") == "error":
                        LYRICS_CACHE.pop(key, None)
                        self.request_lyrics(song)
                data = LYRICS_CACHE.get(key, "loading") if key else None
                length = player.get_length() if player and self.current_stream_url else 0
                if isinstance(data, dict) and data.get("versions"):
                    wanted = self.db_data.get("lyrics_fix", {}).get(key, {}).get("id")
                    if wanted is not None and not data.get("restored"):
                        data["restored"] = True
                        for i, v in enumerate(data["versions"]):
                            if v["id"] == wanted:
                                use_version(data, i)
                    elif wanted is None and length > 0 and not data.get("measured"):
                        # now that the real audio length is known, re-pick the closest version
                        data["measured"] = True
                        data["versions"] = rank_lyrics(data["versions"], length / 1000)
                        use_version(data, 0)
                        st["scene"] = None
                kind = ("ready", data.get("choice")) if isinstance(data, dict) else data
                scene = (key, kind, w, h, self.art_version)
                if scene != st["scene"]:
                    st["scene"] = scene
                    c.configure(height=h)
                    build(w, h, song, data)
                animate(w, h, song, data)
            spent = int((time.monotonic() - started) * 1000)
            self.after(max(10, 33 - spent), frame)

        self.after(30, frame)

    # ------------------------------------------
    # STATS
    # ------------------------------------------
    def build_stats_page(self):
        stats = self.db_data.get("stats", {})
        self.page_header("Your listening", "Your Stats", "What you have been playing", colour=ACCENT_3, icon="stats")
        if not stats:
            tk.Label(self.dashboard_frame, text="Play some music and your top songs and artists will show up here.",
                     font=self.font_body, bg=BG_MAIN, fg=TEXT_SUB).pack(anchor="w", pady=10)
            return
        artists = {}
        for item in stats.values():
            name = item['song'].get('artist', 'Unknown Artist')
            artists[name] = artists.get(name, 0) + item['count']
        tiles = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        tiles.pack(anchor="w", pady=(14, 0))
        for value, label, color in ((sum(i['count'] for i in stats.values()), "plays", ACCENT_2),
                                    (len(stats), "different songs", ACCENT_HOVER), (len(artists), "artists", ACCENT_3)):
            tile = RoundedFrame(tiles, BG_CARD, BG_MAIN, radius=20, border=BORDER, padx=28, pady=16)
            tile.pack(side="left", padx=(0, 14))
            tk.Label(tile, text=str(value), font=(UI_FONT, 30, "bold"), bg=BG_CARD, fg=color).pack(anchor="w")
            tk.Label(tile, text=label, font=(UI_FONT, 10), bg=BG_CARD, fg=TEXT_SUB).pack(anchor="w")

        days = self.db_data.get("listen", {})
        self.section_label("Last 7 days")
        week = [datetime.date.today() - datetime.timedelta(days=n) for n in range(6, -1, -1)]
        mins = [days.get(d.isoformat(), 0) / 60 for d in week]
        graph = tk.Canvas(self.dashboard_frame, width=560, height=170, bg=BG_MAIN, highlightthickness=0)
        graph.pack(anchor="w")
        for i, (d, m) in enumerate(zip(week, mins)):
            x = 30 + i * 76
            top = 130 - 95 * m / max(max(mins), 1)
            graph.create_line(x, 130, x, top, width=26, capstyle=tk.ROUND, fill=mix(ACCENT, ACCENT_2, i / 6))
            graph.create_text(x, top - 24, text=f"{int(m)}m", fill=TEXT_MAIN, font=(UI_FONT, 9, "bold"))
            graph.create_text(x, 158, text=d.strftime("%a"), fill=TEXT_SUB, font=(UI_FONT, 9))
        tk.Label(self.dashboard_frame, text=f"Current streak: {listening_streak(days)} day(s)", font=self.font_body,
                 bg=BG_MAIN, fg=TEXT_SUB).pack(anchor="w")

        self.build_heatmap(days)

        self.section_label("Top artists")
        top = sorted(artists.items(), key=lambda kv: -kv[1])[:5]
        chart = tk.Canvas(self.dashboard_frame, height=len(top) * 38, bg=BG_MAIN, highlightthickness=0)
        chart.pack(fill="x")
        for i, (name, n) in enumerate(top):
            y = i * 38 + 18
            end = 210 + 420 * n / top[0][1]
            chart.create_text(0, y, text=ellipsize(name, 22), anchor="w", fill=TEXT_MAIN, font=(UI_FONT, 11))
            chart.create_line(210, y, end, y, width=14, capstyle=tk.ROUND, fill=mix(ACCENT, ACCENT_2, i / 4))
            chart.create_text(end + 22, y, text=str(n), anchor="w", fill=TEXT_SUB, font=(UI_FONT, 10, "bold"))

        self.build_badges(stats)

        self.section_label("Most played")
        best = [i['song'] for i in sorted(stats.values(), key=lambda i: -i['count'])[:10]]
        self.build_rows_batched(best, self.search_gen, numbered=True)

    def build_heatmap(self, days):
        self.section_label("Listening calendar")
        weeks, cell, gap = 20, 16, 4
        today = datetime.date.today()
        start = today - datetime.timedelta(days=today.weekday() + 7 * (weeks - 1))
        c = tk.Canvas(self.dashboard_frame, width=weeks * (cell + gap) + 40, height=7 * (cell + gap) + 4,
                      bg=BG_MAIN, highlightthickness=0)
        c.pack(anchor="w")
        info = tk.Label(self.dashboard_frame, text="Hover a square", font=self.font_small, bg=BG_MAIN, fg=TEXT_SUB)
        info.pack(anchor="w", pady=(4, 0))
        best = max([v for v in days.values()] + [60])
        for w in range(weeks):
            for d in range(7):
                day = start + datetime.timedelta(days=w * 7 + d)
                if day > today:
                    continue
                secs = days.get(day.isoformat(), 0)
                color = mix(BG_CARD, ACCENT_2, 0.25 + 0.75 * min(1.0, secs / best)) if secs >= 60 else BG_CARD
                x, y = 34 + w * (cell + gap), d * (cell + gap) + 2
                box = c.create_rectangle(x, y, x + cell, y + cell, fill=color, outline="")
                c.tag_bind(box, "<Enter>", lambda e, dd=day, s=secs: info.configure(text=f"{dd:%a %d %b}: {int(s // 60)} min"))
        for d, name in ((0, "Mon"), (2, "Wed"), (4, "Fri")):
            c.create_text(0, d * (cell + gap) + 2 + cell / 2, text=name, anchor="w", fill=TEXT_SUB, font=(UI_FONT, 8))

    def build_badges(self, stats):
        badges = achievements(stats, self.db_data.get("listen", {}), len(self.playlists.get("Liked Songs", [])))
        done = sum(have >= need for _, _, have, need in badges)
        self.section_label(f"Achievements  {done}/{len(badges)}")
        grid = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        grid.pack(anchor="w")
        for i, (name, what, have, need) in enumerate(badges):
            got = have >= need
            tile = RoundedFrame(grid, BG_CARD, BG_MAIN, radius=18, border=ACCENT if got else BORDER, padx=18, pady=12)
            tile.grid(row=i // 4, column=i % 4, sticky="nsew", padx=(0, 12), pady=(0, 12))
            tk.Label(tile, text=f"{'★' if got else '☆'}  {name}", font=(UI_FONT, 12, "bold"), bg=BG_CARD,
                     fg=ACCENT_2 if got else TEXT_MAIN).pack(anchor="w")
            tk.Label(tile, text=what, font=(UI_FONT, 9), bg=BG_CARD, fg=TEXT_SUB).pack(anchor="w")
            tk.Label(tile, text="Unlocked" if got else f"{have} / {need}", font=(UI_FONT, 9, "bold"), bg=BG_CARD,
                     fg=ACCENT_3 if got else TEXT_SUB).pack(anchor="w")

    # ------------------------------------------
    # TOP CHARTS / SONG CARD
    # ------------------------------------------
    def build_charts_page(self, country, gen):
        self.page_header("Trending", "Top Charts", "The most popular songs by country", colour=ACCENT_2, icon="chart")
        bar = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        bar.pack(anchor="w", pady=(4, 14))
        for code, name in CHART_COUNTRIES.items():
            RoundButton(bar, name, lambda c=code: self.show_view(("charts", c), push=False),
                        fill=ACCENT if code == country else BG_CARD,
                        hover=ACCENT_HOVER if code == country else BG_HOVER).pack(side="left", padx=(0, 8))
        status = tk.Label(self.dashboard_frame, text="Loading chart...", font=self.font_body, bg=BG_MAIN, fg=TEXT_SUB)
        status.pack(anchor="w")

        def show(songs):
            if gen != self.search_gen:
                return
            if not songs:
                status.configure(text="Couldn't load this chart. Check your connection and pick the country again.")
                return
            status.destroy()
            self.make_play_button(self.dashboard_frame, lambda: self.play_song_instant(songs[0], 0, songs)).pack(anchor="w", pady=(0, 10))
            self.build_rows_batched(songs, gen, numbered=True)

        def work():
            try:
                songs = fetch_chart(country)
            except Exception as e:
                print(f"Chart failed: {e}")
                songs = []
            self.ui(lambda: show(songs))
        IMG_POOL.submit(work)

    def current_lyric(self):
        """The line being sung right now, if timed lyrics are loaded."""
        song = self.selected_song
        data = LYRICS_CACHE.get(song["search_query"]) if song else None
        if not (isinstance(data, dict) and data["synced"] and player and self.current_stream_url):
            return ""
        offset = self.db_data.get("lyrics_fix", {}).get(song["search_query"], {}).get("offset", 0)
        now = player.get_time() + offset
        line = ""
        for ms, text in data["synced"]:
            if ms > now:
                break
            line = text
        return "" if line == "♪" else line

    def save_card(self):
        song = self.selected_song
        if not song:
            self.toast("Play a song first")
            return
        try:
            folder = os.path.join(data_dir, "kura_cards")
            os.makedirs(folder, exist_ok=True)
            safe = re.sub(r"[^\w\- ]", "", song["title"]).strip()[:40] or "song"
            path = os.path.join(folder, f"{safe} {time.strftime('%Y%m%d-%H%M%S')}.png")
            make_song_card(song, self.art_bytes, self.current_lyric()).save(path)
            self.toast("Card saved in kura_cards")
            open_path(path)
        except Exception as e:
            print(f"Card error: {e}")
            self.toast("Couldn't save the card")

    # ------------------------------------------
    # AUTOPLAY / IMPORT / RECAP
    # ------------------------------------------
    def toggle_autoplay(self):
        self.autoplay = not self.autoplay
        self.db_data["autoplay"] = self.autoplay
        save_data(self.db_data)
        self.show_view(("queue",), push=False)

    def continue_autoplay(self):
        song, token = self.selected_song, self.play_token
        current = list(self.queue_list)
        heard = {plain_name(s["title"]) for s in current}
        self.update_play_icon("buffering")

        def play(more):
            if token != self.play_token:     # you picked something else meanwhile
                return
            if not more:
                self.update_play_icon("play")
                self.toast("Autoplay couldn't find more songs")
                return
            longer = current + more          # a new list, so saved playlists are never changed
            self.play_song_instant(longer[len(current)], len(current), longer)

        def work():
            found = {}
            try:
                term = urllib.parse.quote(song.get("artist", ""))
                for t in itunes_json(f"https://itunes.apple.com/search?term={term}&entity=song&limit=50").get("results", []):
                    other = track_to_song(t)
                    key = plain_name(other["title"])
                    if key not in heard:
                        found.setdefault(key, other)
            except Exception as e:
                print(f"Autoplay failed: {e}")
            more = random.sample(list(found.values()), min(10, len(found)))
            self.ui(lambda: play(more))
        IMG_POOL.submit(work)

    def add_playlist(self, title, songs):
        """Saves songs as a new playlist, without overwriting one with the same name."""
        name, n = title[:30], 2
        while name in self.playlists:
            name, n = f"{title[:26]} {n}", n + 1
        self.playlists[name] = songs
        self.save_playlists()
        self.refresh_sidebar_playlists()
        self.change_page(name)

    def import_playlist(self):
        url = (simpledialog.askstring("Import playlist", "Paste a Spotify or YouTube playlist link:",
                                      parent=self) or "").strip()
        if not url:
            return
        spotify = spotify_link(url)
        host = urllib.parse.urlparse(url).netloc.lower()
        youtube = (host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")) and "list=" in url
        if not spotify and not youtube:
            self.toast("Paste a full Spotify or YouTube playlist link")
            return
        self.toast("Importing playlist…")

        def done(title, songs):
            if not songs:
                self.toast("Couldn't import. Is the playlist public?")
                return
            self.add_playlist(title, songs)
            if spotify and spotify[0] == "playlist" and len(songs) >= 90:
                messagebox.showinfo("Imported", f"Imported {len(songs)} songs.\n\nSpotify links give 100 songs at most. "
                                    "If some are missing, export the playlist as a CSV file (for example with "
                                    "exportify.net), then use 'Import CSV file' on Home.", parent=self)
            else:
                self.toast(f"Imported {len(songs)} songs")

        def work():
            try:
                title, songs = fetch_spotify_playlist(*spotify) if spotify else fetch_youtube_playlist(url)
            except Exception as e:
                print(f"Import failed: {e}")
                title, songs = "", []
            self.ui(lambda: done(title, songs))
        IMG_POOL.submit(work)

    def share_playlist(self, name, songs):
        """Turns a playlist into a short text code you can paste to a friend."""
        if not songs:
            self.toast("Add some songs first")
            return
        data = {"n": name, "s": [[s.get("title", ""), s.get("artist", ""), s.get("artist_id"),
                                  s.get("thumb_small", ""), s.get("duration_ms", 0)] for s in songs]}
        code = "kura:" + base64.urlsafe_b64encode(zlib.compress(json.dumps(data, separators=(",", ":")).encode(), 9)).decode()
        self.clipboard_clear()
        self.clipboard_append(code)
        self.update()
        self.toast(f"Share code for {len(songs)} songs copied")

    def import_code(self):
        code = (simpledialog.askstring("Import share code", "Paste a Kura share code:", parent=self) or "").strip()
        if not code:
            return
        try:
            data = json.loads(zlib.decompress(base64.urlsafe_b64decode(code.split("kura:", 1)[-1].strip())).decode())
            songs = []
            for title, artist, artist_id, thumb, dur in data["s"][:500]:
                songs.append({"title": title, "artist": artist, "artist_id": artist_id, "thumb_small": thumb,
                              "thumbnail": thumb.replace("100x100bb", "400x400bb"),
                              "search_query": f"{title} {artist} audio", "duration_ms": dur or 0})
            name = str(data.get("n") or "Shared playlist")
        except Exception:
            messagebox.showerror("Import failed", "That doesn't look like a Kura share code.", parent=self)
            return
        if not songs:
            return
        self.add_playlist(name, songs)
        self.toast(f"Imported {len(songs)} songs")

    def import_csv(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=self, title="Import a playlist CSV", filetypes=[("CSV file", "*.csv")])
        if not path:
            return
        try:
            songs = read_playlist_csv(path)
        except (OSError, UnicodeError, csv.Error) as e:
            print(f"CSV import failed: {e}")
            songs = []
        if not songs:
            messagebox.showerror("Import failed", "No songs found. The file needs a 'Track Name' or 'Title' column.", parent=self)
            return
        self.add_playlist(os.path.splitext(os.path.basename(path))[0].replace("_", " "), songs)
        self.toast(f"Imported {len(songs)} songs")

    def export_csv(self, name, songs):
        from tkinter import filedialog
        safe = re.sub(r'[\\/:*?"<>|]', " ", name).strip() or "playlist"
        path = filedialog.asksaveasfilename(parent=self, title="Export playlist", defaultextension=".csv",
                                            initialfile=f"{safe}.csv", filetypes=[("CSV file", "*.csv")])
        if not path:
            return
        try:
            write_playlist_csv(path, songs)
            self.toast(f"Exported {len(songs)} songs")
        except OSError as e:
            messagebox.showerror("Export failed", str(e), parent=self)

    # ------------------------------------------
    # RECENTLY PLAYED / QUEUE ALL / SORT
    # ------------------------------------------
    def build_recent_page(self):
        self.page_header("Your history", "Recently played", "The last 50 songs you played", colour=ACCENT_2, icon="clock")
        songs = list(self.db_data.get("recent", []))
        if not songs:
            tk.Label(self.dashboard_frame, text="Songs you play will show up here.", font=self.font_body,
                     bg=BG_MAIN, fg=TEXT_SUB).pack(anchor="w", pady=10)
            return
        RoundButton(self.dashboard_frame, "Clear history", self.clear_recent, border=BORDER).pack(anchor="w", pady=(6, 14))
        self.build_rows_batched(songs, self.search_gen, numbered=True)

    def clear_recent(self):
        self.db_data["recent"] = []
        save_data(self.db_data)
        self.show_view(("recent",), push=False)

    def queue_all(self, songs):
        self.user_queue.extend(songs)
        self.next_idx = None
        self.toast(f"Queued {len(songs)} songs")

    def save_queue(self):
        name = (simpledialog.askstring("Save queue", "Playlist name:", parent=self) or "").strip()
        if name and self.user_queue:
            self.add_playlist(name, list(self.user_queue))
            self.toast("Queue saved as a playlist")

    def shuffle_queue(self):
        random.shuffle(self.user_queue)
        self.next_idx = None
        self.show_view(("queue",), push=False)

    def show_sort_menu(self, button, name):
        menu = tk.Menu(self, tearoff=0, bg=BG_CARD, fg=TEXT_MAIN, activebackground=ACCENT, activeforeground="white")
        for text, key in (("Title A to Z", "title"), ("Artist A to Z", "artist"),
                          ("Shortest first", "duration_ms"), ("Reverse order", None)):
            menu.add_command(label=text, command=lambda k=key: self.sort_playlist(name, k))
        try: menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
        finally: menu.grab_release()

    def sort_playlist(self, name, key):
        songs = self.playlists[name]
        if self.queue_list is songs:
            self.queue_list = list(songs)     # what's playing keeps its old order
        if key is None:
            songs.reverse()
        elif key == "duration_ms":
            songs.sort(key=lambda x: x.get(key) or 0)
        else:
            songs.sort(key=lambda x: (x.get(key) or "").casefold())
        self.history, self.next_idx = [], None
        self.save_playlists()
        self.show_view(("playlist", name), push=False)

    def fill_art_and_load(self, song, token):
        """For imported songs: find the artwork, keep it, then show it."""
        try:
            art = find_art(song)
        except Exception as e:
            print(f"Artwork lookup failed: {e}")
            return
        if art:
            def keep():
                song.update(art)
                save_data(self.db_data)
            self.ui(keep)
            self.load_thumbnail(art["thumb_small"], token)

    def save_recap(self):
        stats = self.db_data.get("stats", {})
        if not stats:
            self.toast("Play some songs first")
            return
        try:
            folder = os.path.join(data_dir, "kura_cards")
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, f"recap {time.strftime('%Y%m%d-%H%M%S')}.png")
            make_recap_card(stats, self.db_data.get("listen", {})).save(path)
            self.toast("Recap saved in kura_cards")
            open_path(path)
        except Exception as e:
            print(f"Recap error: {e}")
            self.toast("Couldn't save the recap")

    # ------------------------------------------
    # GUESS THE SONG
    # ------------------------------------------
    def stop_game(self):
        self.game_round += 1           # cancels anything still loading
        if self.game_player:
            self.game_player.stop()

    def game_pool(self):
        pool = {}
        saved = [s for songs in self.playlists.values() for s in songs]
        for song in saved + [i["song"] for i in self.db_data.get("stats", {}).values()]:
            pool.setdefault(plain_name(song["title"]) or song["title"], song)
        return list(pool.values())

    def build_game_page(self):
        self.page_header("Mini game", "Guess the Song", "How well do you know your music?", colour=ACCENT_3, icon="game")
        tk.Label(self.dashboard_frame, text=f"5 rounds, 10 seconds of music each, from your own songs.  Best score: {self.db_data.get('game_best', 0)}/5",
                 font=self.font_body, bg=BG_MAIN, fg=TEXT_SUB).pack(anchor="w", pady=(0, 14))
        pool = self.game_pool()
        if len(pool) < 4 or not instance:
            tk.Label(self.dashboard_frame, text="Play or save at least 4 different songs to unlock the game.",
                     font=self.font_body, bg=BG_MAIN, fg=TEXT_SUB).pack(anchor="w")
            return
        area = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        area.pack(anchor="w", fill="x")
        RoundButton(area, "Start", lambda: self.next_round(area, pool, 1, 0, set()),
                    fill=ACCENT, hover=ACCENT_HOVER).pack(anchor="w")

    def next_round(self, area, pool, number, score, used):
        if not area.winfo_exists():
            return
        self.stop_game()
        if self.is_playing:
            self.toggle_play()
            self.game_round += 1
        round_id = self.game_round
        for w in area.winfo_children():
            w.destroy()
        status = tk.Label(area, text="Loading clip…", font=(UI_FONT, 16, "bold"), bg=BG_MAIN, fg=TEXT_MAIN)
        status.pack(anchor="w", pady=(0, 12))

        def work():
            choices = [s for s in pool if s["search_query"] not in used]
            random.shuffle(choices)
            answer = url = None
            for song in choices[:8]:      # not every song has a preview
                try:
                    url = find_preview(song)
                except Exception as e:
                    print(f"Preview failed: {e}")
                if url:
                    answer = song
                    break
            self.ui(lambda: ask(answer, url))

        def ask(answer, url):
            if round_id != self.game_round or not area.winfo_exists():
                return
            if not answer:
                status.configure(text="Couldn't find a clip. Check your connection and open the game again.")
                return
            if not self.game_player:
                self.game_player = instance.media_player_new()
            self.game_player.set_media(instance.media_new(url))
            self.game_player.play()
            self.game_player.audio_set_volume(int(self.current_volume * 100))
            self.after(10000, lambda: self.game_player.stop() if round_id == self.game_round else None)
            status.configure(text=f"Round {number}/5  ·  Score {score}  ·  Which song is this?")
            options = random.sample([s for s in pool if s is not answer], 3) + [answer]
            random.shuffle(options)
            buttons, answered = [], []

            def pick(choice):
                if answered:
                    return
                answered.append(True)
                right = choice is answer
                total = score + right
                for song, button in buttons:
                    if song is answer:
                        button.configure(bg="#15803D")
                    elif song is choice:
                        button.configure(bg="#B91C1C")
                status.configure(text="Correct!" if right else f"It was {answer['title'][:50]}")
                used.add(answer["search_query"])
                if number < 5 and len(used) < len(pool):
                    RoundButton(area, "Next", lambda: self.next_round(area, pool, number + 1, total, used),
                                fill=ACCENT, hover=ACCENT_HOVER).pack(anchor="w", pady=(12, 0))
                    return
                self.db_data["game_best"] = max(total, self.db_data.get("game_best", 0))
                save_data(self.db_data)
                tk.Label(area, text=f"You scored {total}/{number}", font=(UI_FONT, 22, "bold"),
                         bg=BG_MAIN, fg=ACCENT_2).pack(anchor="w", pady=(12, 8))
                RoundButton(area, "Play again", lambda: self.next_round(area, pool, 1, 0, set())).pack(anchor="w")

            for song in options:
                button = RoundButton(area, f"{song['title'][:45]}  ·  {song.get('artist', '')[:30]}",
                                     lambda s=song: pick(s), border=BORDER)
                button.pack(anchor="w", pady=4)
                buttons.append((song, button))

        IMG_POOL.submit(work)

    # ------------------------------------------
    # QUEUE EDITING / FLOATING LYRICS / ALARM
    # ------------------------------------------
    def edit_queue(self, idx, move):
        """move: -1 up, 1 down, "top", or None to remove."""
        if not 0 <= idx < len(self.user_queue):
            return
        song = self.user_queue.pop(idx)
        if move is not None:
            new = 0 if move == "top" else max(0, min(len(self.user_queue), idx + move))
            self.user_queue.insert(new, song)
        if self.current_view == ("queue",):
            self.show_view(("queue",), push=False)

    def toggle_float_lyrics(self):
        if self.float_win is not None:
            self.float_win.destroy()
            self.float_win = None
            return
        win = tk.Toplevel(self.root)
        self.float_win = win
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", 0.88)
        x = (win.winfo_screenwidth() - 760) // 2
        y = win.winfo_screenheight() - 220
        win.geometry(f"760x100+{x}+{y}")
        label = tk.Label(win, font=(UI_FONT, 18, "bold"), bg="#0B0B15", fg="white", wraplength=720, cursor="fleur")
        label.pack(fill="both", expand=True)
        close = tk.Label(win, text="✕", bg="#0B0B15", fg="#9D9DC0", cursor="hand2")
        close.place(relx=1.0, x=-8, y=4, anchor="ne")
        close.bind("<Button-1>", lambda e: self.toggle_float_lyrics())
        grab = {}
        label.bind("<Button-1>", lambda e: grab.update(x=e.x, y=e.y))
        label.bind("<B1-Motion>", lambda e: win.geometry(f"+{e.x_root - grab['x']}+{e.y_root - grab['y']}"))

        def sync():
            if self.float_win is not win:
                return
            song = self.selected_song
            if song and song["search_query"] not in LYRICS_CACHE and self.current_stream_url:
                LYRICS_CACHE[song["search_query"]] = "loading"
                self.request_lyrics(song)
            text = self.current_lyric() or (f"♪  {song['title'][:50]}" if song else "♪  Play a song")
            label.configure(text=text)
            self.after(200, sync)
        sync()

    def set_alarm(self):
        if self.alarm_at:
            if messagebox.askyesno("Wake-up alarm", f"Alarm is set for {self.alarm_at:%H:%M}. Turn it off?"):
                self.after_cancel(self.alarm_job)
                self.alarm_at = self.alarm_job = None
                self.toast("Alarm off")
            return
        text = (simpledialog.askstring("Wake-up alarm", "Time (24-hour, like 07:30):", parent=self) or "").strip()
        if not text:
            return
        try:
            wanted = datetime.datetime.strptime(text, "%H:%M")
        except ValueError:
            self.toast("Use a time like 07:30")
            return
        now = datetime.datetime.now()
        when = now.replace(hour=wanted.hour, minute=wanted.minute, second=0, microsecond=0)
        if when <= now:
            when += datetime.timedelta(days=1)
        self.alarm_at = when
        self.check_alarm()
        self.toast(f"Alarm set for {when:%H:%M}. Keep Kura open and the PC awake")

    def check_alarm(self):
        if not self.alarm_at:
            return
        if datetime.datetime.now() < self.alarm_at:
            self.alarm_job = self.after(1000, self.check_alarm)
            return
        self.alarm_at = self.alarm_job = None
        songs = list(self.playlists.get("Liked Songs") or self.game_pool())
        if not songs:
            self.toast("Alarm! Save some songs so there's music next time")
            return
        random.shuffle(songs)
        self.cancel_sleep_fade()
        self.is_muted = False
        if self.current_volume < 0.1:
            self.current_volume = 0.5
        self.vol_slider.set_value(self.current_volume)
        self.wake_token = self.play_token + 1        # the song about to start
        self.play_song_instant(songs[0], 0, songs)
        self.toast("Good morning")

    # ------------------------------------------
    # SETTINGS / WINDOW
    # ------------------------------------------
    DEFAULT_PREFS = {"custom_frame": IS_WIN, "on_top": False, "fade": True, "discord": True}

    def pref(self, name):
        return self.db_data.get("prefs", {}).get(name, self.DEFAULT_PREFS[name])

    def toggle_pref(self, name):
        value = not self.pref(name)
        self.db_data.setdefault("prefs", {})[name] = value
        save_data(self.db_data)
        if name in ("custom_frame", "on_top"):
            self.apply_window_prefs()
        elif name == "discord":
            if value:
                self.push_presence(paused=not self.is_playing)
            else:
                self.rpc.clear()
        self.show_view(("settings",), push=False)

    def build_title_strip(self):
        strip = tk.Frame(self, bg=BG_APP, height=34)
        strip.grid(row=0, column=0, columnspan=3, sticky="ew")
        strip.pack_propagate(False)
        self.title_strip = strip
        name = tk.Label(strip, text="Kura", font=(UI_FONT, 10, "bold"), bg=BG_APP, fg=TEXT_SUB)
        name.pack(side="left", padx=16)
        for text, command, hover in (("✕", lambda: self.close_app(), "#E5484D"),
                                     ("▢", self.toggle_maximize, BG_HOVER),
                                     ("—", lambda: minimize_window(self.root), BG_HOVER)):
            b = tk.Label(strip, text=text, font=(UI_FONT, 11), bg=BG_APP, fg=TEXT_MAIN, width=5, cursor="hand2")
            b.pack(side="right", fill="y")
            b.bind("<Enter>", lambda e, w=b, c=hover: w.configure(bg=c))
            b.bind("<Leave>", lambda e, w=b: w.configure(bg=BG_APP))
            b.bind("<Button-1>", lambda e, f=command: self.after(10, f))
        self.make_draggable(strip)
        self.make_draggable(name)

        # corner handle for resizing, since the borderless window has no edges to grab
        self.grip = tk.Label(self, text="◢", font=(UI_FONT, 9), bg=BG_PLAYER, fg=TEXT_DIM, cursor="size_nw_se")
        self.grip.bind("<ButtonPress-1>", self.start_resize)
        self.grip.bind("<B1-Motion>", self.do_resize)
        self.after(200, self.show_window_controls)

    def show_window_controls(self):
        """The title strip and resize handle are only needed without the Windows title bar."""
        if self.pref("custom_frame") and not self.focus_mode:
            self.title_strip.grid()
            self.grip.place(relx=1.0, rely=1.0, anchor="se")
            tk.Misc.tkraise(self.grip)
        else:
            self.title_strip.grid_remove()
            self.grip.place_forget()

    def start_resize(self, e):
        self.resize_from = (e.x_root, e.y_root, self.root.winfo_width(), self.root.winfo_height(),
                            self.root.winfo_x(), self.root.winfo_y())
        self.restore_geometry = None

    def do_resize(self, e):
        x, y, w, h, left, top = self.resize_from
        self.root.geometry(f"{max(1100, w + e.x_root - x)}x{max(700, h + e.y_root - y)}+{left}+{top}")

    def set_fullscreen(self, on):
        if getattr(self.root, "kura_clean", False):      # Tk's fullscreen doesn't work without a frame
            if on:
                self.before_full = self.root.geometry()
                self.root.geometry(f"{self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}+0+0")
            elif self.before_full:
                self.root.geometry(self.before_full)
                self.before_full = None
        else:
            self.before_full = None
            self.root.attributes("-fullscreen", on)

    def apply_window_prefs(self):
        self.root.attributes("-topmost", self.pref("on_top"))
        if not self.focus_mode:
            set_title_bar(self.root, self.pref("custom_frame"))
        self.show_window_controls()

    def start_window(self):
        self.apply_window_prefs()

    def make_draggable(self, widget):
        def press(e):
            self.drag_from = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())
        def move(e):
            if not self.drag_from or not self.pref("custom_frame") or self.focus_mode:
                return
            if self.restore_geometry:      # dragging a maximised window shrinks it back, like Windows
                size = self.restore_geometry.split("+")[0]
                self.root.geometry(size)
                self.restore_geometry = None
                self.drag_from = (int(size.split("x")[0]) // 2, 16)
            self.root.geometry(f"+{e.x_root - self.drag_from[0]}+{e.y_root - self.drag_from[1]}")
        widget.bind("<ButtonPress-1>", press)
        widget.bind("<B1-Motion>", move)
        widget.bind("<Double-Button-1>", lambda e: self.toggle_maximize())

    def toggle_maximize(self):
        if not IS_WIN:
            try:
                self.root.attributes("-zoomed", not self.root.attributes("-zoomed"))
                return
            except tk.TclError:
                pass
        if self.restore_geometry:
            self.root.geometry(self.restore_geometry)
            self.restore_geometry = None
        else:
            self.restore_geometry = self.root.geometry()
            x, y, w, h = work_area(self.root)
            self.root.geometry(f"{w}x{h}+{x}+{y}")

    def cache_info(self):
        folder = os.path.join(data_dir, "kura_cache")
        try:
            files = [os.path.join(folder, n) for n in os.listdir(folder)]
            return files, sum(os.path.getsize(f) for f in files) / 1048576
        except OSError:
            return [], 0

    def clear_downloads(self):
        removed = 0
        for path in self.cache_info()[0]:
            if path == self.current_stream_url:
                continue
            try:
                os.remove(path)
                removed += 1
            except OSError:
                pass
        STREAM_CACHE.clear()
        self.show_view(("settings",), push=False)
        self.toast(f"Removed {removed} downloaded file(s)")

    def open_data_folder(self):
        try:
            open_path(data_dir)
        except Exception:
            self.toast(f"Your data is in {data_dir}")

    def settings_card(self, title):
        card = RoundedFrame(self.dashboard_frame, BG_CARD, BG_MAIN, radius=22, border=BORDER, padx=22, pady=16)
        card.pack(fill="x", pady=(0, 14))
        tk.Label(card, text=title, font=(UI_FONT, 13, "bold"), bg=BG_CARD, fg=ACCENT_2).pack(anchor="w", pady=(0, 6))
        return card

    def settings_row(self, card, text, hint, button, command, active=False):
        row = tk.Frame(card, bg=BG_CARD)
        row.pack(fill="x", pady=5)
        RoundButton(row, button, command, outer=BG_CARD, fill=ACCENT if active else BG_HOVER,
                    hover=ACCENT_HOVER if active else BG_ROW_SELECTED, padx=18).pack(side="right")
        tk.Label(row, text=text, font=(UI_FONT, 11, "bold"), bg=BG_CARD, fg=TEXT_MAIN).pack(anchor="w")
        tk.Label(row, text=hint, font=(UI_FONT, 9), bg=BG_CARD, fg=TEXT_SUB).pack(anchor="w")

    def build_settings_page(self):
        self.page_header("Make it yours", "Settings", "Look, playback, storage and backups", icon="settings")
        def switch(card, name, text, hint):
            on = self.pref(name)
            self.settings_row(card, text, hint, "On" if on else "Off", lambda: self.toggle_pref(name), active=on)

        card = self.settings_card("Banner")
        tk.Label(card, text="Kura keeps its look. Pick what sits behind the big titles.", font=(UI_FONT, 10),
                 bg=BG_CARD, fg=TEXT_SUB).pack(anchor="w", pady=(0, 6))
        styles = tk.Frame(card, bg=BG_CARD)
        styles.pack(anchor="w", pady=4)
        for name in BANNER_STYLES:
            chosen = name == BANNER_STYLE
            RoundButton(styles, name, lambda n=name: self.pick_banner(n), outer=BG_CARD,
                        fill=ACCENT if chosen else BG_HOVER, hover=ACCENT_HOVER if chosen else BG_ROW_SELECTED,
                        fg="#141414" if chosen else TEXT_MAIN, padx=20).pack(side="left", padx=(0, 10))
        self.settings_row(card, "Your own picture", "Choose any image on this PC for the banner.", "Choose file", self.choose_picture)
        self.settings_row(card, "Crop picture", "Pick which part of your picture is used.", "Crop", self.crop_picture)
        self.settings_row(card, "Pinterest picture", "Use the picture Kura came with.", "Use picture", self.use_pinned_picture)
        self.settings_row(card, "Remove picture", "Go back to a drawn banner.", "Remove", self.remove_picture)

        card = self.settings_card("Window")
        if IS_WIN:
            switch(card, "custom_frame", "Clean window", "Use Kura's own title bar. Drag it to move, drag the bottom-right corner to resize.")
        switch(card, "on_top", "Always on top", "Keep Kura above other windows.")
        self.settings_row(card, "Window size", "Double-clicking the top area does this too.", "Maximize / restore", self.toggle_maximize)
        self.settings_row(card, "Minimize", "Send Kura to the taskbar.", "Minimize", lambda: minimize_window(self.root))

        card = self.settings_card("Playback")
        switch(card, "fade", "Fade in", "Ease each song in instead of starting at full volume.")
        switch(card, "discord", "Discord status", "Show what you're listening to on Discord.")
        goal = self.db_data.get("goal", 0)
        self.settings_row(card, "Daily listening goal", "Shows your progress on Home. Press to change.",
                          f"{goal} min" if goal else "Off", self.cycle_goal, active=bool(goal))

        card = self.settings_card("Keyboard shortcuts")
        tk.Label(card, text="Space play · N/P skip · ← → seek · ↑ ↓ volume · M mute · S shuffle\n"
                            "R repeat · B loop a part · L like · Q queue · C charts · F now playing · Y lyrics · F11 focus · Ctrl+F search · Ctrl+K command palette".replace("Ctrl", MOD_NAME),
                 font=(UI_FONT, 10), bg=BG_CARD, fg=TEXT_MAIN, justify="left").pack(anchor="w")

        card = self.settings_card("Storage")
        files, size = self.cache_info()
        self.settings_row(card, "Downloaded songs", f"{len(files)} file(s), {size:.1f} MB", "Clear", self.clear_downloads)
        self.settings_row(card, "Back up playlists", "Save them to a file you can keep or move to another PC.", "Back up", self.backup_library)
        self.settings_row(card, "Restore playlists", "Adds songs from a backup without removing yours.", "Restore", self.restore_library)
        self.settings_row(card, "Your data", "Playlists, stats and logs.", "Open folder", self.open_data_folder)

        card = self.settings_card("About")
        badge = tk.Canvas(card, height=96, bg=BG_CARD, highlightthickness=0)
        badge.pack(fill="x")
        badge.photo = ImageTk.PhotoImage(diagonal_gradient(ACCENT, ACCENT_2, 72, 72, 36))
        badge.create_image(0, 12, anchor="nw", image=badge.photo)
        badge.create_text(36, 48, text=CREATOR[0].upper(), fill="white", font=(UI_FONT, 26, "bold"))
        badge.create_text(92, 28, text="CREATOR", anchor="w", fill=TEXT_SUB, font=(UI_FONT, 9, "bold"))
        badge.create_text(92, 52, text=CREATOR, anchor="w", fill=TEXT_MAIN, font=(UI_FONT, 22, "bold"))
        badge.create_text(92, 77, text=f"Kura {APP_VERSION}", anchor="w", fill=TEXT_SUB, font=(UI_FONT, 10))

    # ------------------------------------------
    # MOODS / DISCOVER / GO TO ARTIST / BACKUP
    # ------------------------------------------
    MOODS = (("OPM", "opm hits"), ("Chill", "chill vibes"), ("Hype", "workout hype"),
             ("Focus", "lofi beats"), ("Sad hours", "sad songs"), ("Throwback", "2000s hits"))

    def fetch_and_play(self, label, finder):
        """Runs a song search in the background, then plays what it finds."""
        self.radio_request += 1
        request = self.radio_request
        self.toast(f"Finding {label}…")
        def work():
            try:
                found = {}
                for song in finder():
                    found.setdefault(song['search_query'].lower(), song)
                songs = random.sample(list(found.values()), min(25, len(found)))
            except Exception as e:
                print(f"{label} failed: {e}")
                songs = []
            def start():
                if request != self.radio_request:
                    return
                if not songs:
                    self.toast(f"Couldn't load {label}. Check your connection.")
                    return
                self.play_song_instant(songs[0], 0, songs)
                self.toast(f"{label}: {len(songs)} songs")
            self.ui(start)
        IMG_POOL.submit(work)

    def search_songs(self, term, limit=50):
        data = itunes_json(f"https://itunes.apple.com/search?term={urllib.parse.quote(term)}&entity=song&limit={limit}")
        return [track_to_song(t) for t in data.get('results', []) if t.get('trackName')]

    def play_mood(self, name, term):
        self.fetch_and_play(f"{name} mix", lambda: self.search_songs(term))

    def play_discover(self):
        """Songs you haven't played yet, from the artists you listen to most."""
        counts = {}
        for item in self.db_data.get("stats", {}).values():
            artist = item['song'].get('artist')
            if artist:
                counts[artist] = counts.get(artist, 0) + item['count']
        for song in self.playlists.get("Liked Songs", []):
            if song.get('artist'):
                counts[song['artist']] = counts.get(song['artist'], 0) + 2
        if not counts:
            self.toast("Play or like a few songs first")
            return
        favourites = sorted(counts, key=counts.get, reverse=True)[:4]
        known = set(self.db_data.get("stats", {}))
        known.update(x['search_query'] for songs in self.playlists.values() for x in songs)
        def finder():
            return [x for a in favourites for x in self.search_songs(a, 25) if x['search_query'] not in known]
        self.fetch_and_play("Discover mix", finder)

    def go_to_artist(self, song):
        if song.get('artist_id'):
            self.show_view(("artist", song['artist_id'], song['artist']))
        else:
            self.show_view(("search", song.get('artist', song['title'])))

    def backup_library(self):
        from tkinter import filedialog
        path = filedialog.asksaveasfilename(parent=self, title="Save a backup", defaultextension=".json",
                                            initialfile="kura_backup.json", filetypes=[("Kura backup", "*.json")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"playlists": self.playlists}, f, indent=2)
            self.toast("Playlists backed up")
        except OSError as e:
            messagebox.showerror("Backup failed", str(e))

    def restore_library(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=self, title="Open a backup", filetypes=[("Kura backup", "*.json")])
        if path:
            self.merge_backup(path)

    def merge_backup(self, path):
        """Adds the songs from a backup. Nothing you already have is removed."""
        try:
            with open(path, encoding="utf-8") as f:
                incoming = json.load(f)["playlists"]
            clean = {str(name): [x for x in songs if x['title'] and x['search_query']] for name, songs in incoming.items()}
        except Exception as e:
            print(f"Restore failed: {e}")
            messagebox.showerror("Restore failed", "That file isn't a Kura backup.")
            return
        added = 0
        for name, songs in clean.items():
            mine = self.playlists.setdefault(name, [])
            have = {x['search_query'] for x in mine}
            for song in songs:
                if song['search_query'] not in have:
                    mine.append(song)
                    have.add(song['search_query'])
                    added += 1
        self.save_playlists()
        self.refresh_sidebar_playlists()
        self.show_view(self.current_view or ("home",), push=False)
        self.toast(f"Restored {added} song(s)")

    # ------------------------------------------
    # THEMES / MINI PLAYER
    # ------------------------------------------
    def show_picture_theme(self):
        self.pick_banner("Picture")

    def pick_banner(self, style):
        if style == "Picture" and not os.path.exists(PICTURE_PATH):
            self.choose_picture()
            return
        self.db_data["banner"] = style
        save_data(self.db_data)
        self.theme_name = None          # force a redraw
        self.set_theme("Kura", note=f"Banner: {style}")

    def remove_picture(self):
        for path in (PICTURE_PATH, PICTURE_FULL_PATH):
            try:
                os.remove(path)
            except OSError:
                pass
        self.db_data["banner"] = "Waves"
        save_data(self.db_data)
        self.theme_name = None
        self.set_theme("Kura", note="Picture removed")

    def use_pinned_picture(self):
        self.toast("Getting the picture…")
        def work():
            try:
                data = fetch_bytes(PICTURE_URL)
                def done():
                    try:
                        save_picture(io.BytesIO(data))
                    except Exception as e:
                        print(f"Picture theme failed: {e}")
                        self.toast("Couldn't open that picture")
                        return
                    self.show_picture_theme()
                self.ui(done)
            except Exception as e:
                print(f"Picture download failed: {e}")
                self.ui(lambda: self.toast("Couldn't download the picture. Try 'Choose file'."))
        IMG_POOL.submit(work)

    def choose_picture(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=self, title="Choose a picture",
                                          filetypes=[("Pictures", "*.jpg *.jpeg *.png *.webp *.bmp")])
        if not path:
            return
        try:
            save_picture(path)
        except Exception as e:
            print(f"Picture theme failed: {e}")
            self.toast("Couldn't open that picture")
            return
        self.crop_picture(first=True)

    def crop_picture(self, first=False):
        """Lets you drag a frame over the picture and zoom, then saves that part as the theme picture."""
        try:
            with Image.open(PICTURE_FULL_PATH if os.path.exists(PICTURE_FULL_PATH) else PICTURE_PATH) as f:
                full = f.convert("RGB")
        except Exception:
            self.toast("Choose a picture first")
            return
        iw, ih = full.size
        scale = min(720 / iw, 380 / ih)
        dw, dh = max(1, int(iw * scale)), max(1, int(ih * scale))
        shown = full.resize((dw, dh), Image.Resampling.LANCZOS)
        dim = ImageTk.PhotoImage(Image.blend(shown, Image.new("RGB", (dw, dh), "black"), 0.62))
        win = tk.Toplevel(self)
        win.title("Crop picture")
        win.configure(bg=BG_APP)
        win.resizable(False, False)
        tk.Label(win, text="Drag to move the frame, use the slider or mouse wheel to zoom",
                 font=(UI_FONT, 10), bg=BG_APP, fg=TEXT_SUB).pack(pady=(16, 8))
        canvas = tk.Canvas(win, width=dw, height=dh, bg=BG_APP, highlightthickness=0, cursor="fleur")
        canvas.pack(padx=20)
        state = {"cx": iw / 2, "cy": ih / 2, "zoom": 1.0, "photo": None}

        def box():
            return crop_box(iw, ih, CROP_RATIO, state["zoom"], state["cx"], state["cy"])
        def draw():
            x0, y0, x1, y1 = box()
            canvas.delete("all")
            canvas.create_image(0, 0, anchor="nw", image=dim)
            piece = shown.crop((int(x0 * scale), int(y0 * scale), max(int(x0 * scale) + 1, int(x1 * scale)),
                                max(int(y0 * scale) + 1, int(y1 * scale))))
            state["photo"] = ImageTk.PhotoImage(piece)
            canvas.create_image(int(x0 * scale), int(y0 * scale), anchor="nw", image=state["photo"])
            canvas.create_rectangle(x0 * scale, y0 * scale, x1 * scale, y1 * scale, outline=ACCENT, width=2)
        def move(e):
            state["cx"], state["cy"] = e.x / scale, e.y / scale
            draw()
        def zoom_to(value):
            state["zoom"] = max(0.15, min(1.0, float(value)))
            draw()
        def wheel(e):
            zoom_to(state["zoom"] + (0.06 if e.delta > 0 else -0.06))
            slider.set(state["zoom"] * 100)
        canvas.bind("<Button-1>", move)
        canvas.bind("<B1-Motion>", move)
        canvas.bind("<MouseWheel>", wheel)
        slider = tk.Scale(win, from_=15, to=100, orient="horizontal", showvalue=False, length=dw, bg=BG_APP,
                          troughcolor=BG_CARD, highlightthickness=0, bd=0, activebackground=ACCENT,
                          command=lambda v: zoom_to(float(v) / 100))
        slider.set(100)
        slider.pack(padx=20, pady=(10, 4))

        def apply():
            x0, y0, x1, y1 = box()
            full.crop((int(x0), int(y0), max(int(x0) + 1, int(x1)), max(int(y0) + 1, int(y1)))).save(PICTURE_PATH, "PNG")
            win.destroy()
            self.show_picture_theme()
        def cancel():
            win.destroy()
            if first:
                self.show_picture_theme()
        row = tk.Frame(win, bg=BG_APP)
        row.pack(pady=(8, 18))
        RoundButton(row, "Cancel", cancel, outer=BG_APP, border=BORDER).pack(side="left", padx=(0, 10))
        RoundButton(row, "Use this crop", apply, fill=ACCENT, hover=ACCENT_HOVER, fg="#141414", outer=BG_APP).pack(side="left")
        win.protocol("WM_DELETE_WINDOW", cancel)
        draw()

    def set_theme(self, name="Kura", note=None):
        if name == self.theme_name:
            return
        apply_theme(name)
        self.theme_name = name
        self.db_data["theme"] = name
        save_data(self.db_data)
        view = self.current_view or ("home",)
        self.focus_mode = False
        title, artist = self.title_label.cget("text"), self.artist_label.cget("text")
        for w in self.winfo_children():
            w.destroy()
        self.toast_label = None
        self.palette = None
        self.__dict__.pop("play_discs", None)
        self.configure(bg=BG_APP)
        self.root.configure(bg=BG_APP)
        self.current_view = None
        self.setup_ui()
        self.show_view(view, push=False)
        # put the player bar back the way it was
        self.title_label.config(text=title)
        self.artist_label.config(text=artist)
        self.update_play_icon("pause" if self.is_playing else "play")
        self.vol_slider.set_value(0 if self.is_muted else self.current_volume)
        if self.is_muted:
            self.vol_icon.icon_type = "mute"
            self.vol_icon.draw_icon()
        self.shuffle_btn.configure(fg=ACCENT_2 if self.shuffle else TEXT_SUB)
        self.repeat_btn.configure(text=f"REPEAT {self.repeat_mode.upper()}", fg=TEXT_SUB if self.repeat_mode == "off" else ACCENT_2)
        if self.sleep_minutes:
            self.sleep_btn.configure(text=f"{self.sleep_minutes} MIN", fg=ACCENT_2)
        if self.sleep_end:
            self.sleep_btn.configure(text="END OF SONG", fg=ACCENT_2)
        if self.art_bytes:
            self.art_ring = "#%02x%02x%02x" % tuple(min(255, int(c * 1.7)) for c in average_color(self.art_bytes))
            self.set_album_art(Image.open(io.BytesIO(self.art_bytes)).convert("RGB"), animate=False)
            self.after(50, self.paint_glow)
        self.update_like_button()
        if note:
            self.toast(note)

    def open_mini(self):
        if self.mini is not None:
            return
        win = tk.Toplevel(self.root)
        self.mini = win
        win.title("Kura mini")
        win.geometry("360x120")
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.configure(bg=BG_PLAYER)
        title = tk.Label(win, font=(UI_FONT, 11, "bold"), bg=BG_PLAYER, fg=TEXT_MAIN)
        title.pack(pady=(14, 0))
        artist = tk.Label(win, font=(UI_FONT, 9), bg=BG_PLAYER, fg=TEXT_SUB)
        artist.pack()
        bar = tk.Frame(win, bg=BG_PLAYER)
        bar.pack(pady=8)
        buttons = {}
        for key, text, action in (("prev", "⏮", self.play_previous), ("play", "▶", self.toggle_play),
                                  ("next", "⏭", self.play_next), ("full", "⤢", self.close_mini)):
            b = tk.Label(bar, text=text, font=(UI_FONT, 16), bg=BG_PLAYER, fg=ACCENT_2, cursor="hand2")
            b.pack(side="left", padx=14)
            b.bind("<Button-1>", lambda e, f=action: self.after(10, f))
            buttons[key] = b
        win.protocol("WM_DELETE_WINDOW", self.close_mini)

        def sync():
            if self.mini is not win:
                return
            song = self.selected_song
            title.config(text=ellipsize(song['title'], 36) if song else "Nothing playing")
            artist.config(text=ellipsize(song['artist'], 44) if song else "")
            buttons["play"].config(text="⏸" if self.is_playing else "▶")
            self.after(400, sync)
        sync()
        self.root.withdraw()

    def close_mini(self):
        win, self.mini = self.mini, None
        self.root.deiconify()
        if win is not None:
            win.destroy()

    # ------------------------------------------
    # EXTRAS: toasts, toggles, shortcuts, sleep timer
    # ------------------------------------------
    def toast(self, text):
        if self.toast_label is not None:
            self.toast_label.destroy()
        lbl = RoundButton(self, text, fnt=(UI_FONT, 11, "bold"), fill=ACCENT, hover=ACCENT, fg="#141414", outer=BG_MAIN, padx=20, pady=10)
        self.toast_label = lbl
        def slide(step=0):
            if self.toast_label is not lbl or not lbl.winfo_exists():
                return
            t = 1 - (1 - step / 7) ** 3
            lbl.place(relx=1.0, rely=1.0, x=-24, y=-124 + int(50 * (1 - t)), anchor="se")
            if step < 7:
                self.after(16, lambda: slide(step + 1))
        slide()
        def hide():
            if self.toast_label is lbl:
                self.toast_label = None
                lbl.destroy()
        self.after(2200, hide)

    def make_toggle(self, parent, text, command):
        b = RoundButton(parent, text, command, fnt=(UI_FONT, 8, "bold"), fg=TEXT_SUB,
                        outer=BG_PLAYER, border=BORDER, padx=12, pady=5)
        b.pack(side="left", padx=5)
        return b

    def toggle_shuffle(self):
        self.shuffle = not self.shuffle
        self.next_idx = None
        self.history = []
        self.shuffle_btn.configure(fg=ACCENT_2 if self.shuffle else TEXT_SUB)
        self.toast("Shuffle on" if self.shuffle else "Shuffle off")

    def cycle_repeat(self):
        modes = ["all", "one", "off"]
        self.repeat_mode = modes[(modes.index(self.repeat_mode) + 1) % 3]
        self.repeat_btn.configure(text=f"REPEAT {self.repeat_mode.upper()}",
                                  fg=TEXT_SUB if self.repeat_mode == "off" else ACCENT_2)
        self.toast(f"Repeat {self.repeat_mode}")

    def cycle_sleep(self):
        states = [(0, False), (15, False), (30, False), (60, False), (0, True)]
        cur = (self.sleep_minutes, self.sleep_end)
        self.sleep_minutes, self.sleep_end = states[(states.index(cur) + 1) % len(states)]
        self.cancel_sleep_fade()
        if self.sleep_timer:
            self.after_cancel(self.sleep_timer)
            self.sleep_timer = None
        if self.sleep_minutes:
            self.sleep_timer = self.after(self.sleep_minutes * 60000, self.sleep_now)
            self.sleep_btn.configure(text=f"{self.sleep_minutes} MIN", fg=ACCENT_2)
            self.toast(f"Music will pause in {self.sleep_minutes} minutes")
        elif self.sleep_end:
            self.sleep_btn.configure(text="END OF SONG", fg=ACCENT_2)
            self.toast("Music will stop when this song ends")
        else:
            self.sleep_btn.configure(text="SLEEP", fg=TEXT_SUB)
            self.toast("Sleep timer off")

    def sleep_now(self):
        self.sleep_timer = None
        self.sleep_minutes = 0
        self.sleep_btn.configure(text="SLEEP", fg=TEXT_SUB)
        if self.is_playing:
            self.toast("Sleep timer: fading out")
            self.fade_out(self.play_token)

    def fade_out(self, token, step=1, steps=50):
        """Lowers the volume over about 10 seconds, pauses, then restores the volume."""
        self.sleep_fade = None
        if not self.is_playing or not player:
            self.restore_volume()
            return
        if step > steps:
            self.toggle_play()
            self.restore_volume()
            self.toast("Sleep timer: paused")
            return
        # a song change during the fade carries on fading the new song
        player.audio_set_volume(0 if self.is_muted else int(self.current_volume * 100 * (1 - step / steps)))
        self.sleep_fade = self.after(200, lambda: self.fade_out(token, step + 1, steps))

    def restore_volume(self):
        if player:
            player.audio_set_volume(0 if self.is_muted else int(self.current_volume * 100))

    def cancel_sleep_fade(self):
        if self.sleep_fade:
            self.after_cancel(self.sleep_fade)
            self.sleep_fade = None
            self.restore_volume()

    def palette_commands(self):
        go = lambda *view: (lambda: self.show_view(view))
        items = [
            ("Go to Home", go("home")), ("Go to Now Playing", go("nowplaying")), ("Go to Lyrics", go("lyrics")),
            ("Go to Queue", go("queue")), ("Go to Top Charts", go("charts", "sg")), ("Go to Guess the Song", go("game")),
            ("Go to Your Stats", go("stats")), ("Go to Recently played", go("recent")), ("Go to Settings", go("settings")),
            ("Search", lambda: self.search_entry.focus_set()),
            ("Play / pause", self.toggle_play), ("Next song", self.play_next), ("Previous song", self.play_previous),
            ("Toggle shuffle", self.toggle_shuffle), ("Change repeat mode", self.cycle_repeat), ("Mute / unmute", self.toggle_mute),
            ("Like this song", self.toggle_like), ("Open mini player", self.open_mini),
            ("Maximize / restore window", self.toggle_maximize), ("Focus mode", self.toggle_focus),
        ]
        for name in self.playlists:
            items.append((f"Open playlist: {name}", go("playlist", name)))
        for style in BANNER_STYLES:
            if style != "Picture":
                items.append((f"Banner: {style}", lambda st=style: self.pick_banner(st)))
        return items

    def close_palette(self):
        box, self.palette = self.palette, None
        if box is not None:
            try:
                box.destroy()
            except tk.TclError:
                pass
        try:
            self.focus_set()
        except tk.TclError:
            pass

    def open_palette(self):
        if self.palette is not None:
            try:
                if self.palette.winfo_exists():
                    self.close_palette()
                    return
            except tk.TclError:
                pass
        commands = self.palette_commands()
        box = tk.Frame(self, bg=BORDER, padx=1, pady=1)
        inner = tk.Frame(box, bg=BG_CARD)
        inner.pack(fill="both")
        entry = tk.Entry(inner, font=(UI_FONT, 13), bg=BG_INPUT, fg=TEXT_MAIN, insertbackground=TEXT_MAIN,
                         relief="flat", bd=0, highlightthickness=0)
        entry.pack(fill="x", padx=14, pady=(14, 8), ipady=7)
        rows = tk.Frame(inner, bg=BG_CARD)
        rows.pack(fill="x", padx=8, pady=(0, 6))
        tk.Label(inner, text="Up / Down to choose · Enter to run · Esc to close", font=(UI_FONT, 8),
                 bg=BG_CARD, fg=TEXT_DIM).pack(anchor="w", padx=16, pady=(0, 10))
        state = {"shown": [], "sel": 0}

        def matches():
            query = entry.get().strip().lower()
            words = query.split()
            found = [(c[0].lower().find(words[0]) if words else 0, c) for c in commands
                     if all(w in c[0].lower() for w in words)]
            found.sort(key=lambda t: t[0])
            out = [c for _, c in found][:7]
            if query:
                text = entry.get().strip()
                out.append((f"Search Kura for \u201c{text}\u201d", lambda: self.show_view(("search", text))))
            return out[:8]

        def run(item):
            self.close_palette()
            self.after(30, item[1])

        def draw():
            for child in rows.winfo_children():
                child.destroy()
            state["shown"] = matches()
            state["sel"] = min(state["sel"], max(0, len(state["shown"]) - 1))
            for i, item in enumerate(state["shown"]):
                chosen = i == state["sel"]
                row = tk.Label(rows, text=item[0], anchor="w", font=(UI_FONT, 11, "bold" if chosen else "normal"),
                               bg=BG_ROW_SELECTED if chosen else BG_CARD, fg=TEXT_MAIN if chosen else TEXT_SUB, padx=12, pady=7)
                row.pack(fill="x", pady=1)
                row.bind("<Button-1>", lambda e, it=item: run(it))
                row.bind("<Enter>", lambda e, n=i: (state.update(sel=n), draw()) if state["sel"] != n else None)

        def move(delta):
            if state["shown"]:
                state["sel"] = (state["sel"] + delta) % len(state["shown"])
                draw()
            return "break"

        def go_enter(e):
            if state["shown"]:
                run(state["shown"][state["sel"]])
            return "break"

        entry.bind("<KeyRelease>", lambda e: None if e.keysym in ("Up", "Down", "Return", "Escape") else (state.update(sel=0), draw()))
        entry.bind("<Up>", lambda e: move(-1))
        entry.bind("<Down>", lambda e: move(1))
        entry.bind("<Return>", go_enter)
        entry.bind("<Escape>", lambda e: (self.close_palette(), "break")[1])
        self.palette = box
        box.place(relx=0.5, rely=0.14, anchor="n", width=580)
        box.lift()
        draw()
        entry.focus_set()

    def bind_shortcuts(self):
        def key(action):
            def handler(e):
                if not isinstance(e.widget, tk.Entry):
                    action()
            return handler
        keys = {
            "<space>": self.toggle_play,
            "<Left>": lambda: self.seek(-10000), "<Right>": lambda: self.seek(10000),
            "<Up>": lambda: self.nudge_volume(0.05), "<Down>": lambda: self.nudge_volume(-0.05),
            "n": self.play_next, "p": self.play_previous, "m": self.toggle_mute,
            "s": self.toggle_shuffle, "b": self.toggle_ab_loop, "r": self.cycle_repeat, "l": self.toggle_like,
            "q": lambda: self.show_view(("queue",)), "c": lambda: self.show_view(("charts", "sg")), "y": lambda: self.show_view(("lyrics",)), "f": lambda: self.show_view(("nowplaying",)),
        }
        for seq, action in keys.items():
            self.root.bind_all(seq, key(action))
        for mod in (("Control", "Command") if IS_MAC else ("Control",)):
            self.root.bind_all(f"<{mod}-f>", lambda e: self.search_entry.focus_set())
            self.root.bind_all(f"<{mod}-k>", lambda e: self.open_palette())
        self.root.bind_all("<Escape>", lambda e: self.escape())
        self.root.bind_all("<F11>", lambda e: self.toggle_focus())
        # clicking anywhere else leaves the search box, so shortcuts work again
        def unfocus(e):
            if isinstance(e.widget, tk.Widget) and not isinstance(e.widget, tk.Entry):
                e.widget.focus_set()
        self.root.bind_all("<Button-1>", unfocus, add="+")

    def seek(self, delta_ms):
        if not player or not self.current_stream_url:
            return
        length = player.get_length()
        if length > 0:
            pos = max(0, min(length - 1000, player.get_time() + delta_ms))
            player.set_time(int(pos))
            self.progress_slider.set_value(pos / length)
            self.after(500, self.push_presence)

    def nudge_volume(self, delta):
        base = 0 if self.is_muted else self.current_volume
        value = max(0.0, min(1.0, base + delta))
        self.on_volume_change(value)
        self.vol_slider.set_value(value)

    def clear_dashboard(self):
        for widget in self.dashboard_frame.winfo_children():
            widget.destroy()
        self.song_rows.clear()
        self.artist_hdr = None
        self.dashboard_scroll.scroll_to_top()

    # ------------------------------------------
    # SHARED PAGE WIDGETS
    # ------------------------------------------
    def page_header(self, kicker, title, subtitle="", colour=None, icon="note", cover=None, art_url=None):
        """A wide banner with a cover picture and a large title."""
        colour = colour or ACCENT
        head = tk.Canvas(self.dashboard_frame, height=190, bg=BG_MAIN, highlightthickness=0)
        head.pack(fill="x", pady=(0, 16))
        if cover is None:
            cover = round_corners(diagonal_gradient(colour, mix(colour, BG_MAIN, 0.55), 142, 142), 20)
            cover.alpha_composite(draw_icon_art(icon, 66, "#ffffff"), (38, 38))
        head.cover = ImageTk.PhotoImage(cover)
        title_font = font.Font(font=display_font(34))

        def draw(width):
            if width < 40:
                return
            head.delete("all")
            head.back = ImageTk.PhotoImage(banner_art(width, 190, colour))
            head.create_image(0, 0, anchor="nw", image=head.back)
            head.create_image(24, 24, anchor="nw", image=head.cover)
            shown, room = title, max(120, width - 220)
            while len(shown) > 1 and title_font.measure(shown) > room:
                shown = shown[:-2] + "…"
            head.create_text(192, 54, text=kicker.upper(), anchor="w", font=(UI_FONT, 9, "bold"),
                             fill=mix(colour, "#ffffff", 0.65))
            head.create_text(189, 98, text=shown, anchor="w", font=title_font, fill="white")
            head.create_text(192, 144, text=subtitle, anchor="w", font=self.font_body,
                             fill=mix(colour, "#ffffff", 0.75))
        head.bind("<Configure>", lambda e: draw(e.width))

        if art_url:      # swap the generated cover for real artwork once it arrives
            def work():
                try:
                    pil = make_rounded_pil(fetch_bytes(art_url), size=(142, 142), radius=20)
                    if pil is None:
                        return
                    def apply():
                        if head.winfo_exists():
                            head.cover = ImageTk.PhotoImage(pil)
                            draw(head.winfo_width())
                    self.ui(apply)
                except Exception:
                    pass
            IMG_POOL.submit(work)

    def section_label(self, text):
        row = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        row.pack(anchor="w", pady=(28, 12))
        tk.Label(row, text=text, font=display_font(16), bg=BG_MAIN, fg=TEXT_MAIN).pack(side="left")

    def make_play_button(self, parent, command, size=56):
        c = tk.Canvas(parent, width=size, height=size, bg=BG_MAIN, highlightthickness=0, cursor="hand2")
        normal = ImageTk.PhotoImage(disc_art(size - 4, ACCENT_3, ACCENT_2))
        hover = ImageTk.PhotoImage(disc_art(size, ACCENT_HOVER, ACCENT_HOVER))
        c.photos = (normal, hover)
        def draw(photo):
            c.delete("all")
            c.create_image(size / 2, size / 2, image=photo)
        draw(normal)
        c.bind("<Enter>", lambda e: draw(hover))
        c.bind("<Leave>", lambda e: draw(normal))
        c.bind("<Button-1>", lambda e: command())
        return c

    def bind_card(self, card, command, normal=None, hover=None, outline=True):
        normal, hover = normal or BG_CARD, hover or BG_HOVER
        def walk(w):
            yield w
            for ch in w.winfo_children():
                yield from walk(ch)
        widgets = list(walk(card))
        def paint(color):
            if not outline:
                edge = ("neon:" + ACCENT) if (color == hover and normal != ACCENT) else None
            else:
                edge = ("neon:" + ACCENT) if color == hover else (BORDER if normal == BG_CARD else None)
            card.paint(color, edge)
            for w in widgets:
                if w is not card and w is not card.back and isinstance(w, (tk.Frame, tk.Label, tk.Canvas)):
                    try: w.configure(bg=color)
                    except tk.TclError: pass
        for w in widgets:
            w.bind("<Enter>", lambda e: paint(hover))
            w.bind("<Leave>", lambda e: self.after(40, lambda: None if pointer_inside(card) else paint(normal)))
            w.bind("<Button-1>", lambda e: self.after(10, command))

    def build_artist_card(self, parent, name, artist_id, img_url=None, size=130):
        card = RoundedFrame(parent, BG_CARD, BG_MAIN, radius=22, border=BORDER, padx=14, pady=14, cursor="hand2")
        card.pack(side="left", padx=(0, 16), anchor="n")
        holder = tk.Frame(card, bg=BG_CARD, width=size, height=size)
        holder.pack()
        holder.pack_propagate(False)
        img_lbl = tk.Label(holder, bg=BG_CARD)
        img_lbl.pack(fill="both", expand=True)
        shown = name if len(name) <= 22 else name[:21] + "…"
        tk.Label(card, text=shown, font=(UI_FONT, 12, "bold"), bg=BG_CARD, fg=TEXT_MAIN,
                 wraplength=size, justify="left", anchor="w").pack(anchor="w", pady=(12, 0))
        tk.Label(card, text="Artist", font=(UI_FONT, 10), bg=BG_CARD, fg=TEXT_SUB, anchor="w").pack(anchor="w")
        self.load_artist_image(img_lbl, artist_id, img_url, size)
        self.bind_card(card, lambda: self.open_artist(artist_id, name))

    def load_artist_image(self, label, artist_id, url, size):
        def work():
            try:
                u = url or (get_artist_art(artist_id) if artist_id else None)
                if not u:
                    return
                key = (u, size)
                pil = CIRCLE_CACHE.get(key)
                if pil is None:
                    pil = make_circle_pil(fetch_bytes(u), (size, size))
                    if pil is not None:
                        CIRCLE_CACHE[key] = pil
                if pil is not None:
                    self.ui(lambda: self.apply_row_image(label, pil))
            except Exception:
                pass
        IMG_POOL.submit(work)

    def build_quick_picks(self, songs):
        picks = songs[:6]
        grid = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        grid.pack(fill="x")
        for c in range(3):
            grid.grid_columnconfigure(c, weight=1, uniform="qp")
        for i, song in enumerate(picks):
            tile = RoundedFrame(grid, BG_CARD, BG_MAIN, radius=16, border=BORDER, padx=8, pady=8, cursor="hand2")
            tile.grid(row=i // 3, column=i % 3, sticky="ew", padx=(0, 10), pady=(0, 10))
            img = tk.Label(tile, bg=BG_CARD)
            img.pack(side="left")
            box = tk.Frame(tile, bg=BG_CARD)
            box.pack(side="left", padx=10)
            tk.Label(box, text=ellipsize(song['title'], 24), font=(UI_FONT, 11, "bold"), bg=BG_CARD, fg=TEXT_MAIN, anchor="w").pack(anchor="w")
            tk.Label(box, text=ellipsize(song.get('artist', ''), 26), font=(UI_FONT, 9), bg=BG_CARD, fg=TEXT_SUB, anchor="w").pack(anchor="w")
            self.load_row_image(song.get('thumb_small') or song.get('thumbnail'), img)
            self.bind_card(tile, lambda s=song, n=i: self.play_song_instant(s, n, picks))

    # ------------------------------------------
    # HOME
    # ------------------------------------------
    def build_action_tiles(self, primary, others):
        """One big featured tile on the left and four compact ones beside it."""
        grid = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        grid.pack(fill="x", pady=(14, 10))
        for c in range(4):
            grid.grid_columnconfigure(c, weight=1, uniform="tiles")
        dark = "#141414"
        sub = mix(ACCENT, "#000000", 0.55)

        symbol, title, hint, command = primary
        big = RoundedFrame(grid, ACCENT, BG_MAIN, radius=22, padx=22, pady=20, cursor="hand2")
        big.grid(row=0, column=0, rowspan=2, columnspan=2, sticky="nsew", padx=(0, 10), pady=(0, 10))
        icon = tk.Canvas(big, width=36, height=36, bg=ACCENT, highlightthickness=0)
        icon.pack(anchor="nw")
        icon.create_image(18, 18, image=icon_photo(symbol, 32, dark))
        tk.Label(big, text=hint, font=(UI_FONT, 10), bg=ACCENT, fg=sub).pack(side="bottom", anchor="w")
        tk.Label(big, text=title, font=display_font(20), bg=ACCENT, fg=dark).pack(side="bottom", anchor="w")
        self.bind_card(big, command, normal=ACCENT, hover=ACCENT_HOVER, outline=False)

        for i, (symbol, title, hint, command) in enumerate(others):
            tile = RoundedFrame(grid, BG_CARD, BG_MAIN, radius=18, padx=14, pady=14, cursor="hand2")
            tile.grid(row=i // 2, column=2 + i % 2, sticky="nsew", padx=(0, 10), pady=(0, 10))
            rest = (mix(BG_CARD, ACCENT, 0.18), ACCENT)
            lit = (ACCENT, "#141414")
            chip = tk.Label(tile, bd=0, highlightthickness=0, bg=BG_CARD, image=chip_photo(symbol, 40, *rest))
            chip.pack(side="left")
            box = tk.Frame(tile, bg=BG_CARD)
            box.pack(side="left", padx=(12, 0))
            tk.Label(box, text=title, font=(UI_FONT, 11, "bold"), bg=BG_CARD, fg=TEXT_MAIN).pack(anchor="w")
            tk.Label(box, text=hint, font=(UI_FONT, 9), bg=BG_CARD, fg=TEXT_SUB).pack(anchor="w")
            self.bind_card(tile, command, normal=BG_CARD, hover=BG_HOVER, outline=False)

            def light(e, c=chip, s=symbol, look=lit):
                c.configure(image=chip_photo(s, 40, *look))
            def dim(e, t=tile, c=chip, s=symbol, look=rest):
                def check():
                    if t.winfo_exists() and not pointer_inside(t):
                        c.configure(image=chip_photo(s, 40, *look))
                self.after(60, check)
            for w in (tile, chip, box, *box.winfo_children()):
                w.bind("<Enter>", light, add="+")
                w.bind("<Leave>", dim, add="+")

    def import_menu(self):
        menu = tk.Menu(self, tearoff=0, bg=BG_CARD, fg=TEXT_MAIN, activebackground=ACCENT, activeforeground="#141414",
                       bd=0, relief="flat", font=(UI_FONT, 10))
        menu.add_command(label="Spotify or YouTube playlist", command=self.import_playlist)
        menu.add_command(label="CSV file", command=self.import_csv)
        menu.add_command(label="Share code", command=self.import_code)
        x, y = self.winfo_pointerxy()
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def build_home_page(self):
        h = time.localtime().tm_hour
        greet = "Good morning" if h < 12 else "Good afternoon" if h < 18 else "Good evening"
        tall = 270 if BANNER_STYLE != "Plain" else 170
        hero = tk.Canvas(self.dashboard_frame, height=tall, bg=BG_MAIN, highlightthickness=0)
        hero.pack(fill="x", pady=(0, 2))
        hero.bars = []
        def draw_hero(e):
            if e.width < 40:
                return
            hero.delete("all")
            hero.photo = ImageTk.PhotoImage(round_corners(hero_art(e.width, tall), 26))
            hero.create_image(0, 0, anchor="nw", image=hero.photo)
            hero.bars = []
            today = datetime.date.today()
            hero.create_text(34, 42, text=f"{today:%A}  ·  {today.day} {today:%B}".upper(), anchor="w",
                             font=(UI_FONT, 9, "bold"), fill=ACCENT)
            hero.create_text(30, 90, text=greet, anchor="w", font=display_font(34), fill=TEXT_MAIN)
            days = self.db_data.get("listen", {})
            streak = listening_streak(days)
            minutes = int(days.get(today.isoformat(), 0) // 60)
            line = f"{streak}-day streak  ·  {minutes} min today" if streak else "What are we listening to today?"
            goal = self.db_data.get("goal", 0)
            if goal:
                line = f"{minutes} / {goal} min today" + ("  ·  Goal reached" if minutes >= goal else "")
                if streak:
                    line += f"  ·  {streak}-day streak"
                done = min(1.0, minutes / goal)
                hero.create_line(36, 163, 276, 163, width=6, capstyle=tk.ROUND, fill=BORDER)
                if done:
                    hero.create_line(36, 163, 36 + 240 * done, 163, width=6, capstyle=tk.ROUND, fill=ACCENT)
            hero.create_text(34, 142, text=line, anchor="w", font=self.font_body, fill=TEXT_SUB)

        hero.bind("<Configure>", draw_hero)

        recent = list(self.db_data.get("recent", []))[:5]
        self.build_action_tiles(
            ("spark", "Play my mix", "Made from your taste", self.play_my_mix),
            (("repeat", "On repeat", "Your most played", self.play_on_repeat),
             ("chart", "Top charts", "What's trending", lambda: self.show_view(("charts", "sg"))),
             ("sun", "Right now", "Fits the time of day", self.play_for_now),
             ("game", "Guess the song", "Test your ear", lambda: self.show_view(("game",)))))
        small = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        small.pack(anchor="w", pady=(2, 0))
        for text, action in (("Recently played", lambda: self.show_view(("recent",))),
                             ("Forgotten gems", self.forgotten_gems),
                             ("Recap card", self.save_recap),
                             ("Wake-up alarm", self.set_alarm),
                             ("Import", self.import_menu)):
            RoundButton(small, text, action, border=BORDER, padx=18, pady=8).pack(side="left", padx=(0, 10))
        tk.Label(self.dashboard_frame, text="Pick a mood", font=(UI_FONT, 10), bg=BG_MAIN, fg=TEXT_SUB).pack(anchor="w", pady=(16, 6))
        moods = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        moods.pack(anchor="w")
        RoundButton(moods, "Discover", self.play_discover, grad=(ACCENT, ACCENT_2), fg="#141414",
                    padx=18, pady=8).pack(side="left", padx=(0, 10))
        for index, (name, term) in enumerate(self.MOODS):
            RoundButton(moods, name, lambda n=name, t=term: self.play_mood(n, t), border=BORDER,
                        padx=16, pady=8).pack(side="left", padx=(0, 8))
        searches = self.db_data.get("searches", [])
        if searches:
            line = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
            line.pack(anchor="w", pady=(16, 0))
            tk.Label(line, text="Jump back in", font=(UI_FONT, 10), bg=BG_MAIN, fg=TEXT_SUB).pack(side="left", padx=(0, 10))
            for q in searches[:5]:
                RoundButton(line, q[:18], lambda q=q: self.show_view(("search", q)), fnt=(UI_FONT, 9),
                            border=BORDER, padx=12, pady=5).pack(side="left", padx=(0, 8))
            RoundButton(line, "✕", self.clear_searches, fnt=(UI_FONT, 9), fill=BG_MAIN, fg=TEXT_SUB,
                        padx=10, pady=5).pack(side="left")
        if recent:
            self.section_label("Quick picks")
            self.build_quick_picks(recent)
        self.section_label("Your playlists")
        pf = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        pf.pack(anchor="w", fill="x")
        for name, songs in list(self.playlists.items())[:5]:
            self.build_playlist_card(pf, name, songs)

        # artists collected from the songs saved in your playlists
        artists, seen = [], set()
        for songs in self.playlists.values():
            for s in songs:
                key = s.get('artist_id') or s.get('artist')
                if not key or key in seen:
                    continue
                seen.add(key)
                artists.append(s)
        self.section_label("Your artists")
        if artists:
            af = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
            af.pack(anchor="w", fill="x")
            for s in artists[:5]:
                self.build_artist_card(af, s.get('artist', 'Unknown Artist'), s.get('artist_id'),
                                       img_url=s.get('thumbnail') or s.get('thumb_small'))
        else:
            tk.Label(self.dashboard_frame, text="Search for songs and add them to a playlist, and your artists will show up here.",
                     font=self.font_body, bg=BG_MAIN, fg=TEXT_SUB).pack(anchor="w")

    def remember_song(self, song):
        recent = [s for s in self.db_data.get("recent", []) if s['search_query'] != song['search_query']]
        self.db_data["recent"] = [song] + recent[:49]
        item = self.db_data.setdefault("stats", {}).setdefault(song['search_query'], {"song": song, "count": 0})
        item["count"] += 1
        save_data(self.db_data)

    def build_playlist_card(self, parent, name, songs):
        card = RoundedFrame(parent, BG_MAIN, BG_MAIN, radius=16, padx=10, pady=10, cursor="hand2")
        card.pack(side="left", padx=(0, 10), anchor="n")
        cover = tk.Canvas(card, width=150, height=150, bg=BG_MAIN, highlightthickness=0)
        cover.pack()
        cover.photo = ImageTk.PhotoImage(cover_art(name, 150))
        cover.create_image(0, 0, anchor="nw", image=cover.photo)
        tk.Label(card, text=name, font=(UI_FONT, 11, "bold"), bg=BG_MAIN, fg=TEXT_MAIN, anchor="w").pack(anchor="w", pady=(10, 0))
        tk.Label(card, text=f"{len(songs)} song{'s' if len(songs) != 1 else ''}", font=(UI_FONT, 9),
                 bg=BG_MAIN, fg=TEXT_SUB, anchor="w").pack(anchor="w")

        if songs:
            url = songs[0].get('thumbnail') or songs[0].get('thumb_small')
            def work():
                try:
                    pil = make_rounded_pil(fetch_bytes(url), size=(150, 150), radius=9)
                    if pil is None:
                        return
                    def apply():
                        photo = ImageTk.PhotoImage(pil)
                        cover.delete("all")
                        cover.create_image(0, 0, anchor="nw", image=photo)
                        cover.photo = photo
                    self.ui(apply)
                except Exception:
                    pass
            if url:
                IMG_POOL.submit(work)
        self.bind_card(card, lambda: self.change_page(name), normal=BG_MAIN, hover=BG_CARD)

    def build_playlist_page(self, playlist_name):
        songs = self.playlists[playlist_name]
        total = sum(s.get('duration_ms') or 0 for s in songs) // 60000
        length = f"  ·  {total // 60} hr {total % 60} min" if total >= 60 else f"  ·  {total} min" if total else ""
        colour = PLAYLIST_GRADIENTS[sum(map(ord, playlist_name)) % len(PLAYLIST_GRADIENTS)][0]
        first = songs[0] if songs else {}
        self.page_header("Playlist", playlist_name, f"{len(songs)} song{'s' if len(songs) != 1 else ''}{length}",
                         colour=colour, cover=cover_art(playlist_name, 142, 20),
                         art_url=first.get('thumbnail') or first.get('thumb_small'))
        if not songs:
            tk.Label(self.dashboard_frame, text="No songs yet. Search and click '+' to add.", font=self.font_body, bg=BG_MAIN, fg=TEXT_SUB).pack(anchor="w")
            return
        self.playlist_tools(playlist_name, songs)

    # ------------------------------------------
    # ARTIST PAGE
    # ------------------------------------------
    def build_artist_page(self, artist_id, name, gen):
        hdr = tk.Canvas(self.dashboard_frame, height=250, bg=BG_MAIN, highlightthickness=0)
        hdr.pack(fill="x", pady=(0, 10))
        hdr.photos = {}
        bg_photo = ImageTk.PhotoImage(make_gradient((76, 45, 140)))
        hdr.create_image(0, 0, anchor="nw", image=bg_photo, tags="bg")
        hdr.photos["bg"] = bg_photo
        hdr.grad = make_gradient((76, 45, 140))
        def round_header(e=None):
            width = hdr.winfo_width()
            if width > 40:
                shaped = round_corners(hdr.grad.resize((width, 250)), 22)
                hdr.photos["bg"] = ImageTk.PhotoImage(shaped)
                hdr.itemconfig("bg", image=hdr.photos["bg"])
        hdr.round_header = round_header
        hdr.bind("<Configure>", round_header)
        # placeholder circle with the artist's initial until the photo loads
        hdr.create_oval(30, 40, 200, 210, fill=BG_HOVER, outline=ACCENT, width=3)
        hdr.create_text(115, 125, text=(name[:1] or "?").upper(), fill=TEXT_SUB, font=(UI_FONT, 60, "bold"))
        hdr.create_text(230, 78, text="Artist", fill=TEXT_MAIN, anchor="w", font=(UI_FONT, 12, "bold"))
        size = 44 if len(name) <= 14 else 32 if len(name) <= 24 else 24
        hdr.create_text(230, 128, text=name, fill=TEXT_MAIN, anchor="w", font=(UI_FONT, size, "bold"))
        sub = hdr.create_text(230, 180, text="Loading...", fill=TEXT_SUB, anchor="w", font=(UI_FONT, 11))
        self.artist_hdr = {"canvas": hdr, "sub": sub}

        threading.Thread(target=self.fetch_artist, args=(artist_id, name, gen), daemon=True).start()

    def fetch_artist(self, artist_id, name, gen):
        songs, circle, grad, error = [], None, None, None
        try:
            if not artist_id:
                d = itunes_json(f"https://itunes.apple.com/search?term={urllib.parse.quote(name)}&entity=musicArtist&limit=1")
                res = d.get('results', [])
                if res:
                    artist_id = res[0].get('artistId')
                    name = res[0].get('artistName') or name
            seen = set()
            def add(tracks):
                for r in tracks:
                    if r.get('wrapperType') != 'track' or r.get('kind') != 'song':
                        continue
                    s = track_to_song(r)
                    k = s['title'].lower()
                    if k in seen:
                        continue
                    seen.add(k)
                    songs.append(s)
            if artist_id:
                d = itunes_json(f"https://itunes.apple.com/lookup?id={artist_id}&entity=song&limit=50")
                add(d.get('results', []))
            if not songs:   # fallback: plain song search by artist name
                d = itunes_json(f"https://itunes.apple.com/search?term={urllib.parse.quote(name)}&entity=song&limit=30")
                add([t for t in d.get('results', []) if name.lower() in t.get('artistName', '').lower()])
            songs = songs[:20]
            if songs and songs[0].get('thumbnail'):
                data = fetch_bytes(songs[0]['thumbnail'])
                circle = make_circle_pil(data, (170, 170))
                grad = make_gradient(average_color(data))
        except Exception as e:
            error = str(e)
            print(f"Artist load failed: {e}")
        if gen != self.search_gen:
            return
        self.ui(lambda: self.show_artist(songs, circle, grad, gen, error))

    def show_artist(self, songs, circle, grad, gen, error=None):
        if gen != self.search_gen or not self.artist_hdr:
            return
        canvas, sub = self.artist_hdr["canvas"], self.artist_hdr["sub"]
        if grad is not None:
            canvas.grad = grad
            canvas.round_header()
        if circle is not None:
            photo = ImageTk.PhotoImage(circle)
            canvas.create_image(30, 40, anchor="nw", image=photo)
            canvas.photos["circle"] = photo
        if not songs:
            canvas.itemconfig(sub, text="Couldn't load songs. Check your connection." if error else "No songs found.")
            return
        canvas.itemconfig(sub, text=f"{len(songs)} popular songs")
        actions = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
        actions.pack(anchor="w", pady=(10, 0))
        self.make_play_button(actions, lambda: self.play_song_instant(songs[0], 0, songs), size=52).pack(side="left", padx=(0, 14))
        RoundButton(actions, "Shuffle play", lambda: self.shuffle_play(songs), border=BORDER, padx=20, pady=10).pack(side="left", padx=(0, 10))
        RoundButton(actions, "Artist radio", lambda: self.start_radio(songs[0]), border=BORDER, padx=20, pady=10).pack(side="left")
        self.section_label("Popular")
        self.current_results = songs
        self.build_rows_batched(songs, gen, numbered=True)

    # ------------------------------------------
    # SEARCH
    # ------------------------------------------
    def on_search_focus_out(self, event):
        if not self.search_entry.get().strip():
            self.search_entry.insert(0, "What do you want to listen to?")

    def on_search_type(self, event):
        ignored = ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
                   "Tab", "Caps_Lock", "Escape", "Up", "Down", "Left", "Right",
                   "Return", "Home", "End", "Win_L", "Win_R", "Super_L", "Super_R", "Menu")
        if event.keysym in ignored:
            return
        if self.search_timer:
            self.after_cancel(self.search_timer)
        self.search_timer = self.after(SEARCH_DEBOUNCE_MS, self.trigger_search)

    def trigger_search(self, force=False):
        self.search_timer = None
        query = self.search_entry.get().strip()
        if not query or "What do" in query:
            return
        if query == self.last_query and (not force or self.current_results):
            return
        self.show_view(("search", query))

    def begin_search(self, query, gen):
        # keep the search box in sync when arriving here via the back button
        if self.search_entry.get().strip() != query:
            self.search_entry.delete(0, tk.END)
            self.search_entry.insert(0, query)
        self.current_results = []
        tk.Label(self.dashboard_frame, text=f"Results for '{query}'", font=self.font_h1,
                 bg=BG_MAIN, fg=TEXT_MAIN, wraplength=800, justify="left").pack(anchor="w", pady=(0, 10))
        self.status_lbl = tk.Label(self.dashboard_frame, text="Searching...", font=self.font_body, bg=BG_MAIN, fg=TEXT_SUB)
        self.status_lbl.pack(anchor="w")
        threading.Thread(target=self.perform_search, args=(query, gen), daemon=True).start()

    def perform_search(self, query, gen):
        key = query.lower()
        cached = SEARCH_CACHE.get(key)
        error = None
        songs, artists = [], []
        if cached is None:
            try:
                q = urllib.parse.quote(query)
                fut = IMG_POOL.submit(itunes_json, f"https://itunes.apple.com/search?term={q}&entity=musicArtist&limit=6")
                data = itunes_json(f"https://itunes.apple.com/search?term={q}&entity=song&limit=20")
                songs = [track_to_song(t) for t in data.get('results', [])]
                try:
                    adata = fut.result(timeout=12)
                    for a in adata.get('results', []):
                        if a.get('artistId') and a.get('artistName'):
                            artists.append({'name': a['artistName'], 'id': a['artistId']})
                except Exception:
                    pass
                if songs or artists:
                    SEARCH_CACHE[key] = (songs, artists)
            except Exception as e:
                error = str(e)
                print(f"Search failed: {e}")
        else:
            songs, artists = cached

        if gen != self.search_gen:
            return
        self.ui(lambda: self.show_results(songs, artists, gen, error))

    def show_results(self, songs, artists, gen, error=None):
        if gen != self.search_gen:
            return
        try:
            self.status_lbl.destroy()
        except Exception:
            pass
        self.current_results = songs
        if not songs and not artists:
            msg = "Couldn't reach the search service. Check your connection." if error else "No results found."
            tk.Label(self.dashboard_frame, text=msg, font=self.font_body, bg=BG_MAIN, fg=TEXT_SUB).pack(anchor="w")
            return

        # reuse song artwork as the artist photo when we already have it (saves requests)
        art_for = {}
        for s in songs:
            if s.get('artist_id') and s.get('thumbnail'):
                art_for.setdefault(s['artist_id'], s['thumbnail'])

        cards = [{'name': a['name'], 'id': a['id'], 'img': art_for.get(a['id'])} for a in artists[:5]]
        if not cards:   # fall back to the artists behind the song results
            seen = set()
            for s in songs:
                aid = s.get('artist_id')
                if aid and aid not in seen:
                    seen.add(aid)
                    cards.append({'name': s['artist'], 'id': aid, 'img': s.get('thumbnail')})
                if len(cards) >= 5:
                    break

        if cards:
            self.section_label("Artists")
            af = tk.Frame(self.dashboard_frame, bg=BG_MAIN)
            af.pack(anchor="w", fill="x")
            for c in cards:
                self.build_artist_card(af, c['name'], c['id'], img_url=c['img'])
        if songs:
            self.section_label("Songs")
            self.build_rows_batched(songs, gen)

    def build_rows_batched(self, songs, gen, start=0, numbered=False):
        """Build rows a few at a time so the window never freezes."""
        if gen != self.search_gen:
            return
        end = min(start + ROWS_PER_BATCH, len(songs))
        for i in range(start, end):
            self.create_song_row(i, songs[i], songs, numbered)
        if end < len(songs):
            self.after(8, lambda: self.build_rows_batched(songs, gen, end, numbered))

    # ------------------------------------------
    # SONG ROWS
    # ------------------------------------------
    def is_selected(self, idx, source_list):
        return not self.from_queue and self.queue_list is source_list and self.selected_idx == idx

    def paint_row(self, widgets, color):
        for w in widgets:
            try:
                if isinstance(w, RoundedFrame):
                    w.paint(color, ("neon:" + ACCENT) if color == BG_ROW_HOVER
                            else (mix(BG_MAIN, ACCENT, 0.45) if color == BG_ROW_SELECTED else None))
                    w.add_btn.bg_color = w.add_btn.hover_bg = color
                    w.add_btn.configure(bg=color)
                else:
                    w.configure(bg=color)
            except Exception: pass

    def sync_hover(self):
        for idx, (widgets, source_list, _) in list(self.song_rows.items()):
            if widgets[0].winfo_exists() and not self.is_selected(idx, source_list):
                self.paint_row(widgets, BG_ROW_HOVER if pointer_inside(widgets[0]) else BG_MAIN)

    def refresh_highlights(self):
        for idx, (widgets, source_list, title_lbl) in list(self.song_rows.items()):
            sel = self.is_selected(idx, source_list)
            self.paint_row(widgets, BG_ROW_SELECTED if sel else BG_MAIN)
            try: title_lbl.configure(fg=ACCENT_2 if sel else TEXT_MAIN)
            except Exception: pass

    def create_song_row(self, idx, song_data, source_list, numbered=False):
        row = RoundedFrame(self.dashboard_frame, BG_MAIN, BG_MAIN, radius=16, cursor="hand2", padx=6, pady=7)
        row.pack(fill="x", pady=2)
        widgets = [row]

        if numbered:
            num = tk.Label(row, text=str(idx + 1), font=(UI_FONT, 12), bg=BG_MAIN, fg=TEXT_SUB, width=3, anchor="e")
            num.pack(side="left", padx=(6, 0))
            widgets.append(num)

        img_holder = tk.Frame(row, bg=BG_MAIN, width=48, height=48)
        img_holder.pack(side="left", padx=(10, 15))
        img_holder.pack_propagate(False)
        img_lbl = tk.Label(img_holder, bg=BG_MAIN)
        img_lbl.pack(fill="both", expand=True)

        text_frame = tk.Frame(row, bg=BG_MAIN)
        text_frame.pack(side="left", fill="both", expand=True)

        title_lbl = tk.Label(text_frame, text=song_data['title'], font=(UI_FONT, 12, "bold"), bg=BG_MAIN, fg=TEXT_MAIN, anchor="w")
        title_lbl.pack(anchor="w")

        artist_lbl = tk.Label(text_frame, text=song_data['artist'], font=(UI_FONT, 10), bg=BG_MAIN, fg=TEXT_SUB, anchor="w")
        artist_lbl.pack(anchor="w", pady=(2, 0))

        add_btn = SleekIcon(row, "plus", size=16, fg=TEXT_DIM, bg=BG_MAIN, hover_bg=BG_HOVER)
        add_btn.pack(side="right", padx=15)
        row.add_btn = add_btn
        add_btn.bind("<Button-1>", lambda e, s=song_data: self.show_add_menu(e, s))

        liked_now = self.is_liked(song_data)
        heart = tk.Label(row, text="♥" if liked_now else "♡", font=(UI_FONT, 13), bg=BG_MAIN,
                         fg=ACCENT_3 if liked_now else TEXT_DIM, cursor="hand2")
        heart.pack(side="right", padx=(0, 2))
        def like_row(e, s=song_data, hb=heart):
            now = self.like_song(s)
            try:
                hb.configure(text="♥" if now else "♡", fg=ACCENT_3 if now else TEXT_DIM)
            except tk.TclError:
                pass
            return "break"

        dur = fmt_ms(song_data.get('duration_ms'))
        dur_lbl = None
        if dur:
            dur_lbl = tk.Label(row, text=dur, font=(UI_FONT, 10), bg=BG_MAIN, fg=TEXT_SUB)
            dur_lbl.pack(side="right", padx=(0, 10))

        widgets += [img_holder, img_lbl, text_frame, title_lbl, artist_lbl, heart]
        if dur_lbl:
            widgets.append(dur_lbl)

        def on_enter(e):
            if not self.dashboard_scroll.scrolling and not self.is_selected(idx, source_list):
                self.paint_row(widgets, BG_ROW_HOVER)
        def on_leave(e):
            def check():             # wait until Tk has finished moving things
                if row.winfo_exists() and not pointer_inside(row) and not self.is_selected(idx, source_list):
                    self.paint_row(widgets, BG_MAIN)
            self.after_idle(check)
        def on_click(e):
            self.play_song_instant(song_data, idx, source_list)

        for w in widgets:
            w.bind("<Enter>", on_enter)
            w.bind("<Leave>", on_leave)
            if w is not artist_lbl:
                w.bind("<Button-1>", on_click)

        # clicking the artist name opens the artist page (underline on hover, like Spotify)
        artist_lbl.bind("<Enter>", lambda e: artist_lbl.configure(font=(UI_FONT, 10, "underline"), fg=TEXT_MAIN), add="+")
        artist_lbl.bind("<Leave>", lambda e: artist_lbl.configure(font=(UI_FONT, 10), fg=TEXT_SUB), add="+")
        artist_lbl.bind("<Button-1>", lambda e, s=song_data: self.after(
            10, lambda: self.open_artist(s.get('artist_id'), s.get('artist'))))

        for w in widgets:
            w.bind("<Button-3>", lambda e, s=song_data: self.show_add_menu(e, s))
        view = self.current_view
        if view and view[0] == "playlist" and source_list is self.playlists.get(view[1]):
            def on_right(e, name=view[1]):
                menu = tk.Menu(self, tearoff=0, bg=BG_CARD, fg=TEXT_MAIN, activebackground=ACCENT, activeforeground="white")
                song = self.playlists[name][idx]
                menu.add_command(label="Play next", command=lambda: self.enqueue(song, front=True))
                menu.add_command(label="Add to queue", command=lambda: self.enqueue(song))
                menu.add_command(label="Go to artist", command=lambda: self.go_to_artist(song))
                menu.add_command(label="Start artist radio", command=lambda: self.start_radio(song))
                menu.add_separator()
                menu.add_command(label="Remove from this playlist", command=lambda: self.remove_song(name, idx))
                try: menu.tk_popup(e.x_root, e.y_root)
                finally: menu.grab_release()
            for w in widgets:
                w.bind("<Button-3>", on_right)

        if source_list is self.user_queue:
            def on_queue_menu(e, i=idx):
                menu = tk.Menu(self, tearoff=0, bg=BG_CARD, fg=TEXT_MAIN, activebackground=ACCENT, activeforeground="white")
                for text, move in (("Move up", -1), ("Move down", 1), ("Move to top", "top"), ("Remove from queue", None)):
                    menu.add_command(label=text, command=lambda m=move: self.edit_queue(i, m))
                try: menu.tk_popup(e.x_root, e.y_root)
                finally: menu.grab_release()
            for w in widgets:
                w.bind("<Button-3>", on_queue_menu)

        heart.bind("<Button-1>", like_row)      # the heart likes the song instead of playing it

        self.song_rows[idx] = (widgets, source_list, title_lbl)
        if self.is_selected(idx, source_list):
            self.paint_row(widgets, BG_ROW_SELECTED)
            title_lbl.configure(fg=ACCENT_2)

        self.load_row_image(song_data.get('thumb_small') or song_data.get('thumbnail'), img_lbl)

    def load_row_image(self, url, label):
        if not url:
            return
        cached = ROW_IMG_CACHE.get(url)
        if cached is not None:
            self.apply_row_image(label, cached)
            return

        def work():
            try:
                data = fetch_bytes(url)
                pil = make_rounded_pil(data, size=(48, 48), radius=10)
                if pil is not None:
                    ROW_IMG_CACHE[url] = pil
                    self.ui(lambda: self.apply_row_image(label, pil))
            except Exception:
                pass
        IMG_POOL.submit(work)

    def apply_row_image(self, label, pil):
        try:
            if not label.winfo_exists():
                return
            photo = ImageTk.PhotoImage(pil)
            label.config(image=photo)
            label.image = photo
        except tk.TclError:
            pass

    # ------------------------------------------
    # PLAYBACK
    # ------------------------------------------
    def update_play_icon(self, state="play"):
        c = self.play_btn_canvas
        c.delete("all")
        if not hasattr(self, "play_discs"):
            self.play_discs = {}
        symbol = {"pause": "pause", "buffering": "dots"}.get(state, "play")
        if symbol not in self.play_discs:
            self.play_discs[symbol] = ImageTk.PhotoImage(disc_art(40, ACCENT, ACCENT_2, symbol))
        c.create_image(24, 24, image=self.play_discs[symbol])

    def toggle_play(self):
        if self.resume_pending and self.selected_song:
            if self.resume_position > 5000:
                self.pending_seek = (self.selected_song['search_query'], self.resume_position)
            self.play_song_instant(self.selected_song, 0, [self.selected_song])
            return
        if not self.selected_song or not player or not self.current_stream_url:
            return
        self.stop_game()
        if self.is_playing:
            player.pause(); self.is_playing = False; self.update_play_icon("play")
            self.push_presence(paused=True)
        else:
            player.play(); self.is_playing = True; self.update_play_icon("pause")
            self.after(300, self.push_presence)

    def try_stream(self, song, token, mode):
        """True if audio actually started with this attempt."""
        query = song['search_query']
        try:
            stream_url = get_stream_url(query, song.get('duration_ms'), mode)
            if token != self.play_token:
                return False
            media = instance.media_new(stream_url)
            agent = STREAM_HEADERS.get(stream_url, {}).get('User-Agent')
            if agent:       # present ourselves the same way as when the link was issued
                media.add_option(f":http-user-agent={agent}")
            player.set_media(media)
            player.play()
            player.audio_set_volume(0)
            self.current_stream_url = stream_url
            for _ in range(60):
                time.sleep(0.25)
                if token != self.play_token:
                    return False
                state = player.get_state()
                if state == vlc.State.Playing:
                    return True
                if state in (vlc.State.Error, vlc.State.Ended):
                    break
            play_log(f"{mode} didn't play '{query}' (VLC state: {player.get_state()})")
        except Exception as e:
            play_log(f"{mode} failed for '{query}': {e}")
        if token == self.play_token:
            STREAM_CACHE.pop(query, None)
            player.stop()
            self.current_stream_url = None
        return False

    def load_and_play(self, song, token):
        try:
            play_log(f"Playing '{song['search_query']}' with yt-dlp {yt_dlp.version.__version__}, "
                     f"deno found: {os.path.exists(deno_path)}")
            started = False
            for number, mode in enumerate(play_modes()):
                if number or mode == "download":
                    text = "Downloading audio..." if mode == "download" else "Trying to stream..."
                    self.ui(lambda t=text: token == self.play_token and self.artist_label.config(text=t))
                started = self.try_stream(song, token, mode)
                if started:
                    PLAY_STATE["download_first"] = mode == "download"
                if started or token != self.play_token:
                    break

            if token != self.play_token:
                return

            if started:
                def on_started():
                    if token != self.play_token:
                        return
                    self.is_playing = True
                    self.fade_in(token, delay=3750 if token == self.wake_token else 50)
                    self.apply_sound()
                    if song['search_query'] not in LYRICS_CACHE:
                        self.request_lyrics(song)
                    if self.pending_seek and self.pending_seek[0] == song['search_query']:
                        player.set_time(int(self.pending_seek[1]))
                    self.pending_seek = None
                    self.update_play_icon("pause")
                    self.artist_label.config(text=song.get('artist', 'Unknown Artist'))
                    self.push_presence()
                    self.after(2000, lambda: self.push_presence() if token == self.play_token and self.is_playing else None)
                    self.prefetch_next()
                self.ui(on_started)
            else:
                STREAM_CACHE.pop(song['search_query'], None)
                def on_fail():
                    self.update_play_icon("play")
                    why = re.sub(r"\x1b\[[0-9;]*m|ERROR:\s*|\[youtube\]\s*", "", LAST_PLAY_PROBLEM[0]).strip()
                    self.artist_label.config(text=("Couldn't play: " + why[:70]) if why else "Error: Couldn't play. See play log.")
                self.ui(on_fail)

        except Exception as e:
            print(f"Playback error: {e}")
            if token == self.play_token:
                def on_err():
                    self.update_play_icon("play")
                    self.artist_label.config(text="Error: Failed to extract stream.")
                self.ui(on_err)

    def pick_next(self):
        n = len(self.queue_list)
        if self.shuffle and n > 1:
            return random.choice([i for i in range(n) if i != self.selected_idx])
        return (self.selected_idx + 1) % n

    def prefetch_next(self):
        if self.user_queue:
            upcoming = self.user_queue[0]
        elif self.queue_list:
            self.next_idx = self.pick_next()
            upcoming = self.queue_list[self.next_idx]
        else:
            return
        query, duration = upcoming['search_query'], upcoming.get('duration_ms')
        if query in STREAM_CACHE:
            return
        def work():
            try:
                get_stream_url(query, duration)
            except Exception:
                pass
        PREFETCH_POOL.submit(work)

    def play_song_instant(self, song_data, idx, source_list, going_back=False):
        if source_list is self.user_queue:
            self.user_queue.pop(idx)
            self.play_queued(song_data)
            if self.current_view == ("queue",):
                self.show_view(("queue",), push=False)
            return
        if source_list is not None:
            self.from_queue = False
        self.stop_game()
        self.resume_pending = False
        self.play_token += 1
        token = self.play_token

        if source_list is not None:     # None = a queued song; keep our place in the list
            if source_list is not self.queue_list:
                self.history = []
            elif not going_back and self.selected_idx >= 0:
                self.history = (self.history + [self.selected_idx])[-100:]
            self.queue_list = source_list
            self.selected_idx = idx
        self.next_idx = None
        self.selected_song = song_data
        self.art_bytes = None
        self.art_version += 1
        self.update_like_button()
        self.remember_search()
        self.remember_song(song_data)
        self.refresh_highlights()

        t = song_data['title']
        self.title_label.config(text=ellipsize(t, 30))
        self.root.title(f"{song_data['title']} · {song_data.get('artist', '')} | Kura")
        self.stop_audio()
        self.progress_slider.draw()
        self.update_play_icon("buffering")
        self.artist_label.config(text="Buffering...")

        art_url = song_data.get('thumb_small') or song_data.get('thumbnail')
        if art_url:
            threading.Thread(target=self.load_thumbnail, args=(art_url, token), daemon=True).start()
        else:
            self.set_album_art(None)
            threading.Thread(target=self.fill_art_and_load, args=(song_data, token), daemon=True).start()
        threading.Thread(target=self.load_and_play, args=(song_data, token), daemon=True).start()

    def play_queued(self, song):
        self.from_queue = True
        self.play_song_instant(song, None, None)

    def play_next(self):
        if self.user_queue:
            self.play_queued(self.user_queue.pop(0))
            if self.current_view == ("queue",):
                self.show_view(("queue",), push=False)
            return
        if not self.queue_list: return
        idx = self.next_idx
        if idx is None or idx >= len(self.queue_list):
            idx = self.pick_next()
        self.play_song_instant(self.queue_list[idx], idx, self.queue_list)

    def play_previous(self):
        if not self.queue_list: return
        if self.from_queue and self.selected_idx >= 0:
            idx = self.selected_idx % len(self.queue_list)
        elif self.shuffle and self.history:
            idx = self.history.pop()
        else:
            idx = (self.selected_idx - 1) % len(self.queue_list)
        self.play_song_instant(self.queue_list[idx], idx, self.queue_list, going_back=True)

    def on_track_end(self):
        if self.sleep_end:
            self.sleep_end = False
            self.sleep_btn.configure(text="SLEEP", fg=TEXT_SUB)
            self.stop_audio()
            self.toast("Sleep timer: good night")
            return
        if self.repeat_mode == "one" and self.selected_song:
            if self.from_queue:
                self.play_queued(self.selected_song)
            else:
                self.play_song_instant(self.selected_song, self.selected_idx, self.queue_list, going_back=True)
        elif (self.autoplay and self.selected_song and self.queue_list and not self.user_queue
              and not self.shuffle and self.selected_idx >= len(self.queue_list) - 1):
            self.continue_autoplay()
        elif self.repeat_mode == "off" and not self.user_queue and not self.shuffle and self.selected_idx >= len(self.queue_list) - 1:
            self.stop_audio()
        else:
            self.play_next()

    def stop_audio(self):
        if player: player.stop()
        self.is_playing = False
        self.current_stream_url = None
        self.update_play_icon("play")
        self.progress_slider.set_value(0); self.time_lbl.config(text="0:00"); self.dur_lbl.config(text="0:00")

    def on_progress_change(self, value):
        if self.current_stream_url and player:
            player.set_position(value)
            self.after(500, self.push_presence)

    def on_volume_change(self, value):
        self.wake_token = None
        self.current_volume = value
        self.is_muted = False
        if player: player.audio_set_volume(int(value * 100))
        self.vol_icon.icon_type = "volume"
        self.vol_icon.draw_icon()

    def toggle_mute(self):
        if self.is_muted:
            self.is_muted = False
            if player: player.audio_set_volume(int(self.current_volume * 100))
            self.vol_slider.set_value(self.current_volume)
            self.vol_icon.icon_type = "volume"
        else:
            self.is_muted = True
            if player: player.audio_set_volume(0)
            self.vol_slider.set_value(0)
            self.vol_icon.icon_type = "mute"
        self.vol_icon.draw_icon()

    def format_time(self, ms):
        if not ms or ms < 0: return "0:00"
        s = int(ms / 1000)
        return f"{s // 60}:{s % 60:02d}"

    def load_thumbnail(self, url, token):
        if not url:
            return
        try:
            data = fetch_bytes(url)
            img = Image.open(io.BytesIO(data)).convert("RGB")
            img = ImageOps.fit(img, (64, 64), Image.Resampling.LANCZOS)
            try:
                large = fetch_bytes(url.replace('100x100bb', '400x400bb'))
            except Exception:
                large = data
            def apply():
                if token != self.play_token:
                    return
                self.art_bytes = large
                self.art_version += 1
                glow = "#%02x%02x%02x" % tuple(min(255, int(c * 1.7)) for c in average_color(large))
                self.art_ring = glow
                self.set_album_art(img)
                self.paint_glow()
            self.ui(apply)
        except Exception:
            pass

    def animate_track_change(self):
        """Title and artist slide in and fade up when a new track starts."""
        self.title_anim = token = getattr(self, "title_anim", 0) + 1
        def step(i=0):
            if token != self.title_anim:
                return
            t = 1 - (1 - i / 10) ** 3
            try:
                self.title_label.configure(fg=mix(BG_PLAYER, TEXT_MAIN, t))
                self.artist_label.configure(fg=mix(BG_PLAYER, TEXT_SUB, t))
                shift = (int(18 * (1 - t)), 0)
                self.title_label.pack_configure(padx=shift)
                self.artist_label.pack_configure(padx=shift)
            except tk.TclError:
                return
            if i < 10:
                self.after(18, lambda: step(i + 1))
        step()

    def set_album_art(self, art, animate=True):
        self.art_small = art
        final = framed_art(art, self.art_ring).convert("RGBA")
        self.art_anim = token = getattr(self, "art_anim", 0) + 1
        def show(img):
            photo = ImageTk.PhotoImage(img)
            self.art_label.config(image=photo)
            self.art_label.image = photo
        if art is None or not animate:
            show(final)
            return
        blank = Image.new("RGBA", final.size, hex_rgb(BG_PLAYER) + (255,))
        def step(i=0):
            if token != self.art_anim:
                return
            t = 1 - (1 - i / 8) ** 3
            show(Image.blend(blank, final, t))
            if i < 8:
                self.after(20, lambda: step(i + 1))
        step()

    def track_listening(self):
        """Called twice a second while the app is open."""
        if not self.is_playing:
            return
        days = self.db_data.setdefault("listen", {})
        today = datetime.date.today().isoformat()
        days[today] = days.get(today, 0) + 0.5
        self.save_ticks += 1
        if self.save_ticks >= 30:
            self.save_ticks = 0
            self.save_session()

    def glide_progress(self):
        """VLC reports time in coarse steps, so estimate the position in between."""
        try:
            if self.is_playing and player and self.current_stream_url:
                length, raw, now = player.get_length(), player.get_time(), time.monotonic()
                if raw != self.clock[0]:
                    self.clock = (raw, now)
                if length > 0:
                    extra = min(1000, (now - self.clock[1]) * 1000 * self.speed)
                    self.progress_slider.set_value((raw + extra) / length)
            else:
                self.clock = (-1, 0.0)
        except Exception as e:
            print(f"Progress error: {e}")
        self.after(60, self.glide_progress)

    def update_player_state(self):
        try:
            self.track_listening()
            if self.is_playing and player and self.current_stream_url:
                length = player.get_length()
                cur = player.get_time()

                if length > 0:
                    t = self.format_time(cur)
                    d = self.format_time(length)
                    if self.time_lbl.cget("text") != t: self.time_lbl.config(text=t)
                    if self.dur_lbl.cget("text") != d: self.dur_lbl.config(text=d)

                state = player.get_state()
                if state == vlc.State.Ended:
                    self.is_playing = False
                    self.on_track_end()
                elif state == vlc.State.Error:
                    self.is_playing = False
                    self.update_play_icon("play")
                    self.artist_label.config(text="Error: Playback failed.")
        except Exception as e:
            print(f"Player state error: {e}")
        self.after(500, self.update_player_state)

if __name__ == "__main__":
    if IS_WIN:
        try:
            import ctypes
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    boost_priority()
    apply_theme("Kura")

    root = tk.Tk()
    root.withdraw()
    root.title("Kura")
    fit_window(root)
    _ax, _ay, _aw, _ah = work_area(root)
    root.minsize(min(1100, _aw - 20), min(700, _ah - 50))     # the layout is squashed below this
    root.configure(bg=BG_APP)

    try:
        if sys.platform == "win32":      # so the taskbar shows Kura's icon, not Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Kura.Player")
        icon_path = os.path.join(app_dir, "kura.ico")
        if IS_WIN and os.path.exists(icon_path):
            root.iconbitmap(default=icon_path)
        elif not IS_WIN:
            png = next((p for p in (os.path.join(app_dir, "icon.png"), os.path.join(app_dir, "..", "Resources", "icon.png"))
                        if os.path.exists(p)), None)
            if png:
                root._kura_icon = tk.PhotoImage(file=png)
                root.iconphoto(True, root._kura_icon)
    except Exception as e:
        print(f"Icon not set: {e}")

    def start_app():
        root.deiconify()
        app = MainApp(root, root)

        def on_close():
            try:
                app.save_session()
            except Exception as e:
                print(f"Session save error: {e}")
            try:
                app.rpc.close()
            except Exception:
                pass
            if player:
                try: player.stop()
                except Exception: pass
            root.destroy()

        root.protocol("WM_DELETE_WINDOW", on_close)
        app.close_app = on_close
        root.after(80, app.start_window)

    splash = SplashScreen(root, on_complete=start_app)
    root.mainloop()