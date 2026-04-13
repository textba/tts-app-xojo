"""
TTS Web App — Xojo Edition
===========================
A Python Flask wrapper (port 5091) themed around Xojo's BASIC-like syntax.
The companion .xojo_code files in xojo_modules/ demonstrate the equivalent
logic written in Xojo's Dim/Sub/Function/Class/End style.

All 10 features served via Flask:
  1. GET  /                  — main UI
  2. POST /synthesize        — TTS audio (+ optional video)
  3. POST /ocr               — image-to-text via Tesseract
  4. POST /ask-ai            — AI question answering (OpenAI)
  5. POST /code-walkthrough  — narrated code walkthrough video
  6. GET  /history           — list saved AI questions
  7. DELETE /history/<id>    — delete a saved question
  8. GET  /static/audio/<f>  — serve generated audio/video files
  9. GET  /xojo-source       — browse the .xojo_code module files
 10. GET  /xojo-source/<mod> — view a single Xojo module's source
"""

import os
import subprocess
import uuid
import time
import traceback
import logging
import re
import textwrap
import json
import base64

from dotenv import load_dotenv
load_dotenv()

import openai
import pytesseract
import requests as http_requests
from PIL import Image, ImageDraw, ImageFont
from flask import Flask, render_template, request, jsonify, send_from_directory

# ---------------------------------------------------------------------------
# Verbose logging
# ---------------------------------------------------------------------------
logging.basicConfig(level=logging.DEBUG, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("tts-xojo")

# ---------------------------------------------------------------------------
# API key helpers
# ---------------------------------------------------------------------------

def get_elevenlabs_key():
    return os.environ.get("ELEVENLABS_API_KEY", "")

def get_openai_key():
    return os.environ.get("OPENAI_API_KEY", "")

def get_inworld_key():
    return os.environ.get("INWORLD_API_KEY", "")

# ---------------------------------------------------------------------------
# Inworld voice list
# ---------------------------------------------------------------------------
INWORLD_VOICES = [
    "Brian", "Ashley", "Alex", "Dennis", "Abby", "Blake", "Callum",
    "Carter", "Claire", "Chloe", "Craig", "Edward", "Elizabeth",
    "Ethan", "Evelyn", "Hana", "James", "Jessica", "Julia", "Liam",
    "Luna", "Mark", "Oliver", "Olivia", "Priya", "Sarah", "Sebastian",
    "Serena", "Simon", "Theodore", "Tyler", "Victoria", "Wendy",
]

# ---------------------------------------------------------------------------
# Flask app
# ---------------------------------------------------------------------------
app = Flask(__name__)
AUDIO_DIR = os.path.join(app.static_folder, "audio")
os.makedirs(AUDIO_DIR, exist_ok=True)
HISTORY_FILE = os.path.join(app.root_path, "question_history.json")
XOJO_DIR = os.path.join(app.root_path, "xojo_modules")

# ---------------------------------------------------------------------------
# History persistence
# ---------------------------------------------------------------------------

def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE) as f:
            return json.load(f)
    return []


def save_history(history):
    with open(HISTORY_FILE, "w") as f:
        json.dump(history, f, indent=2)

# ---------------------------------------------------------------------------
# Voice helpers
# ---------------------------------------------------------------------------

def list_voices():
    result = subprocess.run(["say", "-v", "?"], capture_output=True, text=True)
    voices = []
    for line in result.stdout.strip().splitlines():
        name = line.split()[0]
        voices.append(name)
    return voices


def list_voices_from_inworld():
    """Fetch all available voices from Inworld API."""
    if not get_inworld_key():
        return []
    try:
        r = http_requests.get(
            "https://api.inworld.ai/tts/v1/voices",
            headers={"Authorization": f"Basic {get_inworld_key()}"},
            timeout=10,
        )
        r.raise_for_status()
        voices = []
        for v in r.json().get("voices", []):
            vid = v.get("voiceId", "")
            name = v.get("displayName", vid)
            if vid and not vid.startswith("default-"):
                voices.append({"id": vid, "name": name})
        voices.sort(key=lambda v: (v["id"] != "Cedric", v["name"]))
        return voices
    except Exception:
        return [{"id": "Brian", "name": "Brian"}]

