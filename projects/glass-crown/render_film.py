"""Parallel 16:9 HD animatic renderer for GLASS CROWN (~42 minutes, 1280x720, 24fps H.264).

Reads build/glass-crown/audio/audio_timeline.json and projects/glass-crown/assets/plates/*.jpg.
Renders:
- Opening main title card + 7 prestige Act title cards + End credits card
- 186 dialogue/narration shots with smooth Ken Burns camera moves, crisp lower-third speaker
  badges, anti-aliased wrapped subtitles, scene slugline chips, and dip/fade transitions
- Concats cleanly with -c copy and muxes build/glass-crown/audio/master_mix.m4a
"""
from __future__ import annotations

import json
import math
import subprocess
import textwrap
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[1]
PLATES_DIR = ROOT / "assets" / "plates"
BUILD = REPO_ROOT / "build" / "glass-crown"
AUDIO_DIR = BUILD / "audio"
SEG_DIR = BUILD / "segments"
OVL_DIR = BUILD / "overlays"
SEG_DIR.mkdir(parents=True, exist_ok=True)
OVL_DIR.mkdir(parents=True, exist_ok=True)

W, H = 1280, 720
FPS = 24

FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_SERIF_B = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
FONT_SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
FONT_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"

SPEAKER_COLORS = {
    "AMARA": (218, 178, 88),     # warm crown gold
    "TUNDE": (222, 86, 78),      # betrayal crimson
    "ZAINAB": (66, 186, 142),    # emerald satin
    "EMEKA": (132, 168, 212),    # counsel steel blue
    "DAVID": (196, 186, 166),    # platinum stone
    "VICTOR": (198, 118, 82),    # burnished copper
    "HOST": (162, 178, 198),     # broadcast silver
    "UNKNOWN": (232, 72, 72),    # alert red
    "NARRATOR": (212, 184, 128),
}


