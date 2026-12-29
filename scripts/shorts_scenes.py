"""Shorts project input: audio slice, shot composition, scene matching.

One job: read what a project folder holds (mix.wav, edl.json or
SCENES.tsv, SHOTS.tsv, scene images) and hand shorts_builder the
scene list for the requested time window.
"""
import csv
import glob
import json
import os

import numpy as np
from scipy.io import wavfile

def slice_audio(mix_path, out_slice_path, start_t, duration_t):
    """Slices a section of mix.wav and applies audio fades."""
    fs, data = wavfile.read(mix_path)
    start_sample = int(start_t * fs)
    end_sample = min(start_sample + int(duration_t * fs), len(data))
    chunk = data[start_sample:end_sample].copy()

    fade_in_len = min(int(fs * 0.15), len(chunk))
    fade_out_len = min(int(fs * 0.4), len(chunk))

    if fade_in_len > 0:
        chunk[:fade_in_len] = (chunk[:fade_in_len] * np.linspace(0, 1, fade_in_len)[:, None] if chunk.ndim > 1 
                               else chunk[:fade_in_len] * np.linspace(0, 1, fade_in_len))
    if fade_out_len > 0:
        chunk[-fade_out_len:] = (chunk[-fade_out_len:] * np.linspace(1, 0, fade_out_len)[:, None] if chunk.ndim > 1 
                                 else chunk[-fade_out_len:] * np.linspace(1, 0, fade_out_len))

    wavfile.write(out_slice_path, fs, chunk)
    return out_slice_path


def load_shot_composition(project_dir):
    """Reads composition spacing from SHOTS.tsv for smart pan-and-scan."""
    shots_tsv = os.path.join(project_dir, "SHOTS.tsv")
    comp_map = {}
    if os.path.exists(shots_tsv):
        with open(shots_tsv, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter="\t")
            for r in reader:
                sid = r.get("id", "").strip()
                comp_map[sid] = r.get("space", "center").lower().strip()
    return comp_map


def match_scenes(project_dir, edl_path, clean_img_dir, comp_map,
                 start_t, end_t, duration):
    """Scenes overlapping [start_t, end_t] from edl.json, else SCENES.tsv,
    else one fallback still. Returns (scenes, last_valid_img)."""
    scenes = []
    last_valid_img = None
    scenes_tsv = os.path.join(project_dir, "SCENES.tsv")

    if os.path.exists(edl_path):
        with open(edl_path, "r", encoding="utf-8") as f:
            edl = json.load(f)
        for sc in edl.get("scenes", []):
            sc_t0 = sc.get("t0", 0.0)
            sc_t1 = sc.get("t1", 0.0)
            if sc_t1 >= start_t and sc_t0 <= end_t:
                img_rel = sc.get("img", "")
                is_card = (img_rel.lower() == "card" or not img_rel.startswith("img/"))
                img_path = None
                sid = str(sc.get("scene_idx", 0) + 1)
                space = comp_map.get(sid, "center")

                if not is_card:
                    base = os.path.splitext(os.path.basename(img_rel))[0]
                    cand_png = os.path.join(clean_img_dir, f"{base}.png")
                    cand_webp = os.path.join(project_dir, "img", f"{base}.webp")
                    cand_jpg = os.path.join(clean_img_dir, f"{base}.jpg")
                    if os.path.exists(cand_png):
                        img_path = cand_png
                    elif os.path.exists(cand_webp):
                        img_path = cand_webp
                    elif os.path.exists(cand_jpg):
                        img_path = cand_jpg
                    elif os.path.exists(os.path.join(project_dir, img_rel)):
                        img_path = os.path.join(project_dir, img_rel)
                    if img_path:
                        last_valid_img = img_path

                cam_move = ""
                if isinstance(sc.get("parallax_effect"), dict):
                    cam_move = sc["parallax_effect"].get("move", "")
                elif isinstance(sc.get("base_effect"), dict):
                    cam_move = sc["base_effect"].get("move", "")

                scenes.append({
                    "t0": sc_t0 - start_t,
                    "t1": sc_t1 - start_t,
                    "is_card": is_card,
                    "img_path": img_path or last_valid_img,
                    "space": space,
                    "cam_move": cam_move,
                    "text": sc.get("text", "")
                })

    elif os.path.exists(scenes_tsv):
        with open(scenes_tsv, "r", encoding="utf-8") as f:
            raw_rows = [r for r in csv.DictReader(f, delimiter="\t") if r.get("cue") is not None]
        for i, row in enumerate(raw_rows):
            try:
                sc_t0 = float(row.get("cue", 0.0))
            except ValueError:
                continue
            if i + 1 < len(raw_rows):
                try:
                    sc_t1 = float(raw_rows[i+1].get("cue", end_t))
                except ValueError:
                    sc_t1 = end_t
            else:
                sc_t1 = end_t

            if sc_t1 >= start_t and sc_t0 <= end_t:
                img_rel = row.get("img", "")
                is_card = (img_rel.lower() == "card" or not img_rel.startswith("img/"))
                img_path = None
                sid = str(i + 1)
                space = comp_map.get(sid, "center")

                if not is_card:
                    base = os.path.splitext(os.path.basename(img_rel))[0]
                    cand_png = os.path.join(clean_img_dir, f"{base}.png")
                    cand_webp = os.path.join(project_dir, "img", f"{base}.webp")
                    cand_jpg = os.path.join(clean_img_dir, f"{base}.jpg")
                    if os.path.exists(cand_png):
                        img_path = cand_png
                    elif os.path.exists(cand_webp):
                        img_path = cand_webp
                    elif os.path.exists(cand_jpg):
                        img_path = cand_jpg
                    elif os.path.exists(os.path.join(project_dir, img_rel)):
                        img_path = os.path.join(project_dir, img_rel)
                    if img_path:
                        last_valid_img = img_path

                scenes.append({
                    "t0": sc_t0 - start_t,
                    "t1": sc_t1 - start_t,
                    "is_card": is_card,
                    "img_path": img_path or last_valid_img,
                    "space": space,
                    "cam_move": row.get("extra", ""),
                    "text": row.get("text", "")
                })

    if not scenes or not any(s["img_path"] for s in scenes):
        all_stills = sorted(glob.glob(os.path.join(clean_img_dir, "s*.png")) + glob.glob(os.path.join(clean_img_dir, "s*.jpg")))
        fallback_p = all_stills[0] if all_stills else None
        scenes = [{"t0": 0.0, "t1": duration, "is_card": False, "img_path": fallback_p, "space": "center", "cam_move": "", "text": ""}]
    return scenes, last_valid_img
