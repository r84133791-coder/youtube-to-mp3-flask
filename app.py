import os
import re
import shutil
import time
from flask import Flask, render_template, request, send_file, flash, redirect, url_for
import yt_dlp

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-prod")

# Folder where downloaded and converted MP3 files are stored
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOAD_FOLDER = os.path.join(BASE_DIR, "downloads")
os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)

ALLOWED_QUALITIES = {"128", "192", "320"}
MAX_FILE_AGE_SECONDS = 15 * 60  # 15 minutes


def get_ffmpeg_location() -> str | None:
    env_path = (os.environ.get("FFMPEG_LOCATION") or "").strip()
    if env_path:
        return env_path
    return shutil.which("ffmpeg")


def sanitize_filename(name: str) -> str:
    # Remove characters that are invalid or problematic in filenames
    cleaned = re.sub(r'[\\/:*?"<>|｜]+', "_", name).strip()
    return cleaned[:100] or "audio"


def cleanup_old_files(folder: str, max_age_seconds: int = MAX_FILE_AGE_SECONDS) -> None:
    # Delete temporary or old audio files so the folder stays clean
    now = time.time()
    for filename in os.listdir(folder):
        file_path = os.path.join(folder, filename)
        if not os.path.isfile(file_path):
            continue
        try:
            age = now - os.path.getmtime(file_path)
            if age > max_age_seconds:
                os.remove(file_path)
        except OSError:
            pass


@app.route("/", methods=["GET", "POST"])
def index():
    cleanup_old_files(DOWNLOAD_FOLDER)

    if request.method == "POST":
        url = (request.form.get("url") or "").strip()
        quality = (request.form.get("quality") or "192").strip()
        if quality not in ALLOWED_QUALITIES:
            quality = "192"

        if not url:
            flash("Please enter a YouTube link!")
            return redirect(url_for("index"))

        try:
            ydl_opts = {
                "format": "bestaudio/best",
                "noplaylist": True,
                "retries": 10,
                "fragment_retries": 10,
                "socket_timeout": 30,
                "outtmpl": os.path.join(DOWNLOAD_FOLDER, "%(id)s.%(ext)s"),
                "postprocessors": [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": quality,
                }],
            }

            ffmpeg_loc = get_ffmpeg_location()
            if ffmpeg_loc:
                ydl_opts["ffmpeg_location"] = ffmpeg_loc

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if not info:
                    raise ValueError("Could not retrieve video information.")
                video_id = info.get("id")
                if not video_id:
                    raise ValueError("Could not determine video ID.")
                title = info.get("title") or video_id

            mp3_path = os.path.join(DOWNLOAD_FOLDER, f"{video_id}.mp3")
            if not os.path.exists(mp3_path):
                raise FileNotFoundError("Failed to create MP3 file. Please check your FFmpeg setup.")

            clean_download_name = f"{sanitize_filename(title)}.mp3"

            return send_file(
                mp3_path,
                as_attachment=True,
                download_name=clean_download_name,
            )

        except Exception as e:
            clean_err = re.sub(r"\x1b\[[0-9;]*m", "", str(e))
            flash(f"An error occurred: {clean_err}")
            return redirect(url_for("index"))

    return render_template("index.html")


if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    port = int(os.environ.get("PORT", "5000"))
    app.run(debug=debug_mode, host="0.0.0.0", port=port)