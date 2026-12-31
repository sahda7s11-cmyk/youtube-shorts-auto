"""نظام إنتاج قناة تكوين | TAKWEEN.

الاستعمال:
  python main.py                 إنتاج ثم فحص ثم رفع (إذا كان publishing_enabled=true)
  python main.py --no-upload     إنتاج وفحص دون رفع ودون تعديل الذاكرة
  python main.py --test-audio    اختبار محلي بصوت بديل غير منطوق (لا يرفع أبدًا)
  python main.py --episode ID    إنتاج حلقة محددة
"""
import argparse
import asyncio
import base64
import datetime as dt
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import scenes

# =========================================================
# SETTINGS
# =========================================================
ROOT = Path(__file__).parent
RULES_FILE = ROOT / "production_rules.json"
EPISODES_FILE = ROOT / "episodes.json"

MUNSIT_API_KEY = os.getenv("MUNSIT_API_KEY")
MUNSIT_MODEL_ID = os.getenv("MUNSIT_MODEL_ID", "faseeh-v1-preview")
MUNSIT_VOICE_ID = os.getenv("MUNSIT_VOICE_ID", "ar-najdi-male-2")
YOUTUBE_CLIENT_ID = os.getenv("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET = os.getenv("YOUTUBE_CLIENT_SECRET")
YOUTUBE_REFRESH_TOKEN = os.getenv("YOUTUBE_REFRESH_TOKEN")

OUTPUT_VIDEO = Path("short.mp4")
VOICE_FILE = Path("voice.mp3")
SUBTITLE_FILE = Path("subtitles.srt")
REPORT_FILE = Path("validation_report.json")
USED_CONTENT_FILE = Path("used_content.json")

RIYADH = dt.timezone(dt.timedelta(hours=3))
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
ART_TOP = 300


def load_rules(path=RULES_FILE):
    rules = json.loads(Path(path).read_text(encoding="utf-8"))
    for key in ("content", "duplicates", "voice", "subtitles", "video", "scenes", "youtube"):
        if key not in rules:
            raise RuntimeError(f"production_rules.json is missing the '{key}' section.")
    if rules.get("music", {}).get("enabled"):
        raise RuntimeError("Music is not supported: set music.enabled to false.")
    return rules


# =========================================================
# HELPERS
# =========================================================
def run_command(command):
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"{command[0]} failed: {result.stderr[-1500:]}")
    return result


def command_output(command):
    return run_command(command).stdout.strip()


def check_environment(need_upload):
    import shutil
    for binary in ("ffmpeg", "ffprobe"):
        if not shutil.which(binary):
            raise RuntimeError(f"{binary} is not installed.")
    if not Path(scenes.FONT_PATH).exists():
        raise RuntimeError("Arabic font file is missing (NotoSansArabic.ttf).")
    from PIL import features
    if not features.check("raqm"):
        raise RuntimeError("Pillow has no RAQM support (install libfribidi0); Arabic would be broken.")
    if need_upload:
        missing = [n for n, v in (("YOUTUBE_CLIENT_ID", YOUTUBE_CLIENT_ID),
                                  ("YOUTUBE_CLIENT_SECRET", YOUTUBE_CLIENT_SECRET),
                                  ("YOUTUBE_REFRESH_TOKEN", YOUTUBE_REFRESH_TOKEN)) if not v]
        if missing:
            raise RuntimeError("Missing environment variables: " + ", ".join(missing))


# =========================================================
# JSON MEMORY
# =========================================================
def load_json_list(path):
    """A damaged memory file must stop the run; treating it as empty would repeat videos."""
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise RuntimeError(f"{path} is not a JSON list.")
    return data


