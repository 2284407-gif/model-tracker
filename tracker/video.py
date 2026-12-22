"""Download a short video and send it to Telegram, so an interview alert comes with
a file that can be saved and posted straight away.

Only videos up to MAX_SECONDS are fetched (a full interview is too long to post and
too big for a Telegram bot, which takes files up to 50 MB). If YouTube refuses the
download, the alert still has the link.

python -m tracker.video URL [caption]   fetch one video and send it (used for a test run)
"""
import os
import shutil
import sys
import tempfile

MAX_SECONDS = 180
MAX_BYTES = 48 * 1024 * 1024


def fetch(url, folder):
    """Path of the downloaded mp4, or None (with the reason printed)."""
    try:
        import yt_dlp
    except ImportError:
        print("  video: yt-dlp is not installed")
        return None
    merge = bool(shutil.which("ffmpeg"))
    opts = {
        "quiet": True, "no_warnings": True, "noplaylist": True, "noprogress": True,
        "outtmpl": os.path.join(folder, "%(id)s.%(ext)s"),
        # with ffmpeg: up to 720p video + audio merged; without: the best single mp4
        "format": ("bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b" if merge
                   else "b[ext=mp4][height<=720]/b[ext=mp4]/b"),
        "merge_output_format": "mp4",
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            dur = info.get("duration") or 0
            if not dur or dur > MAX_SECONDS:
                print("  video: %ss long, sending the link only" % dur)
                return None
            ydl.process_info(info)
            path = ydl.prepare_filename(info)
            if not path.endswith(".mp4"):
                path = os.path.splitext(path)[0] + ".mp4"
    except Exception as e:
        print("  video: download failed:", str(e)[:200])
        return None
    if not os.path.exists(path) or os.path.getsize(path) > MAX_BYTES:
        print("  video: file missing or over 48 MB")
        return None
    return path


def send(url, caption):
    """Fetch the video at url and send it to Telegram. True if it went out."""
    from .notify import telegram_video
    with tempfile.TemporaryDirectory() as d:
        path = fetch(url, d)
        if not path:
            return False
        try:
            return telegram_video(path, caption)
        except Exception as e:
            print("  video: telegram send failed:", str(e)[:200])
            return False


if __name__ == "__main__":
    ok = send(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else sys.argv[1])
    print("video sent" if ok else "video not sent")
