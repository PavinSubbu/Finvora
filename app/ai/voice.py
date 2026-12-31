"""Optional local-only voice support for ASTRA (STT and TTS).

No model downloads, no network calls and no cloud transcription are performed.
If a local tool is not installed, capabilities report unavailable and the UI
degrades gracefully to text input. Audio never leaves the local server.
"""

import json as jsonlib
import os
import shutil
import subprocess
import tempfile
import wave
from typing import Dict, Optional

MAX_AUDIO_BYTES = 900 * 1024  # Leaves headroom inside the 1 MB request limit.
ALLOWED_AUDIO_EXTENSIONS = (".wav", ".mp3", ".ogg", ".m4a", ".webm", ".flac")
MAX_TTS_CHARS = 1200
VOICE_TEMP_DIR = os.environ.get(
    "ASTRA_VOICE_TMP_DIR", os.path.join(tempfile.gettempdir(), "finvora-voice")
)

_STT_CANDIDATES = (
    ("whisper.cpp", ("whisper-cli", "whisper-cpp")),
    ("whisper", ("whisper",)),
)
_TTS_CANDIDATES = (
    ("piper", ("piper",)),
    ("espeak", ("espeak-ng", "espeak")),
)


def _find_binary(candidates):
    explicit = os.environ.get("ASTRA_WHISPER_BIN") or ""
    if candidates is not None and explicit and os.path.basename(candidates[0]).startswith("whisper"):
        if os.path.isfile(explicit) and os.access(explicit, os.X_OK):
            return explicit
    for name in candidates:
        path = shutil.which(name)
        if path:
            return path
    return ""


def _python_module_available(module_name):
    try:
        import importlib.util

        return importlib.util.find_spec(module_name) is not None
    except Exception:
        return False


def _local_path(env_name: str, allow_file: bool = True, allow_dir: bool = False) -> str:
    """Return an existing local model path; never download or expand URLs."""

    raw = (os.environ.get(env_name) or "").strip()
    if not raw or "://" in raw:
        return ""
    candidate = os.path.abspath(os.path.expanduser(raw))
    if allow_file and os.path.isfile(candidate):
        return candidate
    if allow_dir and os.path.isdir(candidate):
        return candidate
    return ""


def _stt_model_ready(engine: str) -> bool:
    if engine in {"whisper.cpp", "whisper"}:
        return bool(_local_path("ASTRA_WHISPER_MODEL", allow_file=True))
    if engine == "faster-whisper":
        return bool(_local_path("ASTRA_WHISPER_MODEL", allow_file=False, allow_dir=True))
    if engine == "vosk":
        return bool(_local_path("ASTRA_VOSK_MODEL", allow_file=False, allow_dir=True))
    return False


def _tts_model_ready(engine: str) -> bool:
    if engine == "piper":
        return bool(_local_path("ASTRA_PIPER_MODEL", allow_file=True))
    if engine == "espeak":
        return bool(_find_binary(("espeak-ng", "espeak")))
    return False


def detect_stt_engine() -> str:
    """Return the preferred local STT engine name or empty string."""

    for engine, binaries in _STT_CANDIDATES:
        if engine == "espeak":
            continue
        if _find_binary(binaries):
            return engine
    if _python_module_available("faster_whisper"):
        return "faster-whisper"
    if _python_module_available("vosk"):
        return "vosk"
    return ""


def detect_tts_engine() -> str:
    for engine, binaries in _TTS_CANDIDATES:
        if engine == "espeak":
            engine_name = "espeak"
        else:
            engine_name = engine
        if _find_binary(binaries):
            return engine_name
    return ""


def voice_status() -> Dict[str, object]:
    stt_engine = detect_stt_engine()
    tts_engine = detect_tts_engine()
    stt_ready = bool(stt_engine and _stt_model_ready(stt_engine))
    tts_ready = bool(tts_engine and _tts_model_ready(tts_engine))
    if stt_ready or tts_ready:
        message = "Local voice tools are ready."
    elif stt_engine or tts_engine:
        message = (
            "A local voice tool is installed, but its local model path is not configured. "
            "Text chat remains fully available."
        )
    else:
        message = "Local voice tools are not installed. Text chat remains fully available."
    return {
        "stt_available": bool(stt_engine),
        "tts_available": bool(tts_engine),
        "stt_engine": stt_engine,
        "tts_engine": tts_engine,
        "stt_ready": stt_ready,
        "tts_ready": tts_ready,
        "stt_model_configured": stt_ready,
        "tts_model_configured": tts_ready,
        "local_only": True,
        "cloud_transcription": False,
        "auto_download": False,
        "max_audio_bytes": MAX_AUDIO_BYTES,
        "max_tts_chars": MAX_TTS_CHARS,
        "allowed_extensions": list(ALLOWED_AUDIO_EXTENSIONS),
        "message": message,
    }