def save_json_list(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def load_used_content():
    return load_json_list(USED_CONTENT_FILE)


def save_used_content(used_content):
    save_json_list(USED_CONTENT_FILE, used_content)


# =========================================================
# CONTENT: NORMALIZATION, DUPLICATES, BLOCKLIST
# =========================================================
def normalize_content(text):
    text = str(text).lower()
    text = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", text)
    text = re.sub("[أإآ]", "ا", text).replace("ى", "ي").replace("ة", "ه")
    text = re.sub(r"[^\w\s]|_", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def content_fingerprint(topic):
    return (normalize_content(topic.get("title", "")), normalize_content(topic.get("text", "")),
            normalize_content(topic.get("search", "")))


def _ngrams(text, n=4):
    return {text[i:i + n] for i in range(max(0, len(text) - n + 1))}


def _words(text):
    """Content words with the common Arabic prefixes removed."""
    out = set()
    for w in normalize_content(text).split():
        w = re.sub(r"^(وال|فال|بال|كال|لل|ال|و|ف)(?=\w{3,})", "", w)
        if len(w) >= 3:
            out.add(w)
    return out


def similarity(a, b):
    na, nb = normalize_content(a), normalize_content(b)
    ga, gb = _ngrams(na), _ngrams(nb)
    wa, wb = _words(a), _words(b)
    jaccard = len(ga & gb) / len(ga | gb) if ga | gb else 0.0
    smaller = min(len(wa), len(wb))
    # Very short texts would give misleadingly high containment.
    containment = len(wa & wb) / smaller if smaller >= 10 else 0.0
    return jaccard, containment


def content_already_used(topic, used_content, rules):
    """Return the reason this topic repeats an old one, or None."""
    limits = rules["duplicates"]
    title = normalize_content(topic.get("title", ""))
    for old in used_content:
        old_title = normalize_content(old.get("title", ""))
        if topic.get("id") and topic["id"] == old.get("episode_id"):
            return "same episode id"
        if title and old_title and difflib.SequenceMatcher(None, title, old_title).ratio() >= limits["max_title_similarity"]:
            return f"title too close to: {old.get('title')}"
        jaccard, containment = similarity(topic.get("text", ""), old.get("text", ""))
        if jaccard >= limits["max_char_ngram_similarity"] or containment >= limits["max_word_containment"]:
            return f"script too close to: {old.get('title')} ({jaccard:.2f}/{containment:.2f})"
    return None


def find_blocked_content_terms(rules, *texts):
    combined = normalize_content(" ".join(str(x or "") for x in texts))
    found = []
    for term in rules["content"]["blocked_terms"]:
        pattern = r"(?<!\w)" + re.escape(normalize_content(term)) + r"(?!\w)"
        if re.search(pattern, combined):
            found.append(term)
    return sorted(set(found))


def check_script(episode, rules):
    """Return a list of problems with the script itself."""
    content = rules["content"]
    problems = []
    text = episode["text"]
    plain = normalize_content(episode["title"] + " " + text)
    for phrase in content["banned_phrases"]:
        if re.search(r"(?<!\w)" + re.escape(normalize_content(phrase)) + r"(?!\w)", plain):
            problems.append(f"banned phrase: {phrase}")
    if not content["allow_digits_or_latin"] and re.search(r"[A-Za-z0-9٠-٩]", text):
        problems.append("script contains digits or Latin letters")
    blocked = find_blocked_content_terms(rules, episode["title"], text)
    if blocked:
        problems.append(f"blocked terms: {blocked}")
    first = re.split(r"[.!؟،]", episode["beats"][0]["text"])[0].split()
    if len(first) > content["hook_max_words"]:
        problems.append("opening sentence is too long for a two-second hook")
    if content["require_reviewed_sources"]:
        if not episode.get("reviewed") or len(episode.get("sources", [])) < content["min_sources"]:
            problems.append("episode is not marked reviewed or lacks sources")
    names = [b["scene"] for b in episode["beats"]]
    if rules["scenes"]["forbid_repeat"] and len(set(names)) != len(names):
        problems.append("a scene is repeated")
    for beat in episode["beats"]:
        unknown = [n for n, _ in beat.get("view", []) if n not in scenes.MODELS and n not in scenes.EFFECTS]
        if not beat.get("view") or unknown:
            problems.append(f"unknown scene: {beat['scene']} {unknown}")
        missing = [k for k in beat.get("keywords", []) if k not in beat["text"]]
        if not beat.get("keywords") or missing:
            problems.append(f"scene {beat['scene']} is not tied to its sentence {missing}")
    return problems


def sanitize_script(text):
    text = str(text or "")
    text = re.sub(r"https?://\S+|www\.\S+|\S+@\S+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def prepare_topic_script(episode):
    cleaned = dict(episode)
    cleaned["beats"] = [dict(b, text=sanitize_script(b["text"])) for b in episode["beats"]]
    cleaned["text"] = " ".join(b["text"] for b in cleaned["beats"])
    cleaned["title"] = sanitize_script(episode["title"])
    return cleaned


def select_new_topic(used_content, rules, wanted=None, episodes=None):
    """Next unused reviewed episode. Never recycles: an empty queue stops the run."""
    if episodes is None:
        episodes = json.loads(EPISODES_FILE.read_text(encoding="utf-8"))
    available = []
    for raw in episodes:
        episode = prepare_topic_script(raw)
        reason = content_already_used(episode, used_content, rules)
        problems = check_script(episode, rules)
        if reason or problems:
            print(f"SKIPPED {episode['id']}: {reason or problems}")
            continue
        available.append(episode)
    remaining = len(available)
    if wanted:
        available = [e for e in available if e["id"] == wanted]
    if not available:
        raise RuntimeError("No unused, valid episode left. Add new reviewed episodes to episodes.json.")
    if remaining <= 3:
        print(f"::warning::Only {remaining} unused episode(s) left in episodes.json.")
    return available[0]


def remember_content(topic, video_id, used_content, extra=None):
    used_content.append({
        "title": topic["title"], "text": topic["text"], "search": "",
        "fingerprint": list(content_fingerprint(topic)), "video_id": video_id,
        "saved_at": int(time.time()), "episode_id": topic["id"], "source": "takween",
        **(extra or {}),
    })
    save_used_content(used_content)


def published_today(used_content):
    today = dt.datetime.now(RIYADH).date()
    return any(x.get("source") == "takween" and
               dt.datetime.fromtimestamp(x.get("saved_at", 0), RIYADH).date() == today
               for x in used_content)


# =========================================================
# VOICE
# =========================================================
def _strip_marks(word):
    return normalize_content(word).replace(" ", "")


def spoken_text(text, rules):
    """Apply the pronunciation lexicon. Captions keep the original spelling."""
    for word, spoken in rules["voice"].get("pronunciation", {}).items():
        text = text.replace(word, spoken)
    return text


def align_words(text, observed, duration):
    """Map provider word timings onto the exact script words. Fails instead of guessing."""
    target = text.split()
    chars_t = [_strip_marks(w) for w in target]
    joined_t = "".join(chars_t)
    char_times = []
    joined_o = ""
    for item in observed:
        w = _strip_marks(item["word"])
        step = (item["end"] - item["start"]) / max(1, len(w))
        for i, ch in enumerate(w):
            joined_o += ch
            char_times.append((item["start"] + i * step, item["start"] + (i + 1) * step))
    matcher = difflib.SequenceMatcher(None, joined_t, joined_o, autojunk=False)
    mapping = {}
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            mapping[block.a + k] = char_times[block.b + k]
    if len(mapping) < 0.9 * len(joined_t):
        raise RuntimeError("Word timings do not match the script; refusing to guess subtitle timing.")
    words, cursor, previous = [], 0, 0.0
    for word, chars in zip(target, chars_t):
        times = [mapping[i] for i in range(cursor, cursor + len(chars)) if i in mapping]
        cursor += len(chars)
        start = max(previous, times[0][0]) if times else previous
        end = max(start + 0.05, times[-1][1]) if times else start + 0.05
        words.append({"word": word, "start": min(start, duration), "end": min(end, duration)})
        previous = words[-1]["start"]
    return words


def _create_edge_voice(text, rules):
    import edge_tts
    voice = rules["voice"]

    async def generate():
        # boundary="WordBoundary" is required: edge-tts 7 defaults to sentence boundaries.
        communicate = edge_tts.Communicate(
            text, voice["voice"], rate=voice["rate"], pitch=voice["pitch"], boundary="WordBoundary")
        audio, words = bytearray(), []
        async for item in communicate.stream():
            if item["type"] == "audio":
                audio.extend(item["data"])
            elif item["type"] == "WordBoundary":
                start = item["offset"] / 10_000_000
                words.append({"word": item["text"], "start": start,
                              "end": start + item["duration"] / 10_000_000})
        VOICE_FILE.write_bytes(bytes(audio))
        return words

    last_error = None
    for attempt in range(1, 4):
        try:
            words = asyncio.run(generate())
            if not words or VOICE_FILE.stat().st_size < 1000:
                raise RuntimeError("Edge TTS returned empty audio or no word timings.")
            return words
        except Exception as error:
            last_error = error
            print(f"Edge TTS attempt {attempt}/3 failed: {error}")
            time.sleep(3 * attempt)
    raise RuntimeError(f"Primary voice failed; no substitute voice is used: {last_error}")


def _create_munsit_voice(text):
    """Paid provider. Runs only when rules allow it and MUNSIT_API_KEY is set."""
    import requests
    url = f"https://api.munsit.com/api/v1/text-to-speech/{MUNSIT_MODEL_ID}/with-timestamps"
    payload = {"voice_id": MUNSIT_VOICE_ID, "text": text, "stability": 0.52, "speed": 0.98,
               "sample_rate": 48000, "dialect": "fusha"}
    pcm, alignment = bytearray(), None
    with requests.post(url, headers={"x-api-key": MUNSIT_API_KEY}, json=payload,
                       stream=True, timeout=(20, 180)) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line:
                continue
            item = json.loads(line.decode("utf-8"))
            if item.get("audio_base64"):
                pcm.extend(base64.b64decode(item["audio_base64"]))
            alignment = item.get("alignment") or alignment
    if len(pcm) < 48000 or not alignment or not alignment.get("aligned"):
        raise RuntimeError("Munsit returned incomplete audio or unreliable alignment.")
    temporary = Path("voice_munsit_source.wav")
    with wave.open(str(temporary), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(bytes(pcm))
    run_command(["ffmpeg", "-y", "-v", "error", "-i", str(temporary), "-q:a", "3", str(VOICE_FILE)])
    temporary.unlink()
    words, current = [], None
    for ch, start, end in zip(alignment["characters"], alignment["character_start_times_seconds"],
                              alignment["character_end_times_seconds"]):
        if ch.isspace():
            current = None
        elif current is None:
            current = {"word": ch, "start": float(start), "end": float(end)}
            words.append(current)
        else:
            current["word"] += ch
            current["end"] = float(end)
    return words


def _create_test_audio(text):
    """NOT speech. A soft tone per word, used only to test the pipeline offline."""
    rate, cursor, chunks, words = 48000, 0.15, [np.zeros(int(48000 * 0.15))], []
    for word in text.split():
        length = 0.16 + 0.055 * len(_strip_marks(word))
        t = np.arange(int(rate * length)) / rate
        chunks.append(0.2 * np.sin(2 * np.pi * 180 * t) * np.minimum(1, np.minimum(t, length - t) * 40))
        gap = 0.35 if word[-1] in ".!؟" else 0.07
        chunks.append(np.zeros(int(rate * gap)))
        words.append({"word": word, "start": cursor, "end": cursor + length})
        cursor += length + gap
    temporary = Path("test_audio.wav")
    with wave.open(str(temporary), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes((np.concatenate(chunks) * 32767).astype(np.int16).tobytes())
    run_command(["ffmpeg", "-y", "-v", "error", "-i", str(temporary), "-q:a", "3", str(VOICE_FILE)])
    temporary.unlink()
    return words


def probe_duration(path):
    return float(command_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                 "-of", "default=noprint_wrappers=1:nokey=1", str(path)]))


def get_audio_duration():
    duration = probe_duration(VOICE_FILE)
    if duration <= 0:
        raise RuntimeError("Invalid audio duration.")
    return duration


def create_voice(text, rules, test_audio=False):
    """Return word timings aligned to the script and write VOICE_FILE."""
    VOICE_FILE.unlink(missing_ok=True)
    spoken = spoken_text(text, rules)
    if test_audio:
        words = _create_test_audio(spoken)
    elif rules["voice"]["provider"] == "munsit":
        if not (rules["voice"]["allow_paid_voice"] and MUNSIT_API_KEY):
            raise RuntimeError("Munsit is paid: it needs allow_paid_voice=true and MUNSIT_API_KEY.")
        words = _create_munsit_voice(spoken)
    else:
        words = _create_edge_voice(spoken, rules)
    return align_words(text, words, get_audio_duration())


def transcript_similarity(expected, heard):
    a, b = normalize_content(expected).split(), normalize_content(heard).split()
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    matched = sum(block.size for block in matcher.get_matching_blocks())
    return matched / max(len(a), len(b), 1)


def verify_narration(text, rules):
    """Speech-to-text round trip with faster-whisper (free, local).

    It catches missing or badly garbled words. It cannot judge accent or vowel marks.
    """
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(rules["voice"]["asr_model"], device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(VOICE_FILE), language="ar", beam_size=5)
        heard = " ".join(s.text for s in segments)
    except Exception as error:
        return {"status": "unavailable", "detail": str(error)[:300]}
    score = transcript_similarity(text, heard)
    status = "passed" if score >= rules["voice"]["asr_min_similarity"] else "failed"
    return {"status": status, "score": round(score, 3), "heard": heard.strip()}


# =========================================================
# SUBTITLES
# =========================================================
def build_cues(words, beats, rules):
    """Group words into short captions that never cross a scene boundary."""
    limit = rules["subtitles"]["max_words_per_cue"]
    line = rules["subtitles"]["max_chars_per_line"]
    cues, index = [], 0
    for beat_no, beat in enumerate(beats):
        count = len(beat["text"].split())
        group = []
        for word in words[index:index + count]:
            candidate = " ".join(w["word"] for w in group + [word])
            if group and (len(group) >= limit or len(candidate) > line * 2 - 6
                          or group[-1]["word"][-1] in ".،!؟"):
                cues.append({"beat": beat_no, "words": group})
                group = []
            group.append(word)
        cues.append({"beat": beat_no, "words": group})
        # Do not leave a single word alone on screen at the end of a sentence.
        if len(group) == 1 and len(cues) > 1 and cues[-2]["beat"] == beat_no and len(cues[-2]["words"]) >= 3:
            group.insert(0, cues[-2]["words"].pop())
        index += count
    for i, cue in enumerate(cues):
        cue["start"] = cue["words"][0]["start"]
        cue["end"] = cues[i + 1]["words"][0]["start"] if i + 1 < len(cues) else cue["words"][-1]["end"] + 0.3
    return cues


def _srt_time(seconds):
    ms = int(round(seconds * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def create_subtitle_file(cues):
    blocks = [f"{i}\n{_srt_time(c['start'])} --> {_srt_time(c['end'])}\n"
              f"{' '.join(w['word'] for w in c['words'])}\n" for i, c in enumerate(cues, 1)]
    SUBTITLE_FILE.write_text("\n".join(blocks), encoding="utf-8")


def parse_srt(path):
    cues = []
    for block in path.read_text(encoding="utf-8").strip().split("\n\n"):
        lines = block.split("\n")
        match = re.match(r"(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)$", lines[1])
        v = list(map(int, match.groups()))
        cues.append((v[0] * 3600 + v[1] * 60 + v[2] + v[3] / 1000,
                     v[4] * 3600 + v[5] * 60 + v[6] + v[7] / 1000, " ".join(lines[2:])))
    return cues


def layout_lines(words, font, max_width):
    space = font.getlength(" ")

    def width(group):
        return sum(font.getlength(w, direction="rtl", language="ar") for w in group) + space * (len(group) - 1)

    if width(words) <= max_width or len(words) == 1:
        return [words]
    split = min(range(1, len(words)), key=lambda i: max(width(words[:i]), width(words[i:])))
    return [words[:split], words[split:]]


def draw_caption(frame, cue, t, rules):
    """Draw word by word from right to left, so highlighting can never reorder Arabic.

    Returns the bounding box used, for the safe-area check.
    """
    cfg = rules["subtitles"]
    font = scenes.font(cfg["font_size"])
    draw = ImageDraw.Draw(frame)
    words = [w["word"] for w in cue["words"]]
    active = max((i for i, w in enumerate(cue["words"]) if w["start"] <= t), default=0)
    lines = layout_lines(words, font, cfg["max_width"])
    height = int(cfg["font_size"] * 1.65)
    top = cfg["center_y"] - height * len(lines) / 2
    space = font.getlength(" ")
    index, box = 0, [frame.width, frame.height, 0, 0]
    for row, line in enumerate(lines):
        widths = [font.getlength(w, direction="rtl", language="ar") for w in line]
        total = sum(widths) + space * (len(line) - 1)
        x = (frame.width + total) / 2
        y = top + row * height + height / 2
        for word, width in zip(line, widths):
            x -= width
            color = scenes.RED if index == active else scenes.NAVY
            kwargs = dict(font=font, anchor="lm", direction="rtl", language="ar", stroke_width=7)
            draw.text((x, y), word, fill=color, stroke_fill=scenes.WHITE, **kwargs)
            b = draw.textbbox((x, y), word, **kwargs)
            box = [min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3])]
            x -= space
            index += 1
    return box


def draw_hook(frame, words, t, rules):
    """The opening sentence as a large banner that pops in; the spoken word is highlighted."""
    cfg = rules["subtitles"]
    texts = [w["word"] for w in words]
    active = max((i for i, w in enumerate(words) if w["start"] <= t), default=0)
    size = 88
    while True:
        font = scenes.font(size)
        lines = layout_lines(texts, font, 900)
        space = font.getlength(" ")
        widths = [[font.getlength(w, direction="rtl", language="ar") for w in line] for line in lines]
        widest = max(sum(row) + space * (len(row) - 1) for row in widths)
        if widest <= 900 or size <= 48:
            break
        size -= 4
    height = int(size * 1.4)
    half_w = widest / 2 + 36
    half_h = height * len(lines) / 2 + 14
    center = cfg["center_y"]
    pop = 0.85 + 0.15 * scenes.ease(t / 0.2)
    draw = ImageDraw.Draw(frame)
    box = [frame.width / 2 - half_w * pop, center - half_h * pop,
           frame.width / 2 + half_w * pop, center + half_h * pop]
    draw.rounded_rectangle(box, radius=36, fill=scenes.RED)
    index = 0
    for row, (line, row_widths) in enumerate(zip(lines, widths)):
        x = (frame.width + sum(row_widths) + space * (len(line) - 1)) / 2
        y = center - height * len(lines) / 2 + row * height + height / 2
        for word, width in zip(line, row_widths):
            x -= width
            draw.text((x, y), word, font=font, anchor="lm", direction="rtl", language="ar",
                      fill="#FFE14D" if index == active else scenes.WHITE)
            x -= space
            index += 1
    return [int(v) for v in box]


# =========================================================
# VIDEO
# =========================================================
def average_hash(image):
    a = np.asarray(image.convert("L").resize((16, 16)), dtype=np.float32)
    return "".join("1" if v > a.mean() else "0" for v in a.flatten())


def scene_windows(cues, total):
    starts = []
    for cue in cues:
        if cue["beat"] == len(starts):
            starts.append(cue["start"])
    starts[0] = 0.0
    return list(zip(starts, starts[1:] + [total]))


def render_video(episode, cues, rules, watermark=None):
    """Draw every frame and mux with the narration. Returns render statistics."""
    fps = rules["video"]["fps"]
    size = (rules["video"]["width"], rules["video"]["height"])
    total = get_audio_duration() + 0.5
    windows = scene_windows(cues, total)
    audio_filter = ("highpass=f=70,acompressor=threshold=-20dB:ratio=2:attack=12:release=110,"
                    "loudnorm=I=-14:TP=-1.5:LRA=7,aresample=48000,apad")
    command = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-", "-i", str(VOICE_FILE),
               "-af", audio_filter, "-c:v", "libx264", "-preset", "medium", "-crf", "20",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}",
               "-movflags", "+faststart", str(OUTPUT_VIDEO)]
    OUTPUT_VIDEO.unlink(missing_ok=True)
    log = open("ffmpeg.log", "w")
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=log)
    motion = [[] for _ in windows]
    hashes, boxes, previous = [], [], None
    title_font = scenes.font(54)
    brand_font = scenes.font(34)
    title_lines = layout_lines(episode["title"].split(), title_font, 960)
    hook_words = [w for c in cues if c["start"] < windows[0][1] - 0.01 for w in c["words"]]
    for number in range(int(total * fps)):
        t = number / fps
        k = next(i for i, (a, b) in enumerate(windows) if a <= t < b or i == len(windows) - 1)
        start, end = windows[k]
        local = t - start
        art = scenes.render_scene(episode["beats"][k], t, min(1.0, local / max(0.1, end - start)))
        if number % 6 == 0:
            small = np.asarray(art.convert("L").resize((270, 275)), dtype=np.int16)
            if previous is not None and previous[0] == k:
                motion[k].append(float((np.abs(small - previous[1]) > 12).mean() * 100))
            previous = (k, small)
        frame = scenes.background(*size)
        slide = int((1 - scenes.ease(local / 0.14)) * size[0]) if k else 0
        frame.paste(art, (-slide, ART_TOP))
        draw = ImageDraw.Draw(frame)
        draw.text((size[0] / 2, 110), "تكوين | TAKWEEN", font=brand_font, fill=scenes.BLUE, anchor="mm")
        for i, line in enumerate(title_lines):
            draw.text((size[0] / 2, 205 + i * 80), " ".join(line), font=title_font,
                      fill=scenes.NAVY, anchor="mm", direction="rtl", language="ar")
        cue = next((c for c in cues if c["start"] <= t < c["end"]), None)
        if k == 0 and hook_words:
            boxes.append(draw_hook(frame, hook_words, t, rules))
        elif cue:
            boxes.append(draw_caption(frame, cue, t, rules))
        if watermark:
            draw.text((size[0] / 2, 1780), watermark, font=brand_font, fill=scenes.RED,
                      anchor="mm", direction="rtl", language="ar")
        if number == int((start + end) / 2 * fps):
            hashes.append(average_hash(art))
        process.stdin.write(frame.tobytes())
    process.stdin.close()
    if process.wait() != 0:
        raise RuntimeError("ffmpeg render failed: " + Path("ffmpeg.log").read_text()[-1500:])
    Path("ffmpeg.log").unlink()
    return {"motion": [round(float(np.mean(m)), 3) if m else 0.0 for m in motion],
            "scene_hashes": hashes, "scene_seconds": [round(b - a, 2) for a, b in windows],
            "caption_boxes": boxes}


