import html
import logging
import os

from telegram import LinkPreviewOptions, Update
from telegram.constants import ParseMode
from telegram.ext import (
    ApplicationBuilder, CommandHandler, ContextTypes, MessageHandler, filters,
)

import scrapers

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

TOKEN = os.environ["BOT_TOKEN"]


def format_job(job: dict) -> str:
    esc = html.escape
    lines = [f"<b>{esc(job['title'] or 'Vakansiya')}</b>"]
    if job["company"]:
        lines.append(f"🏢 {esc(job['company'])}")
    if job["location"]:
        lines.append(f"📍 {esc(job['location'])}")
    if job["salary"]:
        lines.append(f"💰 {esc(job['salary'])}")
    if job["date"]:
        lines.append(f"📅 {esc(job['date'])}")
    lines.append(f'🔗 <a href="{esc(job["url"], quote=True)}">{esc(job["source"])}</a>')
    return "\n".join(lines)


async def run_search(update: Update, keyword: str):
    keyword = keyword.strip()
    if not keyword:
        await update.message.reply_text("Peşə yazın, məsələn: /jobs mühasib\nSend a profession, e.g. /jobs accountant")
        return

    await update.message.reply_text(f"🔎 Axtarılır: {keyword} ...")
    try:
        jobs, failed = await scrapers.search(keyword)
    except Exception:
        logging.exception("Search crashed")
        await update.message.reply_text("Xəta baş verdi, bir az sonra yenidən cəhd edin.")
        return

    if not jobs:
        msg = "Heç nə tapılmadı. Başqa açar söz yoxlayın (məs. 'satış', 'data', 'mühasib')."
        if failed:
            msg += f"\n(Mənbələrə qoşulmaq alınmadı: {', '.join(failed)})"
        await update.message.reply_text(msg)
        return

    text = "\n\n".join(format_job(j) for j in jobs)
    if failed:
        text += f"\n\n⚠️ Əlçatmaz mənbə: {html.escape(', '.join(failed))}"
    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Salam! Mənə peşə və ya açar söz yazın (məs. 'satış meneceri', 'data analitik') "
        "və ya /jobs <açar söz> istifadə edin. hellojob.az və Glorri-dən ən son vakansiyaları tapacağam."
    )


async def jobs_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await run_search(update, " ".join(context.args))


async def text_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await run_search(update, update.message.text)


def main():
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("jobs", jobs_cmd))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_msg))
    app.run_polling()


if __name__ == "__main__":
    main()

