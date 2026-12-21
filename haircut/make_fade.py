#!/usr/bin/env python3
"""Give the person in me.jpg the low fade from fade.jpg using an AI image-edit model.

Usage:
  python3 make_fade.py                 # attempt 1 -> me_low_fade_v1.png (+ me_low_fade.png, compare.png)
  python3 make_fade.py --try 2 --extra "Keep the face exactly as in Image 1."

Needs GEMINI_API_KEY (preferred) or OPENAI_API_KEY. Model can be overridden with
GEMINI_IMAGE_MODEL / OPENAI_IMAGE_MODEL.
"""
import argparse, base64, io, json, os, shutil, sys, urllib.request
from pathlib import Path
from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
ME, REF = HERE / "me.jpg", HERE / "fade.jpg"

PROMPT = """Image 1 is the person to edit. Image 2 is the haircut reference. Give the person in Image 1 the exact low fade from Image 2:
- Same fade height: it starts at the same spot relative to the ears, temples and nape as in Image 2.
- Same shortest length at the bottom (skin or stubble, matching Image 2) and the same smooth blend up into longer hair. No harsh lines unless Image 2 has them.
- Same edges as Image 2: hairline at the forehead and temples, sideburns, outline around the ears, neckline shape.
- Top: keep Image 1's own hair on top, blended naturally into the fade.
- Keep Image 1's natural hair color and texture, not Image 2's.
Change nothing else in Image 1: same face and identity, expression, skin, eyebrows, ears, head shape, clothes, background, lighting, camera angle, framing and resolution. Photorealistic, like a fresh barbershop cut, with natural scalp showing through the shortest part."""


def jpeg_bytes(path):
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=95)
    return buf.getvalue()


def post(url, body, headers):
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"API error {e.code}: {e.read().decode()[:2000]}")


def gemini(prompt):
    model = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
    parts = [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(jpeg_bytes(p)).decode()}}
             for p in (ME, REF)]  # me.jpg first
    body = {"contents": [{"parts": parts + [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["IMAGE"]}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    resp = post(url, json.dumps(body).encode(),
                {"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    for part in resp.get("candidates", [{}])[0].get("content", {}).get("parts", []):
        data = part.get("inline_data") or part.get("inlineData")
        if data:
            return base64.b64decode(data["data"])
    sys.exit(f"No image in Gemini response: {json.dumps(resp)[:2000]}")


def openai(prompt):
    model = os.environ.get("OPENAI_IMAGE_MODEL", "gpt-image-1")
    boundary = "----fadeboundary"
    fields = [("model", model), ("prompt", prompt), ("input_fidelity", "high"), ("size", "auto")]
    out = io.BytesIO()
    for k, v in fields:
        out.write(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for p in (ME, REF):  # me.jpg first
        out.write(f'--{boundary}\r\nContent-Disposition: form-data; name="image[]"; filename="{p.name}"\r\n'
                  f"Content-Type: image/jpeg\r\n\r\n".encode() + jpeg_bytes(p) + b"\r\n")
    out.write(f"--{boundary}--\r\n".encode())
    resp = post("https://api.openai.com/v1/images/edits", out.getvalue(),
                {"Content-Type": f"multipart/form-data; boundary={boundary}",
                 "Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"})
    return base64.b64decode(resp["data"][0]["b64_json"])


def compare(result_path):
    imgs = [ImageOps.exif_transpose(Image.open(p)).convert("RGB") for p in (ME, result_path, REF)]
    h = 1000
    imgs = [im.resize((round(im.width * h / im.height), h), Image.LANCZOS) for im in imgs]
    gap = 20
    sheet = Image.new("RGB", (sum(im.width for im in imgs) + gap * 4, h + gap * 2), "white")
    x = gap
    for im in imgs:
        sheet.paste(im, (x, gap))
        x += im.width + gap
    sheet.save(HERE / "compare.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--try", dest="n", type=int, default=1)
    ap.add_argument("--extra", default="", help="extra correction appended to the prompt on retries")
    a = ap.parse_args()
    prompt = PROMPT + ("\n" + a.extra if a.extra else "")
    if os.environ.get("GEMINI_API_KEY"):
        png = gemini(prompt)
    elif os.environ.get("OPENAI_API_KEY"):
        png = openai(prompt)
    else:
        sys.exit("Set GEMINI_API_KEY or OPENAI_API_KEY.")
    out = HERE / f"me_low_fade_v{a.n}.png"
    img = Image.open(io.BytesIO(png)).convert("RGB")
    # Same resolution as me.jpg
    img = img.resize(ImageOps.exif_transpose(Image.open(ME)).size, Image.LANCZOS)
    img.save(out)
    shutil.copy(out, HERE / "me_low_fade.png")
    compare(HERE / "me_low_fade.png")
    print(f"saved {out.name}, me_low_fade.png, compare.png")


if __name__ == "__main__":
    main()
