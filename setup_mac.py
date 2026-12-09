"""Builds Kura.app and a .dmg on a Mac:  python3 setup_mac.py bdist_dmg
Run it through build_mac.sh, which prepares everything this file needs."""
import os
import sys
from importlib.util import find_spec
from cx_Freeze import setup, Executable

VERSION = "3.22.0"


def build_icns(source="icon.png", target="kura.icns"):
    """Rounded-corner Mac icon (all sizes) made from icon.png."""
    from PIL import Image, ImageDraw
    big = 1024
    art = Image.open(source).convert("RGBA")
    side = min(art.size)
    art = art.crop(((art.width - side) // 2, (art.height - side) // 2,
                    (art.width + side) // 2, (art.height + side) // 2))
    pad = 100                                   # Mac icons leave a margin around the shape
    inner = big - pad * 2
    art = art.resize((inner, inner), Image.Resampling.LANCZOS)
    mask = Image.new("L", (inner * 4, inner * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, inner * 4 - 1, inner * 4 - 1), radius=int(inner * 4 * 0.225), fill=255)
    art.putalpha(mask.resize((inner, inner), Image.Resampling.LANCZOS))
    canvas = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    canvas.alpha_composite(art, (pad, pad))
    canvas.save(target, format="ICNS")


if not os.path.exists("icon.png") and os.path.exists("kura.png"):
    import shutil
    shutil.copyfile("kura.png", "icon.png")
if not os.path.exists("icon.png") and os.path.exists("kura.ico"):
    from PIL import Image
    with Image.open("kura.ico") as ico:        # no icon.png? use the biggest picture inside kura.ico
        best = max(ico.ico.sizes()) if hasattr(ico, "ico") else ico.size
        ico.size = best
        ico.convert("RGBA").save("icon.png")
if not os.path.exists("icon.png"):
    sys.exit("Put icon.png (your logo) in the same folder as setup_mac.py.")
if not os.path.exists("deno"):
    sys.exit("The 'deno' file is missing. Run build_mac.sh, it downloads it for you.")
build_icns()

packages = ["tkinter", "yt_dlp", "PIL"]
packages += [name for name in ("yt_dlp_ejs", "pypresence", "certifi") if find_spec(name)]

setup(
    name="Kura",
    version=VERSION,
    description="Kura music player",
    options={
        "build_exe": {
            "packages": packages,
            "includes": ["vlc"],
            "include_files": [("deno", "deno"), ("icon.png", "icon.png")],
        },
        "bdist_mac": {
            "bundle_name": "Kura",
            "iconfile": "kura.icns",
            "codesign_identity": "-",           # ad-hoc signature: Apple Silicon Macs refuse to run unsigned apps
            "codesign_deep": True,
            "plist_items": [
                ("CFBundleDisplayName", "Kura"),
                ("CFBundleShortVersionString", VERSION),
                ("NSHighResolutionCapable", True),
                ("LSMinimumSystemVersion", "11.0"),
            ],
        },
        "bdist_dmg": {
            "volume_label": "Kura",
            "applications_shortcut": True,
        },
    },
    executables=[Executable("kura.py", base="gui", target_name="Kura")],
)
