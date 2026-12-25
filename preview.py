#!/usr/bin/env python3
"""Draws the player with example content, without a Kindle.

By Toni Willberg.

    python3 -m pip install pillow
    python3 preview.py            writes docs/player.png
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "kindle-spotify"))
import player  # noqa: E402

player.FONTS = os.path.join(HERE, "tests", "fonts")
page = player.Page()
page.update(player.EXAMPLE)
target = os.path.join(HERE, "docs", "player.png")
page.img.save(target)
print("Wrote", target)
