#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""make-icns.py PICTURE.png OUT.icns: a macOS icon from a square PNG of 1024 pixels. Needs Pillow."""
import io
import struct
import sys

from PIL import Image

# Four-character type and pixels. Not 16 and 32 pixels at 1x (icp4, icp5): old formats for those sizes; macOS scales down for them.
SIZES = ((b"ic11", 32), (b"ic12", 64), (b"ic07", 128), (b"ic13", 256), (b"ic08", 256), (b"ic14", 512), (b"ic09", 512),
         (b"ic10", 1024))

picture = Image.open(sys.argv[1]).convert("RGBA")
if picture.size != (1024, 1024):
    sys.exit(f"{sys.argv[1]} is {picture.size[0]}x{picture.size[1]}, not 1024x1024")
icons = b""
for kind, size in SIZES:
    # RGBa is premultiplied, so transparent pixels don't darken the edges.
    scaled = picture.convert("RGBa").resize((size, size), Image.Resampling.LANCZOS).convert("RGBA") if size < 1024 else picture
    data = io.BytesIO()
    scaled.save(data, "PNG", optimize=True)
    icons += kind + struct.pack(">I", 8 + data.tell()) + data.getvalue()
with open(sys.argv[2], "wb") as f:
    f.write(b"icns" + struct.pack(">I", 8 + len(icons)) + icons)