# ---------------------------------------------------------------------------
# Image / text rendering helpers
# ---------------------------------------------------------------------------

def _get_font(out_w):
    font_size = int(out_w * 0.035)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/SFNSMono.ttf", font_size)
    except OSError:
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", font_size)
        except OSError:
            font = ImageFont.load_default()
    return font, font_size


def render_text_image(text, out_w, viewport_h, save_path):
    """Render text onto a dark background image sized to fit the text content."""
    bg_color = (15, 23, 42)
    font, font_size = _get_font(out_w)
    padding = int(out_w * 0.08)
    max_chars = int((out_w - 2 * padding) / (font_size * 0.6))
    wrapped = textwrap.fill(text, width=max_chars)

    tmp = Image.new("RGB", (out_w, 100))
    bbox = ImageDraw.Draw(tmp).textbbox((0, 0), wrapped, font=font)
    text_h = bbox[3] - bbox[1]
    img_h = max(viewport_h, text_h + viewport_h * 2)

    img = Image.new("RGB", (out_w, img_h), color=bg_color)
    ImageDraw.Draw(img).text((padding, viewport_h // 2), wrapped, fill=(226, 232, 240), font=font)
    img.save(save_path)
    return out_w, img_h


def split_sentences(text):
    """Split text into sentences."""
    parts = re.split(r'(?<=[.!?])\s+', text.strip())
    return [s for s in parts if s]


def render_code_image(code, out_w, viewport_h, save_path, language="xojo"):
    """Render syntax-highlighted code onto a dark image for scrolling video.
    Defaults to Xojo language for highlighting; falls back to VB.net."""
    from pygments import highlight
    from pygments.lexers import get_lexer_by_name
    from pygments.token import Token

    bg_color = (30, 30, 46)
    font_size = int(out_w * 0.028)
    line_height = int(font_size * 1.5)
    padding_x = int(out_w * 0.015)
    padding_y = int(out_w * 0.02)

    color_map = {
        Token.Keyword: (249, 38, 114),
        Token.Keyword.Namespace: (249, 38, 114),
        Token.Keyword.Type: (102, 217, 239),
        Token.Name.Function: (166, 226, 46),
        Token.Name.Function.Magic: (166, 226, 46),
        Token.Name.Class: (166, 226, 46),
        Token.Name.Decorator: (166, 226, 46),
        Token.Name.Builtin: (102, 217, 239),
        Token.Literal.String: (230, 219, 116),
        Token.Literal.String.Doc: (117, 113, 94),
        Token.Literal.String.Affix: (249, 38, 114),
        Token.Literal.Number: (174, 129, 255),
        Token.Literal.Number.Integer: (174, 129, 255),
        Token.Literal.Number.Float: (174, 129, 255),
        Token.Comment: (117, 113, 94),
        Token.Comment.Single: (117, 113, 94),
        Token.Comment.Hashbang: (117, 113, 94),
        Token.Operator: (249, 38, 114),
        Token.Operator.Word: (249, 38, 114),
        Token.Punctuation: (248, 248, 242),
        Token.Name: (248, 248, 242),
        Token.Text: (248, 248, 242),
    }
    default_color = (248, 248, 242)

    def get_color(ttype):
        while ttype:
            if ttype in color_map:
                return color_map[ttype]
            ttype = ttype.parent
        return default_color

    try:
        font = ImageFont.truetype("/System/Library/Fonts/SFNSMono.ttf", font_size)
    except OSError:
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", font_size)
        except OSError:
            font = ImageFont.load_default()

    # Use VB.net lexer as closest match to Xojo's BASIC syntax
    try:
        lexer = get_lexer_by_name(language)
    except Exception:
        lexer = get_lexer_by_name("vb.net")

    tokens = list(lexer.get_tokens(code))

    lines = [[]]
    for ttype, value in tokens:
        color = get_color(ttype)
        parts = value.split("\n")
        for i, part in enumerate(parts):
            if i > 0:
                lines.append([])
            if part:
                lines[-1].append((part, color))

    total_lines = len(lines)
    text_h = total_lines * line_height + padding_y * 2
    img_h = max(viewport_h, text_h + viewport_h)

    img = Image.new("RGB", (out_w, img_h), color=bg_color)
    draw = ImageDraw.Draw(img)
    char_w = draw.textbbox((0, 0), "M", font=font)[2]
    ln_digits = len(str(total_lines))
    gutter_w = padding_x + (ln_digits * char_w) + int(char_w * 0.8)
    code_area_w = out_w - gutter_w - padding_x
    max_code_chars = max(40, int(code_area_w / char_w))

    wrapped_lines = []
    for spans in lines:
        full_text = "".join(t for t, c in spans)
        if len(full_text) <= max_code_chars:
            wrapped_lines.append(spans)
        else:
            cur_line = []
            cur_len = 0
            for text_span, color in spans:
                remaining = text_span
                while remaining:
                    space_left = max_code_chars - cur_len
                    if len(remaining) <= space_left:
                        cur_line.append((remaining, color))
                        cur_len += len(remaining)
                        remaining = ""
                    else:
                        cur_line.append((remaining[:space_left], color))
                        wrapped_lines.append(cur_line)
                        remaining = remaining[space_left:]
                        cur_line = [("  ", (100, 100, 120))]
                        cur_len = 2
            if cur_line:
                wrapped_lines.append(cur_line)

    total_visual_lines = len(wrapped_lines)
    text_h = total_visual_lines * line_height + padding_y * 2
    img_h = max(viewport_h, text_h + viewport_h)
    img = Image.new("RGB", (out_w, img_h), color=bg_color)
    draw = ImageDraw.Draw(img)

    y = padding_y
    src_line = 0
    for spans in wrapped_lines:
        full_text = "".join(t for t, c in spans)
        is_continuation = full_text.startswith("  ") and len(spans) > 0 and spans[0][1] == (100, 100, 120)
        if not is_continuation:
            src_line += 1
            ln_str = str(src_line).rjust(ln_digits)
            draw.text((padding_x, y), ln_str, fill=(100, 100, 120), font=font)
        x = gutter_w
        for text_span, color in spans:
            draw.text((x, y), text_span, fill=color, font=font)
            bbox = draw.textbbox((x, y), text_span, font=font)
            x = bbox[2]
        y += line_height

    img.save(save_path)
    return out_w, img_h


def render_highlighted_frames(text, out_w, out_h, audio_dur, audio_dir, base):
    """Render one frame per sentence with active sentence highlighted."""
    bg_color = (15, 23, 42)
    normal_color = (100, 116, 139)
    highlight_color = (253, 224, 71)
    font, font_size = _get_font(out_w)
    padding = int(out_w * 0.08)
    max_chars = int((out_w - 2 * padding) / (font_size * 0.6))
    line_spacing = int(font_size * 0.5)

    sentences = split_sentences(text)
    if not sentences:
        sentences = [text]

    wrapped_sentences = [textwrap.fill(s, width=max_chars) for s in sentences]

    total_chars = sum(len(s) for s in sentences)
    if total_chars == 0:
        total_chars = 1
    raw_durations = [(len(s) / total_chars) * audio_dur for s in sentences]

    min_dur = 2.0
    durations = [max(d, min_dur) for d in raw_durations]
    dur_total = sum(durations)
    if dur_total > 0:
        scale = audio_dur / dur_total
        durations = [d * scale for d in durations]

    tmp = Image.new("RGB", (out_w, 100))
    tmp_draw = ImageDraw.Draw(tmp)
    sentence_tops = []
    sentence_bottoms = []
    y = padding + line_spacing * 2
    for ws in wrapped_sentences:
        sentence_tops.append(y)
        bbox = tmp_draw.textbbox((padding, y), ws, font=font)
        y = bbox[3] + line_spacing
        sentence_bottoms.append(bbox[3])

    total_text_h = y
    canvas_h = total_text_h + out_h

    frames = []
    for active_idx in range(len(sentences)):
        canvas = Image.new("RGB", (out_w, canvas_h), color=bg_color)
        draw = ImageDraw.Draw(canvas)
        for i, ws in enumerate(wrapped_sentences):
            color = highlight_color if i == active_idx else normal_color
            draw.text((padding, sentence_tops[i]), ws, fill=color, font=font)

        active_top = sentence_tops[active_idx]
        crop_top = int(active_top - out_h * 0.3)
        crop_top = max(0, min(crop_top, canvas_h - out_h))
        frame = canvas.crop((0, crop_top, out_w, crop_top + out_h))
        frame_path = os.path.join(audio_dir, f"{base}_frame_{active_idx}.png")
        frame.save(frame_path)
        frames.append((frame_path, durations[active_idx]))

    return frames


def make_video_from_frames(frames, wav_path, video_path):
    """Create video from a list of (image_path, duration) using ffmpeg concat."""
    concat_dir = os.path.dirname(video_path)
    concat_path = os.path.join(concat_dir, f"{os.path.basename(video_path)}_concat.txt")

    with open(concat_path, "w") as f:
        for img_path, dur in frames:
            f.write(f"file '{img_path}'\n")
            f.write(f"duration {dur:.4f}\n")
        f.write(f"file '{frames[-1][0]}'\n")

    subprocess.run([
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", concat_path,
        "-i", wav_path,
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-pix_fmt", "yuv420p",
        "-shortest", video_path,
    ], capture_output=True, check=True)

    os.remove(concat_path)
    for img_path, _ in frames:
        os.remove(img_path)

# ---------------------------------------------------------------------------
# Route 1: Main UI
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template(
        "index.html",
        voices=list_voices(),
        el_voices=list_voices_from_inworld(),
        has_elevenlabs=bool(get_elevenlabs_key()),
        has_inworld=bool(get_inworld_key()),
        inworld_voices=INWORLD_VOICES,
        has_openai=bool(get_openai_key()),
    )

# ---------------------------------------------------------------------------
# Route 2: Synthesize TTS (+ optional video)
# ---------------------------------------------------------------------------

@app.route("/synthesize", methods=["POST"])
def synthesize():
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    voice = data.get("voice_id") or "Samantha"
    rate = int(data.get("rate") or 180)

    if not text:
        return jsonify({"error": "Text is required"}), 400

    try:
        return _do_synthesize(data, text, voice, rate)
    except Exception as e:
        log.error(f"SYNTHESIZE ERROR: {e}")
        log.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 500


def _do_synthesize(data, text, voice, rate):
    t0 = time.time()
    tts_engine = data.get("tts_engine", "offline")
    base = uuid.uuid4().hex
    wav_path = os.path.join(AUDIO_DIR, f"{base}.wav")
    mp3_path = os.path.join(AUDIO_DIR, f"{base}.mp3")
    log.info(f"=== SYNTHESIZE START === engine={tts_engine} text_len={len(text)} voice={voice} base={base}")

    if tts_engine in ("elevenlabs", "inworld") and get_inworld_key():
        iw_voice = data.get("iw_voice") or data.get("el_voice_id") or "Brian"
        log.info(f"TTS: Inworld voice={iw_voice}")

        chunks = []
        sentences = split_sentences(text)
        current_chunk = ""
        for s in sentences:
            if len(current_chunk) + len(s) > 1000 and current_chunk:
                chunks.append(current_chunk.strip())
                current_chunk = s + " "
            else:
                current_chunk += s + " "
        if current_chunk.strip():
            chunks.append(current_chunk.strip())
        if not chunks:
            chunks = [text]

        log.info(f"TTS: Split into {len(chunks)} chunks: {[len(c) for c in chunks]}")

        chunk_files = []
        for i, chunk in enumerate(chunks):
            log.info(f"TTS: Sending chunk {i+1}/{len(chunks)} ({len(chunk)} chars) to Inworld...")
            t1 = time.time()
            r = http_requests.post(
                "https://api.inworld.ai/tts/v1/voice",
                headers={
                    "Authorization": f"Basic {get_inworld_key()}",
                    "Content-Type": "application/json",
                },
                json={
                    "text": chunk,
                    "voiceId": iw_voice,
                    "modelId": "inworld-tts-1.5-max",
                },
                timeout=60,
            )
            log.info(f"TTS: Chunk {i+1} response: status={r.status_code} time={time.time()-t1:.1f}s size={len(r.content)}")
            r.raise_for_status()
            audio_b64 = r.json().get("audioContent", "")
            audio_data = base64.b64decode(audio_b64)
            chunk_path = os.path.join(AUDIO_DIR, f"{base}_chunk{i}.mp3")
            with open(chunk_path, "wb") as f:
                f.write(audio_data)
            chunk_files.append(chunk_path)

        if len(chunk_files) == 1:
            os.rename(chunk_files[0], mp3_path)
        else:
            concat_path = os.path.join(AUDIO_DIR, f"{base}_concat.txt")
            with open(concat_path, "w") as f:
                for cf in chunk_files:
                    f.write(f"file '{cf}'\n")
            subprocess.run([
                "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                "-i", concat_path, "-c", "copy", mp3_path,
            ], capture_output=True, check=True)
            os.remove(concat_path)
            for cf in chunk_files:
                os.remove(cf)

        log.info(f"TTS: All chunks done. Converting to WAV...")
        subprocess.run(
            ["ffmpeg", "-y", "-i", mp3_path, wav_path],
            capture_output=True, check=True,
        )
        log.info(f"TTS: WAV ready. MP3={os.path.getsize(mp3_path)} bytes, WAV={os.path.getsize(wav_path)} bytes")
    else:
        log.info("TTS: Using offline macOS say")
        aiff_path = os.path.join(AUDIO_DIR, f"{base}.aiff")
        subprocess.run(
            ["say", "-v", voice, "-r", str(rate), "-o", aiff_path, "--", text],
            check=True,
        )
        subprocess.run(
            ["afconvert", "-f", "WAVE", "-d", "LEI16", aiff_path, wav_path],
            check=True,
        )
        subprocess.run(
            ["ffmpeg", "-y", "-i", aiff_path, "-q:a", "2", mp3_path],
            capture_output=True, check=True,
        )
        os.remove(aiff_path)

    result = {
        "url": f"/static/audio/{base}.wav",
        "mp3_url": f"/static/audio/{base}.mp3",
    }

    log.info(f"TTS: Audio generation complete in {time.time()-t0:.1f}s")

    # Image-mode video
    image_path = data.get("image_path")
    if image_path:
        log.info(f"VIDEO: Image mode, image_path={image_path}")
        full_img = os.path.join(AUDIO_DIR, os.path.basename(image_path))
        if os.path.exists(full_img):
            video_path = os.path.join(AUDIO_DIR, f"{base}.mp4")
            orientation = data.get("orientation", "portrait")
            resolution = data.get("resolution", "1080p")
            resolutions = {
                ("landscape", "720p"):  (1280, 720),
                ("landscape", "1080p"): (1920, 1080),
                ("portrait", "720p"):   (720, 1280),
                ("portrait", "1080p"):  (1080, 1920),
            }
            out_w, out_h = resolutions.get((orientation, resolution), (1080, 1920))

            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", wav_path],
                capture_output=True, text=True,
            )
            audio_dur = float(probe.stdout.strip())
            target_dur = min(audio_dur, 150)

            img = Image.open(full_img)
            img_w, img_h = img.size
            scale_factor = out_w / img_w
            scaled_h = int(img_h * scale_factor)

            if scaled_h <= out_h:
                vf = (
                    f"scale={out_w}:{scaled_h},"
                    f"pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:black,"
                    f"format=yuv420p"
                )
            else:
                scroll_dist = scaled_h - out_h
                vf = (
                    f"scale={out_w}:{scaled_h},"
                    f"crop={out_w}:{out_h}:0:'min({scroll_dist},({scroll_dist})*t/{target_dur})',"
                    f"format=yuv420p"
                )

            subprocess.run([
                "ffmpeg", "-y",
                "-loop", "1", "-i", full_img,
                "-i", wav_path,
                "-c:v", "libx264", "-preset", "fast", "-crf", "23",
                "-c:a", "aac", "-b:a", "128k",
                "-vf", vf,
                "-r", "30",
                "-shortest", video_path,
            ], capture_output=True, check=True)
            result["video_url"] = f"/static/audio/{base}.mp4"

    # Text/AI-mode highlighted video
    if data.get("generate_text_video") and "video_url" not in result:
        log.info("VIDEO: AI text mode, generating highlighted frames...")
        orientation = data.get("orientation", "portrait")
        resolution = data.get("resolution", "1080p")
        resolutions = {
            ("landscape", "720p"):  (1280, 720),
            ("landscape", "1080p"): (1920, 1080),
            ("portrait", "720p"):   (720, 1280),
            ("portrait", "1080p"):  (1080, 1920),
        }
        out_w, out_h = resolutions.get((orientation, resolution), (1080, 1920))

        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", wav_path],
            capture_output=True, text=True,
        )
        audio_dur = float(probe.stdout.strip())
        video_path = os.path.join(AUDIO_DIR, f"{base}.mp4")

        log.info(f"VIDEO: Resolution {out_w}x{out_h}, audio_dur={audio_dur:.1f}s")
        t2 = time.time()
        frames = render_highlighted_frames(text, out_w, out_h, audio_dur, AUDIO_DIR, base)
        log.info(f"VIDEO: Rendered {len(frames)} frames in {time.time()-t2:.1f}s")
        t3 = time.time()
        make_video_from_frames(frames, wav_path, video_path)
        log.info(f"VIDEO: ffmpeg concat done in {time.time()-t3:.1f}s, size={os.path.getsize(video_path)} bytes")
        result["video_url"] = f"/static/audio/{base}.mp4"

    log.info(f"=== SYNTHESIZE DONE === total={time.time()-t0:.1f}s result_keys={list(result.keys())}")
    return jsonify(result)

