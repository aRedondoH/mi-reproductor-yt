# -*- coding: utf-8 -*-
"""
Created on Fri Dec 11 08:49:09 2026

@author: Arh
"""

import os
from PIL import Image, ImageDraw, ImageFont

os.makedirs("assets", exist_ok=True)
img = Image.new("RGBA", (1024, 1024), (18, 18, 18, 255))
draw = ImageDraw.Draw(img)
draw.rounded_rectangle([40, 40, 984, 984], radius=200, fill=(24, 24, 28, 255), outline=(60, 60, 70, 255), width=12)

try:
    font_ar = ImageFont.truetype("arialbd.ttf", 460)
    font_sub = ImageFont.truetype("arialbd.ttf", 110)
except Exception:
    font_ar = font_sub = ImageFont.load_default()

draw.text((195, 160), "A", fill=(229, 57, 53, 255), font=font_ar)
draw.text((515, 160), "R", fill=(33, 150, 243, 255), font=font_ar)
draw.rounded_rectangle([180, 680, 844, 830], radius=30, fill=(255, 255, 255, 255))
draw.text((275, 705), "PLAYER", fill=(0, 0, 0, 255), font=font_sub)

img.save("assets/icon.png")