# =========================================================
# VALIDATION
# =========================================================
def frame_match(a, b):
    return sum(x == y for x, y in zip(a, b)) / max(1, len(a))


def is_duplicate_video(sha, hashes, used_content, limit):
    for old in used_content:
        if old.get("video_sha256") == sha:
            return old.get("title", "?")
        old_hashes = old.get("scene_hashes") or []
        if old_hashes and hashes:
            same = sum(any(frame_match(h, o) > 0.97 for o in old_hashes) for h in hashes)
            if same / len(hashes) >= limit:
                return old.get("title", "?")
    return None


def file_sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_final_video(episode, rules, stats, used_content, asr, require_asr=True):
    """Run every gate. Returns the report; raises if any essential check fails."""
    results = {}

    def check(name, ok, detail=""):
        results[name] = {"ok": bool(ok), "detail": str(detail)}

    def finish():
        report = {"episode": episode["id"], "passed": all(r["ok"] for r in results.values()),
                  "checks": results, "narration_check": asr}
        REPORT_FILE.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("\nVIDEO CHECK")
        for name, r in results.items():
            print(f"  [{'PASS' if r['ok'] else 'FAIL'}] {name}: {r['detail']}")
        if not report["passed"]:
            raise RuntimeError("Validation failed; nothing will be uploaded: " +
                               ", ".join(n for n, r in results.items() if not r["ok"]))
        return report

    video = rules["video"]
    exists = OUTPUT_VIDEO.exists() and OUTPUT_VIDEO.stat().st_size > 10000
    check("1_file_exists", exists, OUTPUT_VIDEO)
    if not exists:
        return finish()
    decode = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(OUTPUT_VIDEO), "-f", "null", "-"],
                            capture_output=True, text=True)
    check("2_fully_decodable", decode.returncode == 0 and not decode.stderr.strip(), decode.stderr[-200:])
    try:
        streams = json.loads(command_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json",
                                             str(OUTPUT_VIDEO)]))["streams"]
        v = next(s for s in streams if s["codec_type"] == "video")
    except Exception as error:
        check("2_readable_streams", False, error)
        return finish()
    a = next((s for s in streams if s["codec_type"] == "audio"), None)
    check("3_dimensions", (v["width"], v["height"]) == (video["width"], video["height"]),
          f"{v['width']}x{v['height']}")
    check("4_aspect_9_16", v["width"] * 16 == v["height"] * 9 and
          v.get("sample_aspect_ratio", "1:1") in ("1:1", "0:1"), v.get("display_aspect_ratio"))
    num, den = map(int, v["avg_frame_rate"].split("/"))
    check("5_frame_rate", abs(num / den - video["fps"]) < 0.1, round(num / den, 2))
    check("6_audio_track", a is not None, a and a["codec_name"])
    duration = probe_duration(OUTPUT_VIDEO)
    audio_duration = float(a.get("duration", 0)) if a else 0
    check("7_duration", video["min_seconds"] <= duration <= video["max_seconds"]
          and abs(duration - audio_duration) < 0.6, f"{duration:.2f}s (audio {audio_duration:.2f}s)")

    expected = episode["text"].split()
    try:
        cues = parse_srt(SUBTITLE_FILE)
        ordered = all(s < e for s, e, _ in cues) and all(cues[i][1] <= cues[i + 1][0] + 0.001
                                                         for i in range(len(cues) - 1))
        check("8_subtitle_file", ordered and cues[-1][1] <= duration + 0.35, f"{len(cues)} cues")
        written = " ".join(c[2] for c in cues).split()
    except Exception as error:
        check("8_subtitle_file", False, error)
        written = []

    try:
        volume = run_command(["ffmpeg", "-hide_banner", "-i", str(VOICE_FILE), "-af",
                              f"volumedetect,silencedetect=noise=-40dB:d={rules['voice']['max_silence_seconds']}",
                              "-f", "null", "-"]).stderr
        mean = float(re.search(r"mean_volume: (-?[\d.]+) dB", volume).group(1))
        check("9_voice_not_empty", mean > -40 and "silence_start" not in volume, f"mean {mean} dB")
    except Exception as error:
        check("9_voice_not_empty", False, error)

    duplicate = is_duplicate_video(file_sha256(OUTPUT_VIDEO), stats["scene_hashes"], used_content,
                                   rules["duplicates"]["max_frame_hash_match"])
    reason = content_already_used(episode, used_content, rules)
    check("10_not_duplicate", not duplicate and not reason, duplicate or reason or "new")

    problems = check_script(episode, rules)
    check("11_script_and_subtitles", not problems and written == expected,
          problems or ("words match" if written == expected else "subtitle words differ from script"))
    outside = [b for b in stats["caption_boxes"]
               if b[0] < 40 or b[2] > video["width"] - 40 or b[1] < ART_TOP + scenes.H or b[3] > 1700]
    check("11_captions_inside_safe_area", stats["caption_boxes"] and not outside, f"{len(outside)} outside")

    cfg = rules["scenes"]
    check("12_scene_count", len(stats["scene_hashes"]) == len(episode["beats"]), len(stats["scene_hashes"]))
    check("12_scenes_move", min(stats["motion"]) >= cfg["min_motion"], stats["motion"])
    check("12_scene_length", max(stats["scene_seconds"]) <= cfg["max_seconds_per_scene"], stats["scene_seconds"])
    h = stats["scene_hashes"]
    alike = [(i, j) for i in range(len(h)) for j in range(i + 1, len(h)) if frame_match(h[i], h[j]) > 0.985]
    check("12_no_repeated_scene", not alike, alike or "distinct")

    status = asr.get("status")
    if require_asr and rules["voice"]["require_asr_verification"]:
        check("narration_asr", status == "passed", asr.get("score", status))
    return finish()