# ---------------------------------------------------------------------------
# Route 3: OCR
# ---------------------------------------------------------------------------

@app.route("/ocr", methods=["POST"])
def ocr():
    try:
        log.info(f"OCR: files={list(request.files.keys())} content_type={request.content_type}")
        if "image" not in request.files:
            log.error("OCR: No 'image' in request.files")
            return jsonify({"error": "No image uploaded"}), 400
        file = request.files["image"]
        log.info(f"OCR: Received file '{file.filename}' content_type={file.content_type}")
        img = Image.open(file)
        log.info(f"OCR: Image opened, size={img.size}, mode={img.mode}")
        text = pytesseract.image_to_string(img).strip()
        log.info(f"OCR: Tesseract extracted {len(text)} chars: '{text[:80]}...'")
        if not text:
            return jsonify({"error": "No text found in image"}), 400

        if img.mode == "RGBA":
            img = img.convert("RGB")
        filename = f"{uuid.uuid4().hex}_{file.filename}"
        filename = filename.rsplit(".", 1)[0] + ".png"
        save_path = os.path.join(AUDIO_DIR, filename)
        img.save(save_path)
        log.info(f"OCR: Image saved to {save_path}")

        return jsonify({"text": text, "image_path": filename})
    except Exception as e:
        log.error(f"OCR ERROR: {e}")
        log.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 500

