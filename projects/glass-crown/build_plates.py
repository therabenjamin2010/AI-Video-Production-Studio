"""Build 20 cohesive 1280x720 cinematic plates for GLASS CROWN.

Uses the 4 real photorealistic stills + hand-free prop crop from act1_binder_betrayal,
applying color grading, atmospheric rain/vignette, split-screen diptychs, and
bespoke corporate-thriller UI/evidence plates (board vote, forensic ledger,
encrypted cliffhanger call).
"""
from __future__ import annotations

import math
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
STILLS = ROOT / "assets" / "stills"
PLATES = ROOT / "assets" / "plates"
PLATES.mkdir(parents=True, exist_ok=True)

W, H = 1280, 720
ART_BINDER = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "2e4bcfd0-9ebf-4a32-9724-dce591a3eeb2/act1_binder_betrayal_1798425430404.jpg"
)

FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_SERIF_B = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
FONT_SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
FONT_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def cover_crop(img: Image.Image, box_norm=(0.0, 0.0, 1.0, 1.0), tw=W, th=H) -> Image.Image:
    iw, ih = img.size
    x0, y0, x1, y1 = int(box_norm[0] * iw), int(box_norm[1] * ih), int(box_norm[2] * iw), int(box_norm[3] * ih)
    crop = img.crop((x0, y0, x1, y1))
    cw, ch = crop.size
    target_ar = tw / th
    cur_ar = cw / ch
    if cur_ar > target_ar:
        new_w = int(ch * target_ar)
        off = (cw - new_w) // 2
        crop = crop.crop((off, 0, off + new_w, ch))
    else:
        new_h = int(cw / target_ar)
        off = (ch - new_h) // 2
        crop = crop.crop((0, off, cw, off + new_h))
    return crop.resize((tw, th), Image.Resampling.LANCZOS)


def color_grade(img: Image.Image, r=1.0, g=1.0, b=1.0, sat=1.0, contrast=1.0, bright=1.0, lift=(0, 0, 0)) -> Image.Image:
    arr = np.asarray(img.convert("RGB"), dtype=np.float32)
    arr[..., 0] = arr[..., 0] * r + lift[0]
    arr[..., 1] = arr[..., 1] * g + lift[1]
    arr[..., 2] = arr[..., 2] * b + lift[2]
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    if sat != 1.0:
        out = ImageEnhance.Color(out).enhance(sat)
    if contrast != 1.0:
        out = ImageEnhance.Contrast(out).enhance(contrast)
    if bright != 1.0:
        out = ImageEnhance.Brightness(out).enhance(bright)
    return out


def add_vignette(img: Image.Image, strength=0.45) -> Image.Image:
    yy, xx = np.mgrid[0:img.height, 0:img.width]
    nx = (xx - img.width / 2) / (img.width / 2)
    ny = (yy - img.height / 2) / (img.height / 2)
    dist = np.sqrt(nx * nx + ny * ny)
    mask = np.clip(1.0 - strength * np.power(np.clip(dist - 0.35, 0, 2), 1.65), 0.15, 1.0)
    arr = np.asarray(img.convert("RGB"), dtype=np.float32)
    arr *= mask[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def add_rain_streaks(img: Image.Image, seed=7, count=210, alpha=0.22) -> Image.Image:
    rng = np.random.default_rng(seed)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    for _ in range(count):
        x = int(rng.integers(-50, img.width + 50))
        y = int(rng.integers(-60, img.height))
        ln = int(rng.integers(28, 92))
        dx = int(ln * 0.22)
        a = int(255 * rng.uniform(alpha * 0.35, alpha))
        w = 1 if rng.random() < 0.78 else 2
        d.line((x, y, x - dx, y + ln), fill=(195, 222, 248, a), width=w)
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=0.6))
    return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")


