"""Static rules for the public, local ComfyUI MiniMax H3 nodes.

No model weights or upstream implementation are bundled. Rules refer to the
documented frame grid, named ports, and reference-tag convention.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from typing import Any

from .model import MISSING, Node, Report

FPS = 24
GENERATOR_TYPES = {"MiniMaxH3ImageToVideo", "MiniMaxH3ReferenceToVideo",
                   "EmptyMiniMaxH3LatentAV"}
GUIDE_TYPE = "MiniMaxH3AddGuide"
TAG = re.compile(r"<(Picture|Video|Audio) ([1-9][0-9]*)>", re.ASCII)
LOOKALIKE = re.compile(r"<\s*(?:picture|video|audio)\s*[0-9]+\s*>",
                       re.IGNORECASE | re.ASCII)
MEDIA_PORT = re.compile(
    r"^(?:(ref_images)\.ref_image_|(ref_videos)\.ref_video_|"
    r"(ref_video_audios)\.ref_video_audio_|(ref_audios)\.ref_audio_)([0-9]+)$"
)


def snapped_frames(requested: int) -> int:
    if type(requested) is not int or requested < 5:
        raise ValueError("Frame count must be an integer >= 5")
    return 5 + ((requested - 5 + 16) // 17) * 17


def timeline(seconds: str | Decimal) -> dict[str, Any]:
    try:
        duration = Decimal(seconds)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Seconds must be a finite positive decimal") from exc
    if not duration.is_finite() or duration <= 0 or duration > Decimal(150):
        raise ValueError("Seconds must be > 0 and <= 150")
    requested = max(5, int((duration * FPS).to_integral_value(rounding=ROUND_CEILING)))
    frames = snapped_frames(requested)
    return {
        "model_fps": FPS, "requested_frames": requested,
        "snapped_frames": frames, "first_index": 0,
        "middle_index": (frames - 1) // 2, "last_index": frames - 1,
        "seconds_at_model_fps": round(frames / FPS, 6),
        "outside_documented_trained_range": not 124 <= frames <= 362,
    }


def _number(node: Node, name: str) -> int | None:
    value = node.input(name).value
    return value if type(value) is int else None


def _generator(node: Node, report: Report) -> int | None:
    loc = node.location
    unresolved = []
    for dimension in ("width", "height"):
        value = node.input(dimension).value
        if value is MISSING:
            unresolved.append(dimension)
        elif type(value) is not int or value < 32:
            report.add("error", "H3_DIMENSION", loc,
                       f"{dimension} must be an integer >=32.")
        elif value % 32:
            report.add("warning", "H3_DIMENSION_GRID", loc,
                       f"{dimension} does not align to the documented 32-pixel step.")
    length = node.input("length").value
    count = None
    if length is MISSING:
        unresolved.append("length")
    elif type(length) is not int or not 5 <= length <= 3600:
        report.add("error", "H3_LENGTH", loc,
                   "length must be an integer between 5 and 3600 frames.")
    else:
        count = snapped_frames(length)
        if count != length:
            report.add("warning", "H3_FRAME_GRID", loc,
                       f"{length} requested frames round up to {count} on the H3 grid.")
        if not 124 <= count <= 362:
            report.add("warning", "H3_DURATION_RANGE", loc,
                       "Frame count is outside the documented trained range (124-362).")
        report.add("info", "H3_TIMELINE", loc,
                   f"{count} frames at 24 fps; first=0, middle={(count-1)//2}, last={count-1}.")
    if unresolved:
        report.add("info", "H3_DYNAMIC_VALUES", loc,
                   "Cannot statically resolve: " + ", ".join(unresolved) +
                   ". Execute only in a trusted ComfyUI environment to verify.")
    return count


def _references(node: Node, nodes: dict[str, Node], report: Report) -> None:
    loc = node.location
    sets = {k: set() for k in ("ref_images", "ref_videos",
                               "ref_video_audios", "ref_audios")}
    dynamic_container = any(node.input(k).present for k in sets)
    uncertain = False
    for name, inp in node.inputs.items():
        match = MEDIA_PORT.fullmatch(name)
        if match is None or not inp.present:
            continue
        family = next(g for g in match.groups()[:4] if g is not None)
        digits = match.group(5)
        if len(digits) > 6:
            report.add("warning", "H3_REF_SLOT", loc, "Reference slot number is invalid.")
            continue
        number = int(digits)
        sets[family].add(number)
        if (source := nodes.get(inp.source or "")) is not None:
            # A connected switch, bypass or custom producer can return None;
            # the JSON cannot guarantee the runtime media is available.
            uncertain |= source.mode != 0 or source.kind not in {
                "LoadImage", "LoadImageMask", "LoadVideo", "LoadAudio",
                "VHS_LoadVideo", "VHS_LoadVideoFFmpeg", "GetVideoComponents",
                "VHS_LoadAudio", "VHS_LoadImages"}
    for family, indices in sets.items():
        limit = 9 if family == "ref_images" else 3
        if any(i >= limit for i in indices):
            report.add("warning", "H3_REF_SLOT", loc,
                       f"{family}: slot number exceeds the documented input range.")
        if indices and indices != set(range(len(indices))):
            report.add("info", "H3_REF_SPARSE", loc,
                       f"{family}: sparse slots; prompt labels count available media, not slot IDs.")
    paired = sets["ref_video_audios"] & sets["ref_videos"]
    if sets["ref_video_audios"] - sets["ref_videos"] and not dynamic_container:
        report.add("warning", "H3_AUDIO_ORPHAN", loc,
                   "A video soundtrack slot has no matching video slot.")
    counts = {"Picture": len(sets["ref_images"]), "Video": len(sets["ref_videos"]),
              "Audio": len(paired) + len(sets["ref_audios"])}
    report.add("info", "H3_REF_COUNTS", loc,
               f"Connected slots: {counts['Picture']} picture, {counts['Video']} video, "
               f"{counts['Audio']} audio ({len(paired)} paired soundtrack, "
               f"{len(sets['ref_audios'])} standalone).")
    if not dynamic_container:
        # Numeric slot order is the standard autogrow order. A dynamic producer
        # may return None, in which case these are candidates, not runtime proof.
        bindings = []
        for label, family in (("Picture", "ref_images"), ("Video", "ref_videos")):
            prefix = "ref_image" if family == "ref_images" else "ref_video"
            for number, index in enumerate(sorted(sets[family]), 1):
                bindings.append(f"<{label} {number}> -> {family}.{prefix}_{index}")
        audio_slots = [f"ref_video_audios.ref_video_audio_{i}" for i in sorted(paired)]
        audio_slots.extend(f"ref_audios.ref_audio_{i}" for i in sorted(sets["ref_audios"]))
        bindings.extend(f"<Audio {n}> -> {port}" for n, port in enumerate(audio_slots, 1))
        if bindings:
            report.add("info", "H3_REF_BINDINGS", loc,
                       "Expected connected slot order: " + "; ".join(bindings))
    if dynamic_container or uncertain:
        report.add("info", "H3_REF_DYNAMIC", loc,
                   "Dynamic media producers may change available references or their numbering at runtime.")
    prompt = node.input("prompt").value
    if not isinstance(prompt, str):
        report.add("info", "H3_PROMPT_DYNAMIC", loc,
                   "Prompt comes from an unresolved input or widget; reference tags were not checked.")
        return
    if any(TAG.fullmatch(x.group()) is None for x in LOOKALIKE.finditer(prompt)):
        report.add("warning", "H3_TAG_SYNTAX", loc,
                   "Use exact tags such as <Picture 1>, <Video 1>, <Audio 1>.")
    # Never echo prompt text. Repeated references are allowed.
    tags = set(TAG.findall(prompt))
    if not dynamic_container:
        for family, digits in sorted(tags):
            if len(digits) > 6 or int(digits) > counts[family]:
                report.add("warning", "H3_TAG_UNBOUND", loc,
                           f"{family} reference exceeds the statically connected media count.")
    if not tags and any(counts.values()):
        report.add("info", "H3_TAG_NONE", loc,
                   "Media are connected but no explicit H3 reference tags were found.")


def _guide(node: Node, frames_by_node: dict[str, int], report: Report) -> None:
    loc = node.location
    image, audio = node.input("image"), node.input("audio")
    if not image.present and not audio.present:
        report.add("warning", "H3_GUIDE_EMPTY", loc, "No image or audio guide is connected.")
    if image.present and not node.input("vae").present:
        report.add("warning", "H3_GUIDE_VAE", loc, "An image guide requires a video VAE.")
    if audio.present and not node.input("audio_vae").present:
        report.add("warning", "H3_GUIDE_AUDIO_VAE", loc, "An audio guide requires an audio VAE.")
    index = node.input("frame_idx").value
    if index is MISSING:
        report.add("info", "H3_GUIDE_DYNAMIC", loc, "Guide index is unresolved.")
        return
    if type(index) is not int or not -9999 <= index <= 9999:
        report.add("error", "H3_GUIDE_INDEX", loc, "Guide index must be an integer from -9999 to 9999.")
        return
    count = frames_by_node.get(node.input("latent").source or "")
    if count is None:
        report.add("info", "H3_GUIDE_LENGTH_UNKNOWN", loc,
                   "Guide's latent length is not statically known; range check deferred.")
        return
    resolved = index if index >= 0 else count + index
    if not 0 <= resolved < count:
        report.add("error", "H3_GUIDE_OUT_OF_RANGE", loc,
                   f"Guide index {index} is outside the {count}-frame latent.")
    else:
        report.add("info", "H3_GUIDE_POSITION", loc,
                   f"Guide starts at frame {resolved} of {count} (zero-based).")


def inspect_h3(nodes: dict[str, Node], report: Report) -> None:
    frame_counts = {}
    for node in nodes.values():
        if node.kind not in GENERATOR_TYPES and node.kind != GUIDE_TYPE:
            continue
        report.h3_nodes += 1
        if node.mode in (2, 4):
            report.add("info", "H3_NODE_INACTIVE", node.location,
                       "Muted/bypassed H3 node: runtime-specific checks skipped.")
            continue
        if node.kind in GENERATOR_TYPES:
            count = _generator(node, report)
            if count is not None:
                frame_counts[node.id] = count
        if node.kind == "MiniMaxH3ReferenceToVideo":
            _references(node, nodes, report)
    for node in nodes.values():
        if node.kind == GUIDE_TYPE and node.mode not in (2, 4):
            _guide(node, frame_counts, report)