# ---------------------------------------------------------------------------
# Route 4: Ask AI
# ---------------------------------------------------------------------------

@app.route("/ask-ai", methods=["POST"])
def ask_ai():
    log.info("=== ASK AI ===")
    if not get_openai_key():
        log.error("ASK AI: No OpenAI key!")
        return jsonify({"error": "OpenAI API key not configured"}), 400

    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    if not question:
        return jsonify({"error": "Question is required"}), 400
    log.info(f"ASK AI: question='{question[:80]}...' target_chars={data.get('target_chars')} target_duration={data.get('target_duration')}")

    target_chars = data.get("target_chars")
    target_duration = data.get("target_duration")

    if target_duration:
        target_chars = int(target_duration) * 15

    if not target_chars:
        target_chars = 1700

    target_chars = max(200, min(int(target_chars), 20000))

    system_prompt = (
        f"You are a helpful assistant. Provide detailed, thorough answers suitable "
        f"for being read aloud as speech. Your response must be approximately "
        f"{target_chars} characters long. Elaborate with examples, context, and "
        f"explanation to reach the target length. Do not use markdown, bullet points, "
        f"or special formatting."
    )

    client = openai.OpenAI(api_key=get_openai_key())
    log.info(f"ASK AI: Calling OpenAI gpt-4o (target {target_chars} chars)...")
    t0 = time.time()
    try:
        resp = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": question},
            ],
        )
        answer = resp.choices[0].message.content.strip()
        log.info(f"ASK AI: Got response in {time.time()-t0:.1f}s, length={len(answer)} chars")
    except Exception as e:
        log.error(f"ASK AI ERROR: {e}")
        log.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 500

    history = load_history()
    history.insert(0, {
        "id": uuid.uuid4().hex[:8],
        "question": question,
        "answer": answer,
        "target_chars": target_chars,
    })
    save_history(history[:50])

    return jsonify({"text": answer})

