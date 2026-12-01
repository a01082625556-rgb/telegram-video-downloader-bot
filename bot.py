import asyncio
import logging
import os
import re
import tempfile
from pathlib import Path

import yt_dlp
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

URL_REGEX = re.compile(r"https?://\S+")
MAX_TELEGRAM_BYTES = 49 * 1024 * 1024


def download_video(url: str, output_dir: str) -> Path:
    ydl_opts = {
        "outtmpl": os.path.join(output_dir, "%(title).60s.%(ext)s"),
        "format": (
            "best[filesize<48M][ext=mp4]/"
            "bestvideo[filesize<40M][ext=mp4]+bestaudio[filesize<8M][ext=m4a]/"
            "best[ext=mp4]/best"
        ),
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        filename = ydl.prepare_filename(info)
        mp4_path = Path(filename).with_suffix(".mp4")
        if mp4_path.exists():
            return mp4_path
        return Path(filename)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Send me any video URL and I will download and send the video back to you (up to 50 MB)."
    )


async def handle_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text or ""
    match = URL_REGEX.search(text)
    if not match:
        await update.message.reply_text("Please send a valid http:// or https:// video link.")
        return

    url = match.group(0)
    status_msg = await update.message.reply_text("Extracting and downloading video...")

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            video_path = await asyncio.to_thread(download_video, url, tmpdir)

            if not video_path.exists():
                await status_msg.edit_text("Could not extract a downloadable video from that URL.")
                return

            size = video_path.stat().st_size
            if size > MAX_TELEGRAM_BYTES:
                size_mb = size / (1024 * 1024)
                await status_msg.edit_text(
                    f"Video is {size_mb:.1f} MB, which exceeds Telegram's 50 MB bot upload limit."
                )
                return

            await status_msg.edit_text("Uploading to Telegram...")
            with open(video_path, "rb") as video_file:
                await update.message.reply_video(video=video_file, supports_streaming=True)
            await status_msg.delete()

    except Exception as exc:
        logger.exception("Failed to process %s", url)
        await status_msg.edit_text(f"Failed to download video: {exc}")


def main() -> None:
    token = os.environ["BOT_TOKEN"]
    app = Application.builder().token(token).concurrent_updates(True).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_url))

    webhook_url = os.environ.get("WEBHOOK_URL") or os.environ.get("RENDER_EXTERNAL_URL")
    if webhook_url:
        port = int(os.environ.get("PORT", 10000))
        app.run_webhook(
            listen="0.0.0.0",
            port=port,
            url_path=token,
            webhook_url=f"{webhook_url.rstrip('/')}/{token}",
        )
    else:
        app.run_polling()


if __name__ == "__main__":
    main()
