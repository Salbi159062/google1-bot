import os
import re
import asyncio
from pathlib import Path

import discord
from discord.ext import commands

import aiohttp
import requests
import fitz  # PyMuPDF

from bs4 import BeautifulSoup
from dotenv import load_dotenv
import google.generativeai as genai

from logic import TextAnalysis

# ===================== ENV =====================

load_dotenv()  # Works locally. Does nothing harmful on Railway.

DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN")
GOOGLE_AI_KEY = os.getenv("GOOGLE_AI_KEY")
MAX_HISTORY = int(os.getenv("MAX_HISTORY", "15"))



# ===================== BOT SETUP =====================



# ===================== GEMINI =====================
genai.configure(api_key=GOOGLE_AI_KEY)

generation_config = genai.GenerationConfig(
    temperature=0.9,
    max_output_tokens=512
)

safety_settings = {
    "HARASSMENT": "BLOCK_ONLY_HIGH",
    "HATE": "BLOCK_ONLY_HIGH",
    "SEXUAL": "BLOCK_ONLY_HIGH",
    "DANGEROUS": "BLOCK_ONLY_HIGH"
}

model = genai.GenerativeModel(
    model_name="gemini-1.5-pro-latest",
    generation_config=generation_config,
    safety_settings=safety_settings
)

# ===================== DISCORD =====================
intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="/", intents=intents)

message_history: dict[int, list[str]] = {}

# ===================== VIEW =====================
class PersistentView(discord.ui.View):
    def __init__(self, owner):
        super().__init__(timeout=None)
        self.owner = owner

    @discord.ui.button(
        label="Translate",
        style=discord.ButtonStyle.green,
        custom_id="translate_btn"
    )
    async def translate_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):
        obj = TextAnalysis.memory[self.owner][-1]
        await interaction.response.send_message(
            obj.translation,
            ephemeral=True
        )

# ===================== HELPERS =====================
def clean_discord_message(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text)

def extract_url(text: str):
    match = re.search(r"https?://\S+", text)
    return match.group(0) if match else None

def update_history(user_id: int, text: str):
    message_history.setdefault(user_id, []).append(text)
    if len(message_history[user_id]) > MAX_HISTORY:
        message_history[user_id].pop(0)

def get_history(user_id: int) -> str:
    return "\n\n".join(message_history.get(user_id, []))

async def split_and_send(channel, text, limit=1800):
    for i in range(0, len(text), limit):
        await channel.send(text[i:i+limit])

# ===================== GEMINI =====================
async def gemini_text(prompt: str) -> str:
    try:
        response = model.generate_content(prompt)
        return response.text or "❌ Empty response"
    except Exception as e:
        return f"❌ Gemini error: {e}"

async def gemini_image(image_bytes: bytes, prompt: str) -> str:
    try:
        response = model.generate_content([
            {"mime_type": "image/jpeg", "data": image_bytes},
            prompt or "Describe this image"
        ])
        return response.text or "❌ Empty response"
    except Exception as e:
        return f"❌ Gemini error: {e}"

# ===================== SCRAPING =====================
def scrape_url(url: str) -> str:
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        html = requests.get(url, headers=headers, timeout=10).text
        soup = BeautifulSoup(html, "html.parser")
        return " ".join(p.text for p in soup.find_all("p"))
    except:
        return "Failed to scrape website."

# ===================== YOUTUBE =====================
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import TranscriptsDisabled
import urllib.parse as urlparse

def is_youtube(url):
    return "youtube.com" in url or "youtu.be" in url

def get_video_id(url):
    parsed = urlparse.urlparse(url)
    if "youtu.be" in parsed.netloc:
        return parsed.path[1:]
    if "youtube.com" in parsed.netloc:
        return urlparse.parse_qs(parsed.query).get("v", [None])[0]
    return None

def get_transcript(video_id):
    try:
        transcript = YouTubeTranscriptApi.get_transcript(video_id)
        return " ".join(i["text"] for i in transcript)
    except (KeyError, TranscriptsDisabled):
        return "Transcript unavailable."

# ===================== PDF =====================
async def read_pdf(data: bytes) -> str:
    text = ""
    with fitz.open(stream=data, filetype="pdf") as pdf:
        for page in pdf:
            text += page.get_text()
    return text

# ===================== EVENTS =====================
@bot.event
async def on_ready():
    print(f"✅ Logged in as {bot.user}")

@bot.command("start")
async def start(ctx, *, text: str):
    TextAnalysis(text, ctx.author.name)
    view = PersistentView(ctx.author.name)
    await ctx.send("Got your message, what should I do?..", view=view)

@bot.event
async def on_message(message: discord.Message):
    if message.author.bot or message.mention_everyone:
        return

    asyncio.create_task(process_message(message))
    await bot.process_commands(message)

# ===================== CORE =====================
async def process_message(message: discord.Message):
    if not (bot.user.mentioned_in(message) or isinstance(message.channel, discord.DMChannel)):
        return

    cleaned = clean_discord_message(message.content)
    user_id = message.author.id

    async with message.channel.typing():

        # RESET / CLEAN
        if "RESET" in cleaned or "CLEAN" in cleaned:
            message_history.pop(user_id, None)
            await message.channel.send("🧼 History reset.")
            return

        # IMAGE
        if message.attachments:
            att = message.attachments[0]
            async with aiohttp.ClientSession() as session:
                async with session.get(att.url) as r:
                    data = await r.read()

            if att.filename.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                reply = await gemini_image(data, cleaned)
                await split_and_send(message.channel, reply)
                return

            if att.filename.lower().endswith(".pdf"):
                pdf_text = await read_pdf(data)
                reply = await gemini_text(pdf_text[:6000])
                await split_and_send(message.channel, reply)
                return

        # URL / YOUTUBE
        url = extract_url(cleaned)
        if url:
            if is_youtube(url):
                vid = get_video_id(url)
                reply = await gemini_text(get_transcript(vid))
            else:
                reply = await gemini_text(scrape_url(url))
            await split_and_send(message.channel, reply)
            return

        # TEXT
        update_history(user_id, cleaned)
        response = await gemini_text(get_history(user_id))
        update_history(user_id, response)
        await split_and_send(message.channel, response)

# ===================== RUN =====================
bot.run(DISCORD_BOT_TOKEN)