# ---------------------------------------------------------------------------
# Route 5: Code Walkthrough (reads Xojo source files instead of app.py)
# ---------------------------------------------------------------------------

@app.route("/code-walkthrough", methods=["POST"])
def code_walkthrough():
    """Generate a narrated code walkthrough video of the Xojo modules."""
    try:
        data = request.get_json(silent=True) or {}
        iw_voice = data.get("el_voice_id") or "Cedric"
        orientation = data.get("orientation", "landscape")
        resolution = data.get("resolution", "1080p")

        # Read all Xojo module source files
        xojo_files = sorted(
            f for f in os.listdir(XOJO_DIR) if f.endswith(".xojo_code")
        )
        code_sections = []
        for xf in xojo_files:
            with open(os.path.join(XOJO_DIR, xf)) as f:
                code_sections.append(f"' === {xf} ===\n{f.read()}")
        code = "\n\n".join(code_sections)

        # Get AI narration
        if not get_openai_key():
            return jsonify({"error": "OpenAI API key required for narration"}), 400

        client = openai.OpenAI(api_key=get_openai_key())
        resp = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": (
                    "You are narrating a code walkthrough video. The viewer is watching "
                    "syntax-highlighted Xojo code (a BASIC-like language) scroll by on screen. "
                    "The code uses Dim for variable declarations, Sub/End Sub for procedures, "
                    "Function/End Function for functions, and Class/End Class for classes. "
                    "Describe what the code does section by section, as if you're presenting it. "
                    "Be engaging and clear. Do not use markdown or special formatting. Speak naturally "
                    "as if talking to a developer watching the video. Your response should "
                    "be approximately 3000 characters to create a roughly 2-3 minute video."
                )},
                {"role": "user", "content": f"Narrate this Xojo code:\n\n{code}"},
            ],
        )
        narration = resp.choices[0].message.content.strip()

        # Generate TTS audio
        base_name = uuid.uuid4().hex
        mp3_path = os.path.join(AUDIO_DIR, f"{base_name}.mp3")
        wav_path = os.path.join(AUDIO_DIR, f"{base_name}.wav")

        chunks = []
        sentences = split_sentences(narration)
        current_chunk = ""
        for s in sentences:
            if len(current_chunk) + len(s) > 1000 and current_chunk:
                chunks.append(current_chunk.strip())
                current_chunk = s + " "
            else:
                current_chunk += s + " "
        if current_chunk.strip():
            chunks.append(current_chunk.strip())
        if not chunks:
            chunks = [narration]

        chunk_files = []
        for i, chunk in enumerate(chunks):
            r = http_requests.post(
                "https://api.inworld.ai/tts/v1/voice",
                headers={
                    "Authorization": f"Basic {get_inworld_key()}",
                    "Content-Type": "application/json",
                },
                json={"text": chunk, "voiceId": iw_voice, "modelId": "inworld-tts-1.5-max"},
                timeout=60,
            )
            r.raise_for_status()
            audio_data = base64.b64decode(r.json().get("audioContent", ""))
            cp = os.path.join(AUDIO_DIR, f"{base_name}_cw_chunk{i}.mp3")
            with open(cp, "wb") as f:
                f.write(audio_data)
            chunk_files.append(cp)

        if len(chunk_files) == 1:
            os.rename(chunk_files[0], mp3_path)
        else:
            concat_path = os.path.join(AUDIO_DIR, f"{base_name}_cw_concat.txt")
            with open(concat_path, "w") as f:
                for cf in chunk_files:
                    f.write(f"file '{cf}'\n")
            subprocess.run([
                "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                "-i", concat_path, "-c", "copy", mp3_path,
            ], capture_output=True, check=True)
            os.remove(concat_path)
            for cf in chunk_files:
                os.remove(cf)

        subprocess.run(["ffmpeg", "-y", "-i", mp3_path, wav_path],
                       capture_output=True, check=True)

        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", wav_path],
            capture_output=True, text=True,
        )
        audio_dur = float(probe.stdout.strip())

        resolutions = {
            ("landscape", "720p"): (1280, 720),
            ("landscape", "1080p"): (1920, 1080),
            ("portrait", "720p"): (720, 1280),
            ("portrait", "1080p"): (1080, 1920),
        }
        out_w, out_h = resolutions.get((orientation, resolution), (1920, 1080))

        code_img_path = os.path.join(AUDIO_DIR, f"{base_name}_code.png")
        # Use vb.net lexer for Xojo syntax highlighting
        img_w, img_h = render_code_image(code, out_w, out_h, code_img_path, language="vb.net")

        video_path = os.path.join(AUDIO_DIR, f"{base_name}.mp4")

        if img_h <= out_h:
            vf = "format=yuv420p"
        else:
            scroll_dist = img_h - out_h
            vf = (
                f"crop={out_w}:{out_h}:0:'min({scroll_dist},{scroll_dist}*t/{audio_dur})',"
                f"format=yuv420p"
            )

        subprocess.run([
            "ffmpeg", "-y",
            "-loop", "1", "-i", code_img_path,
            "-i", wav_path,
            "-c:v", "libx264", "-preset", "fast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k",
            "-vf", vf,
            "-r", "30",
            "-shortest", video_path,
        ], capture_output=True, check=True)
        os.remove(code_img_path)

        return jsonify({
            "url": f"/static/audio/{base_name}.wav",
            "mp3_url": f"/static/audio/{base_name}.mp3",
            "video_url": f"/static/audio/{base_name}.mp4",
            "narration": narration,
        })
    except Exception as e:
        log.error(f"CODE WALKTHROUGH ERROR: {e}")
        log.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 500

