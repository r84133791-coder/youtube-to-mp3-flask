# YouTube to MP3 Downloader (Flask + yt-dlp + FFmpeg)

A local web application built with **Flask**, **yt-dlp**, and **FFmpeg** that downloads audio from a single YouTube video URL and converts it into an MP3 file.

## Features
- Download single-video audio (`noplaylist: True`) and convert to MP3 (`128`, `192`, or `320` kbps)
- Clean filename sanitization
- Loading state (`Converting...`) while processing
- Automatic cleanup of old temporary/downloaded files in `downloads/`

## Setup (Windows)
1. Install Python dependencies:
   ```bash
   pip install -r requirements.txt