# =========================================================
# YOUTUBE AUTHENTICATION
# =========================================================
YOUTUBE_SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def get_youtube_credentials():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    credentials = Credentials(
        token=None, refresh_token=YOUTUBE_REFRESH_TOKEN,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=YOUTUBE_CLIENT_ID, client_secret=YOUTUBE_CLIENT_SECRET, scopes=YOUTUBE_SCOPES)
    try:
        credentials.refresh(Request())
    except Exception as error:
        raise RuntimeError(
            "YouTube OAuth refresh failed. The refresh token may be expired/revoked or belong "
            f"to a different OAuth client. Original error: {error}") from error
    return credentials


def get_youtube_service():
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=get_youtube_credentials(), cache_discovery=False)


# =========================================================
# YOUTUBE UPLOAD
# =========================================================
def build_video_title(topic):
    return topic["title"][:100]


def build_video_description(topic, rules):
    sources = "\n".join(topic.get("sources", []))
    hashtags = " ".join(dict.fromkeys(topic.get("hashtags", []) + rules["youtube"]["hashtags"]))
    return f"{topic.get('description', '')}\n\n{topic['text']}\n\nالمصادر:\n{sources}\n\n{hashtags}"[:5000]


def publish_time(rules, now=None):
    """Today's 13:00 Riyadh slot if it is still ahead on a publish day, else None (publish now)."""
    now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(RIYADH)
    cfg = rules["youtube"]
    slot = now.replace(hour=cfg["publish_hour_riyadh"], minute=0, second=0, microsecond=0)
    if WEEKDAYS[now.weekday()] in cfg["publish_days"] and slot - now > dt.timedelta(minutes=15):
        return slot.astimezone(dt.timezone.utc)
    return None


