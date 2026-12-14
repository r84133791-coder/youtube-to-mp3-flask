import os
import re
import shutil
import time
from flask import (
    Flask,
    render_template,
    request,
    send_file,
    send_from_directory,
    flash,
    redirect,
    url_for,
    jsonify,
)
import yt_dlp

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-prod")

# Folder where downloaded and converted MP3 files are stored
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOAD_FOLDER = os.path.join(BASE_DIR, "downloads")
os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)

ALLOWED_QUALITIES = {"128", "192", "320"}
MAX_FILE_AGE_SECONDS = 15 * 60  # 15 minutes
DEFAULT_WINDOWS_FFMPEG_BIN = r"C:\ffmpeg\ffmpeg-master-latest-win64-gpl-shared\bin"

# Allow only simple verification filenames in project root (e.g., monetag_123.html or verify.txt)
VERIFICATION_FILE_PATTERN = re.compile(r"^[A-Za-z0-9._-]+\.(html|txt|xml)$")


def get_ffmpeg_location() -> str | None:
    env_path = (os.environ.get("FFMPEG_LOCATION") or "").strip()
    if env_path and os.path.exists(env_path):
        return env_path

    which_path = shutil.which("ffmpeg")
    if which_path:
        return which_path

    if os.path.isdir(DEFAULT_WINDOWS_FFMPEG_BIN):
        return DEFAULT_WINDOWS_FFMPEG_BIN

    return None


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|｜]+', "_", name).strip()
    return cleaned[:100] or "audio"


def cleanup_old_files(folder: str, max_age_seconds: int = MAX_FILE_AGE_SECONDS) -> None:
    now = time.time()
    for filename in os.listdir(folder):
        file_path = os.path.join(folder, filename)
        if not os.path.isfile(file_path):
            continue
        try:
            if now - os.path.getmtime(file_path) > max_age_seconds:
                os.remove(file_path)
        except OSError:
            pass


def format_duration(seconds: int | float | None) -> str:
    if not seconds:
        return "Unknown"
    seconds = int(seconds)
    mins, secs = divmod(seconds, 60)
    hours, mins = divmod(mins, 60)
    return f"{hours}:{mins:02d}:{secs:02d}" if hours else f"{mins}:{secs:02d}"


@app.route("/<path:filename>")
def serve_root_verification_file(filename: str):
    if VERIFICATION_FILE_PATTERN.match(filename):
        full_path = os.path.join(BASE_DIR, filename)
        if os.path.isfile(full_path):
            return send_from_directory(BASE_DIR, filename)
    return "Not Found", 404


@app.route("/api/info", methods=["POST"])
def video_info():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "Please enter a valid YouTube URL."}), 400

    try:
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "skip_download": True,
            "socket_timeout": 12,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if not info:
                return jsonify({"error": "Could not fetch video details."}), 404

            return jsonify({
                "title": info.get("title") or "Untitled Audio",
                "thumbnail": info.get("thumbnail") or "",
                "duration": format_duration(info.get("duration")),
                "uploader": info.get("uploader") or "YouTube",
            })
    except Exception as e:
        clean_err = re.sub(r"\x1b\[[0-9;]*m", "", str(e))
        return jsonify({"error": clean_err}), 400


@app.route("/", methods=["GET", "POST"])
def index():
    cleanup_old_files(DOWNLOAD_FOLDER)

    if request.method == "POST":
        url = (request.form.get("url") or "").strip()
        quality = (request.form.get("quality") or "128").strip()
        if quality not in ALLOWED_QUALITIES:
            quality = "128"

        if not url:
            flash("Please enter a YouTube link!")
            return redirect(url_for("index"))

        try:
            ffmpeg_loc = get_ffmpeg_location()
            if not ffmpeg_loc:
                raise FileNotFoundError(
                    "FFmpeg was not found. Install FFmpeg or set FFMPEG_LOCATION to your bin folder."
                )

            ydl_opts = {
                "format": "bestaudio[ext=m4a]/bestaudio/best",
                "noplaylist": True,
                "retries": 3,
                "fragment_retries": 3,
                "socket_timeout": 15,
                "ffmpeg_location": ffmpeg_loc,
                "outtmpl": os.path.join(DOWNLOAD_FOLDER, "%(id)s.%(ext)s"),
                "postprocessors": [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": quality,
                }],
            }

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

            return send_file(
                mp3_path,
                as_attachment=True,
                download_name=f"{sanitize_filename(title)}.mp3",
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