def transcribe_audio(audio_bytes: bytes, filename: str, language: str = "auto") -> Dict[str, object]:
    """Transcribe audio using an installed local engine only.

    Returns {"ok": True, "text": ...} or {"ok": False, "error": ..., "code": ...}.
    The audio is written to a short-lived private temp file and removed.
    """

    if not isinstance(audio_bytes, (bytes, bytearray)) or not audio_bytes:
        return {"ok": False, "error": "Audio data is required.", "code": "invalid_audio"}
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        return {
            "ok": False,
            "error": "Audio recording is too large. Keep it under 900 KB.",
            "code": "audio_too_large",
        }
    safe_name = os.path.basename(filename or "recording.webm")
    extension = os.path.splitext(safe_name)[1].lower()
    if extension not in ALLOWED_AUDIO_EXTENSIONS:
        return {
            "ok": False,
            "error": "Unsupported audio format. Use WAV, MP3, OGG, M4A, WebM or FLAC.",
            "code": "unsupported_format",
        }
    engine = detect_stt_engine()
    if not engine:
        return {
            "ok": False,
            "error": "Local speech-to-text is not installed. Type your message instead.",
            "code": "stt_unavailable",
        }
    whisper_model = ""
    vosk_model = ""
    if engine in {"whisper.cpp", "whisper"}:
        whisper_model = _local_path("ASTRA_WHISPER_MODEL", allow_file=True)
        if not whisper_model:
            return {
                "ok": False,
                "error": "Local Whisper model is not configured. Set ASTRA_WHISPER_MODEL to an existing local file; models are never downloaded automatically.",
                "code": "stt_model_missing",
            }
    elif engine == "faster-whisper":
        whisper_model = _local_path(
            "ASTRA_WHISPER_MODEL", allow_file=False, allow_dir=True
        )
        if not whisper_model:
            return {
                "ok": False,
                "error": "Local faster-whisper model directory is not configured. Set ASTRA_WHISPER_MODEL to an existing local directory; models are never downloaded automatically.",
                "code": "stt_model_missing",
            }
    elif engine == "vosk":
        vosk_model = _local_path("ASTRA_VOSK_MODEL", allow_file=False, allow_dir=True)
        if not vosk_model:
            return {
                "ok": False,
                "error": "Local Vosk model directory is not configured. Set ASTRA_VOSK_MODEL to an existing local directory; models are never downloaded automatically.",
                "code": "stt_model_missing",
            }
    os.makedirs(VOICE_TEMP_DIR, mode=0o700, exist_ok=True)
    handle, temp_path = tempfile.mkstemp(
        prefix="astra-audio-", suffix=extension, dir=VOICE_TEMP_DIR
    )
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(bytes(audio_bytes))
        os.chmod(temp_path, 0o600)
        if engine in {"whisper.cpp", "whisper"}:
            binary = _find_binary(
                ("whisper-cli", "whisper-cpp", "main")
                if engine == "whisper.cpp"
                else ("whisper",)
            )
            if not binary:
                return {
                    "ok": False,
                    "error": "Local speech-to-text binary is unavailable.",
                    "code": "stt_unavailable",
                }
            command = [binary]
            if engine == "whisper.cpp":
                command += [
                    "-m",
                    whisper_model,
                    "-f",
                    temp_path,
                    "-otxt",
                    "-of",
                    temp_path + ".out",
                ]
            else:
                command += [
                    temp_path,
                    "--model",
                    whisper_model,
                    "--output_dir",
                    VOICE_TEMP_DIR,
                    "--output_format",
                    "txt",
                ]
            try:
                completed = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    timeout=90,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                return {
                    "ok": False,
                    "error": "Local speech-to-text failed safely.",
                    "code": "stt_failed",
                }
            if completed.returncode != 0:
                return {
                    "ok": False,
                    "error": "Local speech-to-text could not process the recording.",
                    "code": "stt_failed",
                }
            transcript = (completed.stdout or "").strip()
            output_txt = (
                temp_path + ".out.txt"
                if engine == "whisper.cpp"
                else os.path.join(
                    VOICE_TEMP_DIR,
                    os.path.splitext(os.path.basename(temp_path))[0] + ".txt",
                )
            )
            if os.path.exists(output_txt):
                with open(output_txt, "r", encoding="utf-8", errors="replace") as stream:
                    transcript = stream.read().strip()
                try:
                    os.unlink(output_txt)
                except OSError:
                    pass
            return {"ok": True, "text": transcript[:4000], "engine": engine}
        if engine == "faster-whisper":
            try:
                from faster_whisper import WhisperModel

                model = WhisperModel(
                    whisper_model,
                    device="cpu",
                    compute_type="int8",
                    local_files_only=True,
                )
                language_arg = language if language in {"en", "ta"} else None
                segments, _info = model.transcribe(
                    temp_path, language=language_arg
                )
                transcript = " ".join(
                    segment.text.strip() for segment in segments
                ).strip()
                return {"ok": True, "text": transcript[:4000], "engine": engine}
            except Exception:
                return {
                    "ok": False,
                    "error": "Local speech-to-text failed safely (local model only).",
                    "code": "stt_failed",
                }
        if engine == "vosk":
            try:
                import vosk

                if hasattr(vosk, "SetLogLevel"):
                    vosk.SetLogLevel(-1)
                with wave.open(temp_path, "rb") as wav_file:
                    if wav_file.getnchannels() != 1 or wav_file.getsampwidth() != 2:
                        return {
                            "ok": False,
                            "error": "Vosk requires mono 16-bit PCM WAV audio.",
                            "code": "stt_failed",
                        }
                    sample_rate = wav_file.getframerate()
                    model = vosk.Model(vosk_model)
                    recognizer = vosk.KaldiRecognizer(model, sample_rate)
                    parts = []
                    while True:
                        frames = wav_file.readframes(4000)
                        if not frames:
                            break
                        if recognizer.AcceptWaveform(frames):
                            piece = jsonlib.loads(
                                recognizer.Result() or "{}"
                            ).get("text", "")
                            if piece:
                                parts.append(piece)
                    tail = jsonlib.loads(
                        recognizer.FinalResult() or "{}"
                    ).get("text", "")
                    if tail:
                        parts.append(tail)
                return {
                    "ok": True,
                    "text": " ".join(parts).strip()[:4000],
                    "engine": engine,
                }
            except Exception:
                return {
                    "ok": False,
                    "error": "Local speech-to-text failed safely.",
                    "code": "stt_failed",
                }
        return {
            "ok": False,
            "error": "Installed speech-to-text engine needs configuration.",
            "code": "stt_not_configured",
        }
    finally:
        try:
            os.unlink(temp_path)
        except OSError:
            pass


