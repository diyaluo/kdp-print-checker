#!/usr/bin/env python3
"""用视觉模型验收 gig 配图（vision_analyze 的 Gemini 通道坏，走 fun-codex gpt 通道）。

用法：env -u PYTHONPATH <venv>/python3 see_gig.py img1.png img2.png img3.png
"""
import base64
import io
import json
import sys
import urllib.request

import yaml
from PIL import Image

CFG = yaml.safe_load(open("/root/.hermes/config.yaml"))
FKEY = [p["api_key"] for p in CFG["custom_providers"] if p.get("name") == "fun-codex"][0]
MODEL = "gpt-6.2-astra"

PROMPT = """These are three Fiverr gig images (1280x769) for a service that checks book interior PDFs against Amazon KDP print specifications.

For EACH image, answer briefly:
(1) What does the image show? (one sentence, verify it matches: IMG1 = side-by-side margin comparison, IMG2 = terminal-style report output, IMG3 = table of margin rules)
(2) Is any text cut off, clipped at an edge, overlapping, or unreadable? yes/no — if yes, say exactly which text.
(3) Is the hierarchy clear — headline readable first, then the supporting detail? yes/no
(4) Any visual defect: misaligned elements, overlapping blocks, awkward empty space, wrong-looking proportions? describe or "none"
(5) Would this read as professionally designed to a Fiverr buyer scrolling a list of gigs? yes/no + one reason

Answer as "IMG1: ... / IMG2: ... / IMG3: ..." with no extra prose."""


def b64(path, maxw=1100):
    im = Image.open(path).convert("RGB")
    if im.width > maxw:
        im = im.resize((maxw, int(im.height * maxw / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode()


def ask(paths):
    content = [{"type": "text", "text": PROMPT}]
    for p in paths:
        content.append({"type": "image_url",
                        "image_url": {"url": "data:image/jpeg;base64," + b64(p)}})
    body = json.dumps({"model": MODEL, "max_tokens": 1400,
                       "messages": [{"role": "user", "content": content}]}).encode()
    req = urllib.request.Request("https://api.apikey.fan/v1/chat/completions", data=body,
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + FKEY})
    d = json.loads(urllib.request.urlopen(req, timeout=240).read())
    return d["choices"][0]["message"]["content"]


if __name__ == "__main__":
    print(ask(sys.argv[1:]))