def add_dawn_glow(img: Image.Image) -> Image.Image:
    arr = np.asarray(img.convert("RGB"), dtype=np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    ny = yy / H
    nx = xx / W
    glow = np.exp(-((ny - 0.44) ** 2) / 0.08) * np.exp(-((nx - 0.58) ** 2) / 0.28)
    arr[..., 0] += glow * 95
    arr[..., 1] += glow * 54
    arr[..., 2] += glow * 16
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def add_crimson_rim(img: Image.Image) -> Image.Image:
    arr = np.asarray(img.convert("RGB"), dtype=np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    nx = xx / W
    ny = yy / H
    left_glow = np.exp(-((nx - 0.14) ** 2) / 0.07) * (1.0 - 0.3 * np.abs(ny - 0.4))
    arr[..., 0] += left_glow * 78
    arr[..., 1] += left_glow * 14
    arr[..., 2] += left_glow * 22
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def make_diptych(left_img: Image.Image, right_img: Image.Image, sep_color=(212, 175, 95)) -> Image.Image:
    canvas = Image.new("RGB", (W, H), (8, 10, 14))
    lw = W // 2 - 2
    rw = W - lw - 4
    canvas.paste(cover_crop(left_img, tw=lw, th=H), (0, 0))
    canvas.paste(cover_crop(right_img, tw=rw, th=H), (lw + 4, 0))
    d = ImageDraw.Draw(canvas)
    d.rectangle([lw, 0, lw + 3, H], fill=sep_color)
    return add_vignette(canvas, 0.35)


def make_board_vote_plate(bg: Image.Image) -> Image.Image:
    base = color_grade(cover_crop(bg, (0.25, 0.1, 0.95, 0.9)), 0.42, 0.50, 0.65, sat=0.35, contrast=1.15, bright=0.38)
    base = base.filter(ImageFilter.GaussianBlur(radius=4))
    img = base.convert("RGBA")
    ov = Image.new("RGBA", (W, H), (6, 12, 22, 145))
    d = ImageDraw.Draw(ov)

    # sleek glass panel
    px0, py0, px1, py1 = 150, 90, 1130, 560
    d.rounded_rectangle([px0, py0, px1, py1], radius=16, fill=(10, 18, 30, 225), outline=(120, 162, 200, 120), width=2)
    d.rectangle([px0, py0, px1, py0 + 68], fill=(16, 28, 44, 245))
    d.line([px0, py0 + 68, px1, py0 + 68], fill=(208, 168, 86, 210), width=2)

    d.text((px0 + 36, py0 + 20), "OKAFORPAY HOLDINGS PLC  —  EMERGENCY BOARD RESOLUTION 04-B", font=font(FONT_BOLD, 21), fill=(235, 220, 185))
    d.text((px0 + 36, py0 + 92), "MOTION: IMMEDIATE REMOVAL OF CHIEF EXECUTIVE OFFICER (A. OKAFOR)", font=font(FONT_BOLD, 24), fill=(245, 247, 250))
    d.text((px0 + 36, py0 + 126), "MONDAY  •  08:14 WAT  •  VICTORIA ISLAND HEADQUARTERS  •  QUORUM: 7 OF 7 PRESENT", font=font(FONT_MONO, 15), fill=(150, 180, 208))

    rows = [
        ("T. BALOGUN", "CHIEF OPERATING OFFICER", "AYE — FOR REMOVAL", (226, 84, 78)),
        ("Z. BELLO", "VP STRATEGY & PARTNERSHIPS", "AYE — FOR REMOVAL", (226, 84, 78)),
        ("O. KALEJAIYE", "DIRECTOR, AUDIT COMMITTEE", "AYE — FOR REMOVAL", (226, 84, 78)),
        ("D. ONI", "NON-EXECUTIVE DIRECTOR", "AYE — FOR REMOVAL", (226, 84, 78)),
        ("A. OKAFOR", "FOUNDER & CEO", "NAY — OBJECTED", (212, 175, 95)),
    ]
    y = py0 + 178
    for name, role, vote, col in rows:
        d.rounded_rectangle([px0 + 36, y, px1 - 36, y + 48], radius=8, fill=(20, 32, 48, 210), outline=(62, 86, 114, 140), width=1)
        d.text((px0 + 58, y + 12), name, font=font(FONT_BOLD, 20), fill=(240, 244, 248))
        d.text((px0 + 275, y + 15), role, font=font(FONT_REG, 16), fill=(158, 178, 198))
        d.text((px1 - 285, y + 13), vote, font=font(FONT_BOLD, 18), fill=col)
        y += 56

    d.rounded_rectangle([px0 + 36, py1 - 68, px1 - 36, py1 - 22], radius=8, fill=(138, 28, 34, 215))
    d.text((px0 + 265, py1 - 56), "CARRIED: 6 — 1    •    SIGNING AUTHORITY SUSPENDED", font=font(FONT_BOLD, 20), fill=(255, 242, 238))
    return Image.alpha_composite(img, ov).convert("RGB")


def make_forensic_ledger_plate(bg: Image.Image) -> Image.Image:
    base = color_grade(cover_crop(bg, (0.0, 0.1, 1.0, 1.0)), 0.32, 0.38, 0.48, sat=0.35, contrast=1.2, bright=0.34)
    base = base.filter(ImageFilter.GaussianBlur(radius=3))
    img = base.convert("RGBA")
    ov = Image.new("RGBA", (W, H), (5, 9, 15, 158))
    d = ImageDraw.Draw(ov)

    px0, py0, px1, py1 = 92, 68, 1188, 578
    d.rounded_rectangle([px0, py0, px1, py1], radius=16, fill=(8, 14, 22, 238), outline=(212, 168, 82, 185), width=2)
    d.rectangle([px0, py0, px1, py0 + 62], fill=(24, 14, 16, 248))
    d.text((px0 + 28, py0 + 19), "FORENSIC EXHIBIT A  •  SILENT LEDGER & CROWNHOLD TRIGGER", font=font(FONT_BOLD, 18), fill=(245, 202, 112))
    d.text((px1 - 210, py0 + 20), "LIVE PROJECTION", font=font(FONT_MONO, 16), fill=(255, 96, 86))

    # Left card: signature & metadata mismatch
    d.rounded_rectangle([px0 + 28, py0 + 86, 622, py1 - 30], radius=12, fill=(14, 22, 34, 230), outline=(85, 108, 134, 150), width=1)
    d.text((px0 + 50, py0 + 108), "POWER OF ATTORNEY AMENDMENT #14", font=font(FONT_BOLD, 19), fill=(242, 246, 250))
    items_l = [
        ("STATED SIGN DATE", "14 OCT  •  18:40 WAT"),
        ("METADATA CREATED", "16 OCT  •  23:17 WAT  [CONFLICT]"),
        ("SIGNATURE MATCH", "19.4%  —  FORGERY CONFIRMED"),
        ("SCANNED DEVICE", "EXEC. PRINTER  —  FLR 18 LOUNGE"),
        ("ACCESS BADGE LOG", "Z. BELLO  (#0042)  23:12 WAT"),
        ("APPROVAL CHAIN", "T. BALOGUN  •  PRIVATE KEY"),
    ]
    y = py0 + 152
    for k, v in items_l:
        d.text((px0 + 50, y), k, font=font(FONT_MONO, 14), fill=(142, 168, 195))
        col = (255, 106, 96) if ("CONFLICT" in v or "FORGERY" in v or "BELLO" in v) else (235, 238, 242)
        d.text((px0 + 235, y - 2), v, font=font(FONT_BOLD, 16), fill=col)
        d.line([px0 + 50, y + 32, 598, y + 32], fill=(42, 58, 76, 170), width=1)
        y += 49

    # Right card: Debt-to-equity bar visual
    d.rounded_rectangle([648, py0 + 86, px1 - 28, py1 - 30], radius=12, fill=(14, 22, 34, 230), outline=(212, 168, 82, 150), width=1)
    d.text((672, py0 + 108), "DEBT-TO-EQUITY DEFAULT TRIGGER", font=font(FONT_BOLD, 19), fill=(242, 246, 250))
    d.text((672, py0 + 138), "BENEFICIAL OWNER: CROWNHOLD MERIDIAN (A. OKAFOR)", font=font(FONT_MONO, 13), fill=(218, 186, 108))

    bars = [
        ("CROWNHOLD MERIDIAN", 61.4, (218, 176, 86)),
        ("LEGACY FOUNDERS POOL", 21.8, (88, 148, 200)),
        ("INSTITUTIONAL FLOAT", 16.8, (112, 128, 146)),
        ("T. BALOGUN (FROZEN)", 0.0, (226, 78, 78)),
    ]
    by = py0 + 190
    for label, pct, col in bars:
        d.text((672, by), f"{label}", font=font(FONT_BOLD, 15), fill=(230, 236, 242))
        d.text((px1 - 120, by), f"{pct:4.1f}%", font=font(FONT_MONO, 16), fill=col)
        d.rounded_rectangle([672, by + 26, px1 - 54, by + 48], radius=6, fill=(28, 38, 52, 230))
        bw = int((px1 - 54 - 672) * (pct / 100.0))
        if bw > 0:
            d.rounded_rectangle([672, by + 26, 672 + bw, by + 48], radius=6, fill=col)
        by += 68

    d.rounded_rectangle([672, py1 - 86, px1 - 54, py1 - 44], radius=8, fill=(182, 140, 56, 230))
    d.text((712, py1 - 75), "CONTROL TRANSFERRED — EFFECTIVE IMMEDIATELY", font=font(FONT_BOLD, 15), fill=(18, 14, 10))
    return Image.alpha_composite(img, ov).convert("RGB")


def make_ledger_origin_plate(bg: Image.Image) -> Image.Image:
    base = color_grade(cover_crop(bg, (0.0, 0.0, 0.65, 1.0)), 0.42, 0.36, 0.30, sat=0.35, contrast=1.18, bright=0.36)
    base = base.filter(ImageFilter.GaussianBlur(radius=3))
    img = base.convert("RGBA")
    ov = Image.new("RGBA", (W, H), (10, 9, 12, 140))
    d = ImageDraw.Draw(ov)

    px0, py0, px1, py1 = 175, 108, 1105, 540
    d.rounded_rectangle([px0, py0, px1, py1], radius=14, fill=(16, 14, 16, 236), outline=(196, 162, 92, 190), width=2)
    d.text((px0 + 42, py0 + 34), "CHIEF ADEWALE OKAFOR  —  PRIVATE MARITIME TRUST", font=font(FONT_SERIF_B, 22), fill=(230, 196, 122))
    d.line([px0 + 42, py0 + 74, px1 - 42, py0 + 74], fill=(168, 134, 72, 160), width=1)
    lines = [
        ("HOLDING VEHICLE:", "CROWNHOLD MERIDIAN LIMITED  (REG. 1998)"),
        ("SOLE BENEFICIARY:", "AMARA CHIDINMA OKAFOR"),
        ("SECURED COLLATERAL:", "OKAFORPAY SERIES-B INFRASTRUCTURE BOND"),
        ("CROSS-DEFAULT CLAUSE:", "UNAUTHORIZED EXECUTIVE REMOVAL OR MERGER"),
        ("EST. FACE VALUE:", "₦ 48.2 BILLION  EQUIVALENT SENIOR NOTE"),
    ]
    y = py0 + 108
    for k, v in lines:
        d.text((px0 + 46, y), k, font=font(FONT_MONO, 16), fill=(172, 158, 132))
        d.text((px0 + 315, y - 1), v, font=font(FONT_BOLD, 19), fill=(248, 240, 224))
        y += 54
    d.text((px0 + 46, py1 - 60), "“IF THEY EVER TAKE THE CHAIR, AMARA — PULL THE FLOOR.”", font=font(FONT_SERIF, 20), fill=(218, 184, 112))
    return Image.alpha_composite(img, ov).convert("RGB")


def make_encrypted_call_plate(bg: Image.Image) -> Image.Image:
    base = color_grade(cover_crop(bg, (0.2, 0.0, 0.9, 1.0)), 0.25, 0.35, 0.55, sat=0.35, contrast=1.25, bright=0.32)
    base = add_rain_streaks(base, seed=42, count=160, alpha=0.20)
    base = base.filter(ImageFilter.GaussianBlur(radius=3))
    img = base.convert("RGBA")
    ov = Image.new("RGBA", (W, H), (3, 7, 14, 150))
    d = ImageDraw.Draw(ov)

    # Centered glowing phone silhouette
    cx = W // 2
    pw, ph = 310, 500
    x0, y0 = cx - pw // 2, 74
    x1, y1 = cx + pw // 2, y0 + ph
    d.rounded_rectangle([x0 - 8, y0 - 8, x1 + 8, y1 + 8], radius=40, fill=(24, 38, 62, 70))
    d.rounded_rectangle([x0, y0, x1, y1], radius=34, fill=(8, 12, 20, 248), outline=(92, 126, 168, 210), width=3)
    d.rounded_rectangle([cx - 46, y0 + 16, cx + 46, y0 + 28], radius=6, fill=(28, 36, 48, 255))

    d.text((cx - 102, y0 + 70), "ENCRYPTED VIDEO CALL", font=font(FONT_MONO, 15), fill=(116, 196, 232))
    d.text((cx - 110, y0 + 102), "UNKNOWN CALLER", font=font(FONT_BOLD, 24), fill=(248, 250, 252))
    d.text((cx - 88, y0 + 136), "PROXY: ZURICH  •  +00-41-••••", font=font(FONT_MONO, 12), fill=(140, 162, 185))

    # Pulsing audio ring + waveform bars
    ry = y0 + 258
    for r, a in [(84, 48), (66, 90), (48, 175)]:
        d.ellipse([cx - r, ry - r, cx + r, ry + r], outline=(232, 78, 72, a), width=2)
    d.ellipse([cx - 38, ry - 38, cx + 38, ry + 38], fill=(24, 30, 40, 255), outline=(232, 78, 72, 220), width=2)
    # silhouette head/shoulders
    d.ellipse([cx - 12, ry - 20, cx + 12, ry + 4], fill=(110, 124, 142))
    d.pieslice([cx - 26, ry + 6, cx + 26, ry + 44], start=180, end=360, fill=(110, 124, 142))

    # waveform
    wy = y0 + 372
    heights = [8, 18, 28, 14, 34, 22, 10, 30, 18, 24, 12, 26, 8]
    sx = cx - (len(heights) * 14) // 2
    for i, hh in enumerate(heights):
        bx = sx + i * 14
        d.rounded_rectangle([bx, wy - hh // 2, bx + 6, wy + hh // 2], radius=3, fill=(238, 92, 82))

    # Accept / Decline dots
    d.ellipse([x0 + 48, y1 - 88, x0 + 102, y1 - 34], fill=(198, 46, 48))
    d.ellipse([x1 - 102, y1 - 88, x1 - 48, y1 - 34], fill=(42, 176, 102))
    d.text((x0 + 45, y1 - 28), "DECLINE", font=font(FONT_MONO, 11), fill=(180, 190, 200))
    d.text((x1 - 98, y1 - 28), "ANSWER", font=font(FONT_MONO, 11), fill=(180, 190, 200))
    return Image.alpha_composite(img, ov).convert("RGB")


def main() -> None:
    sky = Image.open(STILLS / "lagos_skyline_gala.jpg").convert("RGB")
    amara = Image.open(STILLS / "amara_hero.jpg").convert("RGB")
    tunde = Image.open(STILLS / "tunde_hero.jpg").convert("RGB")
    zainab = Image.open(STILLS / "zainab_hero.jpg").convert("RGB")
    binder = Image.open(ART_BINDER).convert("RGB")

    # Save hand-free prop crop into stills too for continuity reference
    # Right side of act1_binder_betrayal: binder edge + fountain pen + two whiskey glasses (x >= 0.56)
    prop_crop = cover_crop(binder, (0.56, 0.42, 1.0, 1.0))
    prop_crop.save(STILLS / "prop_pen_glasses.jpg", quality=93)

    plates: dict[str, Image.Image] = {
        "skyline_night": add_vignette(cover_crop(sky), 0.34),
        "skyline_tower_zoom": add_vignette(cover_crop(sky, (0.38, 0.25, 0.80, 0.90)), 0.38),
        "skyline_rain": add_vignette(add_rain_streaks(color_grade(cover_crop(sky), 0.72, 0.86, 1.15, sat=0.58, contrast=1.18, bright=0.82), seed=11, count=240, alpha=0.25), 0.48),
        "skyline_dawn": add_vignette(add_dawn_glow(color_grade(cover_crop(sky, (0.05, 0.02, 0.95, 0.92)), 1.18, 1.02, 0.82, sat=0.92, contrast=1.08, bright=1.05)), 0.32),
        "amara_gala": add_vignette(cover_crop(amara, (0.04, 0.0, 0.98, 1.0)), 0.32),
        "amara_closeup": add_vignette(color_grade(cover_crop(amara, (0.18, 0.04, 0.60, 0.62)), 1.02, 1.00, 0.98, contrast=1.08), 0.38),
        "amara_reflection": add_vignette(color_grade(cover_crop(amara, (0.48, 0.08, 1.0, 0.96)), 0.86, 0.95, 1.14, sat=0.78, contrast=1.14, bright=0.96), 0.44),
        "amara_exile_rain": add_vignette(add_rain_streaks(color_grade(cover_crop(amara, (0.12, 0.02, 0.82, 0.96)), 0.72, 0.84, 1.16, sat=0.52, contrast=1.22, bright=0.84), seed=23, count=230, alpha=0.24), 0.50),
        "amara_crimson_power": add_vignette(add_crimson_rim(color_grade(cover_crop(amara, (0.10, 0.0, 0.86, 1.0)), 1.08, 0.92, 0.88, sat=0.88, contrast=1.20, bright=0.94)), 0.46),
        "amara_dawn_resolve": add_vignette(add_dawn_glow(color_grade(cover_crop(amara, (0.04, 0.0, 0.98, 1.0)), 1.14, 1.02, 0.86, sat=0.90, contrast=1.08, bright=1.06)), 0.30),
        "tunde_gala": add_vignette(cover_crop(tunde), 0.34),
        "tunde_cold_coup": add_vignette(color_grade(cover_crop(tunde, (0.16, 0.0, 0.84, 0.96)), 0.74, 0.88, 1.16, sat=0.50, contrast=1.22, bright=0.88), 0.46),
        "tunde_cornered": add_vignette(add_crimson_rim(color_grade(cover_crop(tunde, (0.20, 0.0, 0.80, 0.88)), 0.88, 0.76, 0.82, sat=0.45, contrast=1.32, bright=0.78)), 0.56),
        "zainab_gala": add_vignette(cover_crop(zainab), 0.34),
        "zainab_betrayal": add_vignette(color_grade(cover_crop(zainab, (0.24, 0.02, 0.76, 0.80)), 0.76, 1.04, 0.94, sat=0.70, contrast=1.24, bright=0.86), 0.48),
        "desk_pen_glasses": add_vignette(color_grade(prop_crop, 1.04, 0.94, 0.82, sat=0.90, contrast=1.18, bright=0.90), 0.46),
        "diptych_conspirators": make_diptych(cover_crop(tunde, (0.22, 0.0, 0.78, 0.92)), cover_crop(zainab, (0.22, 0.0, 0.78, 0.92)), sep_color=(212, 172, 88)),
        "diptych_rival_leads": make_diptych(color_grade(cover_crop(amara, (0.12, 0.0, 0.68, 0.95)), 0.96, 1.00, 1.08), color_grade(cover_crop(tunde, (0.22, 0.0, 0.78, 0.95)), 1.06, 0.92, 0.88), sep_color=(224, 78, 72)),
        "ui_board_vote": make_board_vote_plate(sky),
        "ui_ledger_origin": make_ledger_origin_plate(binder),
        "ui_forensic_reveal": make_forensic_ledger_plate(sky),
        "ui_encrypted_call": make_encrypted_call_plate(sky),
    }

    for name, im in plates.items():
        im.save(PLATES / f"{name}.jpg", quality=92)
    print(f"Saved {len(plates)} plates to {PLATES}")

    # Build a 4x6 contact sheet for quick visual verification
    cols, rows = 4, math.ceil(len(plates) / 4)
    tw, th = 320, 180
    sheet = Image.new("RGB", (cols * tw, rows * th), (10, 10, 14))
    sd = ImageDraw.Draw(sheet)
    for idx, (name, im) in enumerate(plates.items()):
        r, c = divmod(idx, cols)
        thumb = im.resize((tw, th), Image.Resampling.LANCZOS)
        sheet.paste(thumb, (c * tw, r * th))
        sd.rectangle([c * tw, r * th + th - 24, c * tw + tw, r * th + th], fill=(0, 0, 0))
        sd.text((c * tw + 8, r * th + th - 20), name, font=font(FONT_MONO, 13), fill=(240, 210, 130))
    sheet_path = ROOT / "assets" / "plates_contact_sheet.jpg"
    sheet.save(sheet_path, quality=88)
    print(f"Contact sheet saved to {sheet_path}")


if __name__ == "__main__":
    main()