def synthesize_text(text: str, language: str = "en") -> Dict[str, object]:
    """Synthesize speech locally. Returns {"ok": True, "audio/path", "mime"}."""

    if not isinstance(text, str) or not text.strip():
        return {"ok": False, "error": "Text is required.", "code": "invalid_text"}
    text = text.strip()
    if len(text) > MAX_TTS_CHARS:
        text = text[:MAX_TTS_CHARS]
    engine = detect_tts_engine()
    if not engine:
        return {
            "ok": False,
            "error": "Local text-to-speech is not installed.",
            "code": "tts_unavailable",
        }
    os.makedirs(VOICE_TEMP_DIR, mode=0o700, exist_ok=True)
    handle, temp_path = tempfile.mkstemp(
        prefix="astra-tts-", suffix=".wav", dir=VOICE_TEMP_DIR
    )
    os.close(handle)
    try:
        if engine == "piper":
            binary = _find_binary(("piper",))
            model = _local_path("ASTRA_PIPER_MODEL", allow_file=True)
            if not binary or not model:
                os.unlink(temp_path)
                return {
                    "ok": False,
                    "error": "Local Piper voice model is not configured. Set ASTRA_PIPER_MODEL to an existing local file.",
                    "code": "tts_not_configured",
                }
            try:
                completed = subprocess.run(
                    [binary, "-m", model, "-f", temp_path],
                    input=text,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                os.unlink(temp_path)
                return {
                    "ok": False,
                    "error": "Local text-to-speech failed safely.",
                    "code": "tts_failed",
                }
            if completed.returncode != 0 or os.path.getsize(temp_path) == 0:
                os.unlink(temp_path)
                return {
                    "ok": False,
                    "error": "Local text-to-speech failed safely.",
                    "code": "tts_failed",
                }
        else:
            binary = _find_binary(("espeak-ng", "espeak"))
            if not binary:
                os.unlink(temp_path)
                return {
                    "ok": False,
                    "error": "Local text-to-speech binary is unavailable.",
                    "code": "tts_unavailable",
                }
            voice = "ta" if language == "ta" else "en"
            try:
                completed = subprocess.run(
                    [binary, "-v", voice, "-w", temp_path, text],
                    capture_output=True,
                    timeout=30,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                os.unlink(temp_path)
                return {
                    "ok": False,
                    "error": "Local text-to-speech failed safely.",
                    "code": "tts_failed",
                }
            if completed.returncode != 0:
                os.unlink(temp_path)
                return {
                    "ok": False,
                    "error": "Local text-to-speech failed safely.",
                    "code": "tts_failed",
                }
        with open(temp_path, "rb") as stream:
            audio = stream.read()
        os.unlink(temp_path)
        return {"ok": True, "audio": audio, "mime": "audio/wav", "engine": engine}
    finally:
        if os.path.exists(temp_path):
            try:
                os.unlink(temp_path)
            except OSError:
                pass