def upload_to_youtube(topic, rules):
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload
    youtube = get_youtube_service()
    status = {"privacyStatus": "public", "selfDeclaredMadeForKids": rules["youtube"]["made_for_kids"]}
    when = publish_time(rules)
    if when:
        status = dict(status, privacyStatus="private", publishAt=when.strftime("%Y-%m-%dT%H:%M:%SZ"))
        print("Scheduled to go public at", status["publishAt"])
    body = {"snippet": {"title": build_video_title(topic),
                        "description": build_video_description(topic, rules),
                        "categoryId": rules["youtube"]["category_id"],
                        "tags": [h.lstrip("#").replace("_", " ") for h in
                                 topic.get("hashtags", []) + rules["youtube"]["hashtags"]], "defaultLanguage": "ar"},
            "status": status}
    media = MediaFileUpload(str(OUTPUT_VIDEO), mimetype="video/mp4", resumable=True, chunksize=4 * 1024 * 1024)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    # One resumable session: retries continue it, so a network error cannot create a second video.
    response, failures = None, 0
    while response is None:
        try:
            _, response = request.next_chunk()
            failures = 0
        except (HttpError, OSError) as error:
            code = getattr(getattr(error, "resp", None), "status", None)
            failures += 1
            if (code is not None and int(code) < 500) or failures > 5:
                raise
            print(f"Upload retry {failures}/5: {error}")
            time.sleep(5 * failures)
    if not response.get("id"):
        raise RuntimeError(f"YouTube upload returned no video ID: {response}")
    print(f"YouTube upload successful: https://www.youtube.com/shorts/{response['id']}")
    return response["id"]