# ---------------------------------------------------------------------------
# Route 6: Get history
# ---------------------------------------------------------------------------

@app.route("/history", methods=["GET"])
def get_history():
    return jsonify(load_history())

# ---------------------------------------------------------------------------
# Route 7: Delete history item
# ---------------------------------------------------------------------------

@app.route("/history/<item_id>", methods=["DELETE"])
def delete_history(item_id):
    history = load_history()
    history = [h for h in history if h["id"] != item_id]
    save_history(history)
    return jsonify({"ok": True})

# ---------------------------------------------------------------------------
# Route 8: Serve audio/video files
# ---------------------------------------------------------------------------

@app.route("/static/audio/<path:name>")
def audio(name):
    return send_from_directory(AUDIO_DIR, name)

# ---------------------------------------------------------------------------
# Route 9: List Xojo source modules
# ---------------------------------------------------------------------------

@app.route("/xojo-source")
def xojo_source_list():
    """Return a list of .xojo_code module files."""
    modules = []
    if os.path.isdir(XOJO_DIR):
        for f in sorted(os.listdir(XOJO_DIR)):
            if f.endswith(".xojo_code"):
                modules.append(f)
    return jsonify({"modules": modules})

# ---------------------------------------------------------------------------
# Route 10: View a single Xojo module source
# ---------------------------------------------------------------------------

@app.route("/xojo-source/<module_name>")
def xojo_source_view(module_name):
    """Return the source code of a single .xojo_code module."""
    if not module_name.endswith(".xojo_code"):
        module_name += ".xojo_code"
    path = os.path.join(XOJO_DIR, module_name)
    if not os.path.exists(path):
        return jsonify({"error": "Module not found"}), 404
    with open(path) as f:
        source = f.read()
    return jsonify({"module": module_name, "source": source})

# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5091, use_reloader=False)
