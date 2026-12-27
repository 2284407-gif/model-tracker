"""Optional offline transcription when the source has no usable English captions."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def runtime():
    root = os.environ.get("CLIPPER_SPEECH_DIR")
    if root:
        return Path(root)
    return Path(os.environ.get("LOCALAPPDATA", ".")) / "AnikaInterviewClipper" / "speech-base-en-v1"


def transcribe(audio):
    """Keep the optional native speech libraries isolated from the clipper process."""
    env = dict(os.environ, HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", __file__, str(audio)],
                          env=env, capture_output=True, timeout=1200, check=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return [(float(t), w) for t, w in json.loads(proc.stdout)]


def words_for(url, options):
    if not (runtime() / "base.en" / "model.bin").is_file():
        return []
    import yt_dlp
    with tempfile.TemporaryDirectory() as folder:
        opts = dict(options, format="bestaudio[ext=m4a]/bestaudio", retries=2,
                    outtmpl=os.path.join(folder, "voice.%(ext)s"))
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            audio = ydl.prepare_filename(info)
        return transcribe(audio)


def _decode(audio):
    root = runtime()
    sys.path.insert(0, str(root / "speech-lib"))
    import numpy as np
    from faster_whisper import WhisperModel
    model = WhisperModel(str(root / "base.en"), device="cpu", compute_type="int8",
                         cpu_threads=min(8, os.cpu_count() or 2), local_files_only=True)
    # Feed PCM rather than relying on a particular PyAV decoder version.
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-i", audio, "-vn", "-ac", "1",
           "-ar", "16000", "-f", "s16le", "pipe:1"]
    out, offset = [], 0
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as decoder:
        while pcm := decoder.stdout.read(16000 * 2 * 600):  # at most ten minutes of audio in RAM
            data = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
            segments, _ = model.transcribe(data, language="en", word_timestamps=True, beam_size=3,
                                           condition_on_previous_text=False)
            for segment in segments:
                for word in segment.words or []:
                    text = word.word.strip()
                    if not text:
                        continue
                    if out and text.startswith(("-", ",", ".", "?", "!", "'")):
                        out[-1][1] += text
                    else:
                        out.append([round(offset + word.start, 3), text])
            offset += len(data) / 16000
        if decoder.wait():
            raise RuntimeError("audio decode failed")
    return out


if __name__ == "__main__":
    print(json.dumps(_decode(sys.argv[1])))