# =========================================================
# MAIN PIPELINE
# =========================================================
def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-upload", action="store_true")
    parser.add_argument("--test-audio", action="store_true")
    parser.add_argument("--episode")
    args = parser.parse_args(argv)

    rules = load_rules()
    upload = rules["publishing_enabled"] and not (args.no_upload or args.test_audio)
    if not rules["publishing_enabled"]:
        print("::warning::publishing_enabled=false in production_rules.json: building only, no upload.")
    check_environment(upload)
    used_content = load_used_content()
    if upload and published_today(used_content):
        print("A video was already uploaded today (Riyadh time). Nothing to do.")
        return
    rejected = []
    for attempt in range(3):
        episode = select_new_topic(used_content + rejected, rules, args.episode)
        print(f"Episode: {episode['id']} - {episode['title']}")
        words = create_voice(episode["text"], rules, args.test_audio)
        asr = {"status": "not_run_test_audio"} if args.test_audio else verify_narration(episode["text"], rules)
        print("Narration check:", asr.get("status"), asr.get("score", ""), asr.get("detail", ""))
        if asr.get("status") != "failed" or args.episode or attempt == 2:
            break
        print(f"::warning::Narration check failed for {episode['id']}; trying the next episode.")
        rejected.append(dict(episode, episode_id=episode["id"]))
    cues = build_cues(words, episode["beats"], rules)
    create_subtitle_file(cues)
    stats = render_video(episode, cues, rules,
                         "نسخة اختبار: الصوت ليس كلامًا" if args.test_audio else None)
    validate_final_video(episode, rules, stats, used_content, asr, require_asr=not args.test_audio)

    if not upload:
        print("Built and checked. Not uploaded; memory unchanged.")
        return
    extra = {"video_sha256": file_sha256(OUTPUT_VIDEO), "scene_hashes": stats["scene_hashes"]}
    video_id = upload_to_youtube(episode, rules)
    remember_content(episode, video_id, used_content, extra)
    print(f"DONE: {video_id}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"AUTOMATION FAILED: {type(error).__name__}: {error}")
        sys.exit(1)
