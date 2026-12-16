import glob
import os
import re
import shutil
import time
from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    url_for,
)
import yt_dlp

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-prod")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOAD_FOLDER = os.path.join(BASE_DIR, "downloads")
os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)

ALLOWED_QUALITIES = {"128", "192", "320"}
MAX_FILE_AGE_SECONDS = 15 * 60
DEFAULT_WINDOWS_FFMPEG_BIN = r"C:\ffmpeg\ffmpeg-master-latest-win64-gpl-shared\bin"
DEFAULT_COOKIES_FILE = os.path.join(BASE_DIR, "cookies.txt")
SW_FILE = os.path.join(BASE_DIR, "sw.js")
VERIFICATION_FILE_PATTERN = re.compile(r"^[A-Za-z0-9._-]+\.(html|txt|xml|js)$")


def get_base_url() -> str:
    env_url = (os.environ.get("SITE_URL") or "").strip().rstrip("/")
    if env_url:
        return env_url
    return request.url_root.rstrip("/")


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


def get_cookies_file() -> str | None:
    env_cookies = (os.environ.get("YTDLP_COOKIES_FILE") or "").strip()
    if env_cookies and os.path.isfile(env_cookies) and os.path.getsize(env_cookies) > 0:
        return env_cookies
    if os.path.isfile(DEFAULT_COOKIES_FILE) and os.path.getsize(DEFAULT_COOKIES_FILE) > 0:
        return DEFAULT_COOKIES_FILE
    return None


def find_deno_path() -> str | None:
    which_deno = shutil.which("deno")
    if which_deno:
        return which_deno

    user_profile = os.environ.get("USERPROFILE", "")
    local_app_data = os.environ.get("LOCALAPPDATA", "")

    candidate_patterns = [
        os.path.join(user_profile, ".deno", "bin", "deno.exe"),
        os.path.join(local_app_data, "Microsoft", "WinGet", "Packages", "*Deno*", "**", "deno.exe"),
        os.path.join(local_app_data, "Programs", "**", "deno.exe"),
    ]

    for pattern in candidate_patterns:
        if not pattern.startswith(os.sep) and not re.match(r"^[A-Za-z]:\\", pattern):
            continue
        for match in glob.glob(pattern, recursive=True):
            if os.path.isfile(match):
                return match

    return None


def get_js_runtimes() -> dict | None:
    runtimes: dict = {}
    deno_path = find_deno_path()
    if deno_path:
        runtimes["deno"] = {"path": deno_path}

    node_path = shutil.which("node")
    if node_path:
        runtimes["node"] = {"path": node_path}

    return runtimes or None


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|｜]+', "_", name).strip()
    return cleaned[:100] or "audio"


def cleanup_old_files(folder: str, max_age_seconds: int = MAX_FILE_AGE_SECONDS) -> None:
    now = time.time()
    try:
        entries = os.listdir(folder)
    except OSError:
        return

    for filename in entries:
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


def build_ydl_opts(download: bool, quality: str = "128", ffmpeg_loc: str | None = None) -> dict:
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 15,
    }

    js_runtimes = get_js_runtimes()
    if js_runtimes:
        opts["js_runtimes"] = js_runtimes

    cookies_file = get_cookies_file()
    if cookies_file:
        opts["cookiefile"] = cookies_file

    if not download:
        opts["skip_download"] = True
    else:
        opts.update({
            "format": "bestaudio[ext=m4a]/bestaudio/best",
            "retries": 3,
            "fragment_retries": 3,
            "outtmpl": os.path.join(DOWNLOAD_FOLDER, "%(id)s.%(ext)s"),
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": quality,
            }],
        })
        if ffmpeg_loc:
            opts["ffmpeg_location"] = ffmpeg_loc

    return opts


@app.route("/robots.txt")
def robots_txt():
    base_url = get_base_url()
    content = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /api/\n"
        f"Sitemap: {base_url}/sitemap.xml\n"
    )
    return Response(content, mimetype="text/plain; charset=utf-8")


@app.route("/sitemap.xml")
def sitemap_xml():
    base_url = get_base_url()
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        "  <url>\n"
        f"    <loc>{base_url}/</loc>\n"
        "    <changefreq>weekly</changefreq>\n"
        "    <priority>1.0</priority>\n"
        "  </url>\n"
        "</urlset>\n"
    )
    return Response(xml, mimetype="application/xml; charset=utf-8")


@app.route("/sw.js")
def service_worker():
    if os.path.isfile(SW_FILE):
        response = make_response(send_from_directory(BASE_DIR, "sw.js", mimetype="application/javascript"))
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache"
        return response
    return "Service Worker not found", 404


@app.route("/api/info", methods=["POST"])
def video_info():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "Please enter a valid YouTube URL."}), 400

    try:
        ydl_opts = build_ydl_opts(download=False)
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

            ydl_opts = build_ydl_opts(download=True, quality=quality, ffmpeg_loc=ffmpeg_loc)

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

    return render_template("index.html", site_url=get_base_url())


@app.route("/<path:filename>")
def serve_root_verification_file(filename: str):
    if "/" in filename or "\\" in filename:
        return "Not Found", 404
    if VERIFICATION_FILE_PATTERN.match(filename):
        full_path = os.path.abspath(os.path.join(BASE_DIR, filename))
        base_abs = os.path.abspath(BASE_DIR)
        if full_path.startswith(base_abs + os.sep) and os.path.isfile(full_path):
            mimetype = "application/javascript" if filename.endswith(".js") else None
            return send_from_directory(BASE_DIR, filename, mimetype=mimetype)
    return "Not Found", 404


if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    port = int(os.environ.get("PORT", "5000"))
    app.run(debug=debug_mode, host="0.0.0.0", port=port)
    