def fnt(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def draw_title_card_image(seg: dict, out_png: Path) -> None:
    bg = Image.open(PLATES_DIR / f"{seg['plate']}.jpg").convert("RGB").resize((W, H), Image.Resampling.LANCZOS)
    bg = bg.filter(ImageFilter.GaussianBlur(radius=3)).convert("RGBA")
    shade = Image.new("RGBA", (W, H), (6, 8, 14, 182))
    d = ImageDraw.Draw(shade)

    # Subtle cinematic top & bottom gold hairlines
    d.line([160, 120, W - 160, 120], fill=(214, 176, 92, 140), width=1)
    d.line([160, H - 120, W - 160, H - 120], fill=(214, 176, 92, 140), width=1)

    if seg["kind"] == "title_card":
        kicker = "AI-VIDEO-PRODUCTION-STUDIO  PRESENTS"
        kf = fnt(FONT_MONO, 16)
        kw = d.textlength(kicker, font=kf)
        d.text(((W - kw) / 2, 200), kicker, font=kf, fill=(216, 186, 118, 235))

        tf = fnt(FONT_SERIF_B, 78)
        tw = d.textlength(seg["title"], font=tf)
        d.text(((W - tw) / 2, 258), seg["title"], font=tf, fill=(250, 245, 232, 255))

        d.line([W // 2 - 140, 366, W // 2 + 140, 366], fill=(214, 176, 92, 220), width=2)

        sf = fnt(FONT_REG, 24)
        sw = d.textlength(seg["subtitle"], font=sf)
        d.text(((W - sw) / 2, 392), seg["subtitle"], font=sf, fill=(210, 218, 228, 240))

        meta = "VICTORIA ISLAND, LAGOS   •   16:9 FEATURE MICRODRAMA"
        mf = fnt(FONT_MONO, 14)
        mw = d.textlength(meta, font=mf)
        d.text(((W - mw) / 2, 466), meta, font=mf, fill=(158, 170, 186, 220))

    elif seg["kind"] == "act_card":
        rf = fnt(FONT_MONO, 22)
        rw = d.textlength(seg["roman"], font=rf)
        d.text(((W - rw) / 2, 232), seg["roman"], font=rf, fill=(224, 184, 96, 245))

        tf = fnt(FONT_SERIF_B, 52)
        tw = d.textlength(seg["title"], font=tf)
        d.text(((W - tw) / 2, 282), seg["title"], font=tf, fill=(250, 246, 236, 255))

        d.line([W // 2 - 110, 362, W // 2 + 110, 362], fill=(214, 176, 92, 210), width=2)

        sf = fnt(FONT_REG, 22)
        sw = d.textlength(seg["subtitle"], font=sf)
        d.text(((W - sw) / 2, 386), seg["subtitle"], font=sf, fill=(208, 218, 228, 238))

    else:  # end credits
        tf = fnt(FONT_SERIF_B, 60)
        tw = d.textlength("GLASS CROWN", font=tf)
        d.text(((W - tw) / 2, 162), "GLASS CROWN", font=tf, fill=(250, 245, 232, 255))

        sub = "TO BE CONTINUED..."
        sf = fnt(FONT_MONO, 22)
        sw = d.textlength(sub, font=sf)
        d.text(((W - sw) / 2, 242), sub, font=sf, fill=(232, 96, 86, 248))

        d.line([W // 2 - 180, 286, W // 2 + 180, 286], fill=(214, 176, 92, 175), width=1)
        credits_lines = [
            "VOICE CAST",
            "Amara Okafor  —  en-NG-EzinneNeural     •     Tunde Balogun  —  en-NG-AbeoNeural",
            "Zainab Bello  —  en-KE-AsiliaNeural     •     Barrister Emeka  —  en-KE-ChilembaNeural",
            "David Mensah  —  en-ZA-LukeNeural     •     Victor Adeyemi  —  en-GB-OliverNeural",
            "Host  —  en-ZA-LeahNeural     •     Narrator  —  en-GB-HollieNeural",
            "",
            "PRODUCED WITH AI-VIDEO-PRODUCTION-STUDIO",
            "25 Scenes  •  186 Shots  •  22 Color-Graded Narrative Plates  •  Procedural Score",
        ]
        cf_b = fnt(FONT_BOLD, 16)
        cf_r = fnt(FONT_REG, 15)
        y = 314
        for idx, line in enumerate(credits_lines):
            font_use = cf_b if idx in (0, 6) else cf_r
            col = (224, 188, 106, 245) if idx in (0, 6) else (210, 218, 228, 230)
            lw = d.textlength(line, font=font_use)
            d.text(((W - lw) / 2, y), line, font=font_use, fill=col)
            y += 28

    Image.alpha_composite(bg, shade).convert("RGB").save(out_png)


def draw_shot_overlay(seg: dict, out_png: Path) -> None:
    """Create a transparent 1280x720 PNG overlay with bottom gradient, speaker pill, wrapped caption, and optional slugline."""
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    # Soft bottom cinematic gradient for readable subtitles
    grad_h = 200
    for y in range(H - grad_h, H):
        t = (y - (H - grad_h)) / float(grad_h)
        alpha = int(205 * (t ** 1.45))
        d.line([(0, y), (W, y)], fill=(5, 7, 12, alpha))

    # Subtle top-left badge on scene starts (slugline + act indicator)
    if seg.get("is_scene_start"):
        slug = seg["slugline"]
        act_tag = seg["act_roman"]
        sf = fnt(FONT_MONO, 13)
        tw = d.textlength(slug, font=sf)
        d.rounded_rectangle([32, 26, int(68 + tw + d.textlength(act_tag, font=sf) + 18), 58], radius=6, fill=(8, 12, 20, 200), outline=(212, 174, 88, 150), width=1)
        d.text((44, 34), act_tag, font=sf, fill=(224, 186, 98, 250))
        aw = d.textlength(act_tag, font=sf)
        d.text((58 + aw, 34), f"|  {slug}", font=sf, fill=(226, 232, 240, 235))
    else:
        # Minimal discreet Act chip
        af = fnt(FONT_MONO, 12)
        tag = f"GLASS CROWN  •  {seg['act_roman']}"
        tw = d.textlength(tag, font=af)
        d.rounded_rectangle([30, 24, int(52 + tw), 48], radius=5, fill=(8, 12, 20, 145))
        d.text((41, 29), tag, font=af, fill=(214, 186, 124, 210))

    # Speaker name pill + wrapped subtitle text
    speaker = seg["speaker"]
    text = seg["text"]
    wrap_w = 78 if len(text) > 150 else 72
    lines = textwrap.wrap(text, width=wrap_w)
    if len(lines) > 3:
        lines = textwrap.wrap(text, width=88)[:3]
        if len(lines) == 3 and not lines[-1].endswith((".", "!", "?", "”", '"')):
            lines[-1] = lines[-1] + "…"

    sub_font = fnt(FONT_REG if speaker == "NARRATOR" else FONT_BOLD, 21 if len(lines) <= 2 else 19)
    line_h = 28 if len(lines) <= 2 else 25
    block_h = len(lines) * line_h
    bottom_y = H - 28
    first_line_y = bottom_y - block_h

    if speaker != "NARRATOR":
        col = SPEAKER_COLORS.get(speaker, (218, 178, 88))
        pf = fnt(FONT_BOLD, 14)
        pw = d.textlength(speaker, font=pf)
        px = (W - pw) / 2 - 14
        py = first_line_y - 31
        d.rounded_rectangle([px, py, px + pw + 28, py + 23], radius=5, fill=(10, 14, 22, 225), outline=col + (220,), width=1)
        d.text((px + 14, py + 4), speaker, font=pf, fill=col + (255,))
    else:
        # Subtle narrator gold eyebrow label
        nf = fnt(FONT_MONO, 11)
        ntxt = "—  NARRATION  —"
        nw = d.textlength(ntxt, font=nf)
        d.text(((W - nw) / 2, first_line_y - 24), ntxt, font=nf, fill=(212, 184, 128, 205))

    for i, line in enumerate(lines):
        lw = d.textlength(line, font=sub_font)
        lx = (W - lw) / 2
        ly = first_line_y + i * line_h
        # crisp soft shadow + white subtitle text
        d.text((lx + 1, ly + 2), line, font=sub_font, fill=(0, 0, 0, 225))
        d.text((lx, ly), line, font=sub_font, fill=(248, 248, 245, 255))

    ov.save(out_png)


def ken_burns_expr(motion: str, n_frames: int) -> tuple[str, str, str]:
    n = max(1, n_frames - 1)
    if motion == "zoom_in":
        z = f"1.0+0.10*on/{n}"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif motion == "zoom_out":
        z = f"1.10-0.10*on/{n}"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif motion == "pan_right":
        z = "1.10"
        x = f"(iw-iw/zoom)*on/{n}"
        y = "ih/2-(ih/zoom/2)"
    elif motion == "pan_left":
        z = "1.10"
        x = f"(iw-iw/zoom)*(1-on/{n})"
        y = "ih/2-(ih/zoom/2)"
    elif motion == "tilt_up":
        z = "1.10"
        x = "iw/2-(iw/zoom/2)"
        y = f"(ih-ih/zoom)*(1-on/{n})"
    else:  # gentle drift
        z = f"1.03+0.05*on/{n}"
        x = f"(iw-iw/zoom)*(0.35+0.30*on/{n})"
        y = f"(ih-ih/zoom)*(0.45+0.10*on/{n})"
    return z, x, y


def render_one_segment(idx: int, seg: dict) -> tuple[int, str, float]:
    out_mp4 = SEG_DIR / f"{idx:04d}_{seg['id']}.mp4"
    dur = float(seg["duration"])
    n_frames = max(2, int(round(dur * FPS)))
    exact_dur = n_frames / float(FPS)

    if out_mp4.exists() and out_mp4.stat().st_size > 10000:
        return idx, str(out_mp4), exact_dur

    if seg["kind"] in ("title_card", "act_card", "credits"):
        card_png = OVL_DIR / f"{idx:04d}_card.png"
        draw_title_card_image(seg, card_png)
        fade_in = 0.9 if seg["kind"] != "credits" else 0.6
        fade_out = 0.9 if seg["kind"] != "credits" else 2.0
        vf = (
            f"scale=1280:720,format=yuv420p,"
            f"fade=t=in:st=0:d={fade_in:.2f},"
            f"fade=t=out:st={max(0.2, exact_dur - fade_out):.2f}:d={fade_out:.2f}"
        )
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-loop", "1", "-framerate", str(FPS), "-i", str(card_png),
            "-vf", vf,
            "-frames:v", str(n_frames),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-tune", "stillimage", "-pix_fmt", "yuv420p", "-an",
            str(out_mp4),
        ]
        subprocess.run(cmd, check=True)
        return idx, str(out_mp4), exact_dur

    # Regular dramatic shot: Ken Burns over plate + transparent caption overlay + soft fades
    ov_png = OVL_DIR / f"{idx:04d}_ov.png"
    draw_shot_overlay(seg, ov_png)
    plate_path = PLATES_DIR / f"{seg['plate']}.jpg"

    z, x, y = ken_burns_expr(seg["motion"], n_frames)
    fade_in = 0.45 if seg.get("is_scene_start") else 0.18
    fade_out = 0.35 if seg["plate"] == "ui_encrypted_call" else 0.14
    fc = (
        f"[0:v]scale=1536:864:flags=lanczos,"
        f"zoompan=z='{z}':x='{x}':y='{y}':d={n_frames}:s={W}x{H}:fps={FPS}[bg];"
        f"[bg][1:v]overlay=0:0:format=auto,"
        f"fade=t=in:st=0:d={fade_in:.2f},"
        f"fade=t=out:st={max(0.1, exact_dur - fade_out):.2f}:d={fade_out:.2f},"
        f"format=yuv420p[v]"
    )
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-i", str(plate_path),
        "-loop", "1", "-framerate", str(FPS), "-i", str(ov_png),
        "-filter_complex", fc,
        "-map", "[v]",
        "-frames:v", str(n_frames),
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24",
        "-pix_fmt", "yuv420p", "-r", str(FPS), "-an",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)
    return idx, str(out_mp4), exact_dur


def main() -> None:
    tl_path = AUDIO_DIR / "audio_timeline.json"
    tl = json.loads(tl_path.read_text(encoding="utf-8"))
    segments = tl["segments"]
    print(f"Rendering {len(segments)} HD segments ({W}x{H} @ {FPS}fps) with 4 parallel workers...", flush=True)

    rendered = {}
    done = 0
    with ProcessPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(render_one_segment, i, seg) for i, seg in enumerate(segments)]
        for fut in as_completed(futs):
            idx, path, edur = fut.result()
            rendered[idx] = (path, edur)
            done += 1
            if done % 20 == 0 or done == len(segments):
                print(f"  rendered {done}/{len(segments)} segments", flush=True)

    concat_txt = BUILD / "concat_list.txt"
    lines = []
    sum_dur = 0.0
    for i in range(len(segments)):
        p, d = rendered[i]
        lines.append(f"file '{p}'")
        sum_dur += d
    concat_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Concatenating {len(lines)} video segments (total={sum_dur/60:.2f} min)...", flush=True)

    video_only = BUILD / "glass_crown_video_only.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "concat", "-safe", "0", "-i", str(concat_txt),
        "-c", "copy", str(video_only),
    ], check=True)

    master_m4a = AUDIO_DIR / "master_mix.m4a"
    final_mp4 = BUILD / "glass_crown_full_film.mp4"
    print(f"Muxing master audio into {final_mp4}...", flush=True)
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(video_only),
        "-i", str(master_m4a),
        "-c:v", "copy", "-c:a", "copy",
        "-movflags", "+faststart", "-shortest",
        str(final_mp4),
    ], check=True)

    video_only.unlink(missing_ok=True)
    sz_mb = final_mp4.stat().st_size / (1024 * 1024)
    print(f"DONE! Final MP4: {final_mp4} ({sz_mb:.1f} MB)", flush=True)


if __name__ == "__main__":
    main()
