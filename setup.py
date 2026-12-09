import os
import sys
from importlib.util import find_spec
from cx_Freeze import setup, Executable

if not os.path.exists("deno.exe"):
    sys.exit("Put deno.exe in the same folder as setup.py, then build again.")

# VLC is copied from this PC into the installer, so other PCs don't need it
VLC_DIR = r"C:\Program Files\VideoLAN\VLC"
if sys.maxsize <= 2**32:
    sys.exit("Use 64-bit Python to build with 64-bit VLC.")
vlc_files = []
for name in ("libvlc.dll", "libvlccore.dll", "plugins"):
    source = os.path.join(VLC_DIR, name)
    if not os.path.exists(source):
        sys.exit(f"64-bit VLC not found: {source} is missing. Install VLC 64-bit, then build again.")
    vlc_files.append((source, "vlc/" + name))
for name in ("COPYING.txt", "AUTHORS.txt"):       # VLC's licence goes along with it
    source = os.path.join(VLC_DIR, name)
    if os.path.exists(source):
        vlc_files.append((source, "vlc/" + name))

# To use your own picture, save it as icon.png in this folder (square works best, 512 px or bigger is ideal)
def build_icon(source="icon.png", target="kura.ico"):
    """Smooth icon: every size is drawn on its own from the big picture, with anti-aliased rounded corners."""
    import io, struct
    from PIL import Image, ImageDraw, ImageOps
    picture = ImageOps.exif_transpose(Image.open(source)).convert("RGBA")
    side = max(picture.size)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(picture, ((side - picture.width) // 2, (side - picture.height) // 2))
    frames = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        scale = 8                                              # draw the corner mask big, then shrink it: smooth edge
        mask = Image.new("L", (size * scale, size * scale), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, size * scale - 1, size * scale - 1),
                                               radius=int(size * scale * 0.22), fill=255)
        mask = mask.resize((size, size), Image.Resampling.LANCZOS)
        art = square.resize((size, size), Image.Resampling.LANCZOS)
        alpha = Image.composite(art.getchannel("A"), Image.new("L", (size, size), 0), mask)
        art.putalpha(alpha)
        data = io.BytesIO()
        art.save(data, "PNG")
        frames.append((size, data.getvalue()))
    out = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    body = b""
    for size, png in frames:
        out += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), offset + len(body))
        body += png
    with open(target, "wb") as f:
        f.write(out + body)

if os.path.exists("icon.png"):
    build_icon()
if not os.path.exists("kura.ico"):
    sys.exit("Put kura.ico (or icon.png) in the same folder as setup.py.")

packages = ["tkinter", "yt_dlp", "PIL"]
packages += [name for name in ("yt_dlp_ejs", "pypresence", "certifi") if find_spec(name)]

setup(
    name="Kura",
    version="3.22.0",          # raise this each time you release a new installer
    description="Kura music player",
    options={
        "build_exe": {
            "packages": packages,
            "includes": ["vlc"],
            "include_files": [("deno.exe", "deno.exe"), ("kura.ico", "kura.ico")] + vlc_files,
            "include_msvcr": True,
        },
        "bdist_msi": {
            # keep this ID the same forever, so a new installer replaces the old version
            "upgrade_code": "{7D2B6C1E-4F3A-4B8D-9E21-5A6C0F9B3D47}",
            "initial_target_dir": r"[LocalAppDataFolder]Programs\Kura",
            "all_users": False,
            "install_icon": "kura.ico",     # shown in Windows' list of installed apps
        },
    },
    executables=[Executable("kura.py", base="gui", target_name="Kura.exe", icon="kura.ico",
                            shortcut_name="Kura", shortcut_dir="DesktopFolder")],
)
