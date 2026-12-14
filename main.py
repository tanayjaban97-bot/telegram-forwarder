import os
import re
import asyncio
import tempfile
import threading
from flask import Flask
from telethon import TelegramClient, events
from telethon.sessions import StringSession

# --- Flask Server for Render Keep-Alive ---
app = Flask(__name__)

@app.route('/')
def home():
    return "Bot status: FULLY ACTIVE 24/7 & Listening for messages..."

def run_flask():
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port)

# --- Telegram Credentials ---
API_ID = int(os.environ.get("API_ID", 30611492))
API_HASH = os.environ.get("API_HASH", "b3171b81902e76cbbcd7f1d7e8470b88")
STRING_SESSION = os.environ.get("STRING_SESSION", "")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")

# --- Active Channel Mapping (Each source routes independently) ---
CHANNEL_MAPPING = {
    -1003236778734: {
        "destination": "godxwingo",
        "affiliate_link": "https://www.raxi888.com/#/register?invitationCode=39146145800"
    },
    -1004445044415: {
        "destination": "NumberShurshot",
        "affiliate_link": "https://www.dmfirst8.com/#/register?invitationCode=52199550527"
    }
}

def resolve_source_key(event, chat):
    if event.chat_id in CHANNEL_MAPPING:
        return event.chat_id

    username = getattr(chat, 'username', None)
    if username:
        uname_lower = username.lower()
        if uname_lower in CHANNEL_MAPPING:
            return uname_lower

    return None

SOURCE_CHANNELS = list(CHANNEL_MAPPING.keys())

user_client = TelegramClient(StringSession(STRING_SESSION), API_ID, API_HASH)
bot_client = TelegramClient("bot_session", API_ID, API_HASH)

def replace_links_in_text(text, replacement_link):
    if not text:
        return text
    url_pattern = re.compile(r'https?://[^\s]+|t\.me/[^\s]+|www\.[^\s]+', re.IGNORECASE)
    return url_pattern.sub(replacement_link, text)

async def send_media_via_bot(dest_channel, media_or_list, caption=None):
    # 1. Try direct transfer first
    try:
        await bot_client.send_file(dest_channel, media_or_list, caption=caption)
        return True
    except Exception as direct_err:
        print(f"[INFO] Direct media transfer fallback triggered: {direct_err}")

    # 2. Fallback: download via user_client and upload via bot_client
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            if isinstance(media_or_list, list):
                downloaded_paths = []
                for idx, item in enumerate(media_or_list):
                    try:
                        path = await user_client.download_media(item, file=os.path.join(tmpdir, f"file_{idx}"))
                        if path and os.path.exists(path) and os.path.getsize(path) > 0:
                            downloaded_paths.append(path)
                    except Exception as item_err:
                        print(f"[WARNING] Skipped an album media item during download: {item_err}")

                if downloaded_paths:
                    await bot_client.send_file(dest_channel, downloaded_paths, caption=caption)
                    return True
            else:
                path = await user_client.download_media(media_or_list, file=tmpdir)
                if path and os.path.exists(path) and os.path.getsize(path) > 0:
                    await bot_client.send_file(dest_channel, path, caption=caption)
                    return True
    except Exception as fallback_err:
        print(f"[WARNING] Fallback media upload failed: {fallback_err}")

    # 3. Last resort: send text/caption if available so the post isn't completely lost
    if caption:
        try:
            await bot_client.send_message(dest_channel, caption)
            print(f"[INFO] Media skipped, but caption/text sent to {dest_channel}.")
            return True
        except Exception as text_err:
            print(f"[ERROR] Failed sending fallback text to {dest_channel}: {text_err}")

    return False

processed_albums = set()

@user_client.on(events.NewMessage(chats=SOURCE_CHANNELS))
async def handler(event):
    try:
        chat = await event.get_chat()
        source_key = resolve_source_key(event, chat)

        if source_key is None or source_key not in CHANNEL_MAPPING:
            return

        config = CHANNEL_MAPPING[source_key]
        dest_channel = config["destination"]
        affiliate_link = config["affiliate_link"]

        if event.file and event.file.name and event.file.name.lower().endswith('.apk'):
            print(f"[SKIPPED] APK file detected from {source_key}.")
            return

        if event.grouped_id:
            if event.grouped_id in processed_albums:
                return

            processed_albums.add(event.grouped_id)
            asyncio.get_event_loop().call_later(45, processed_albums.discard, event.grouped_id)

            await asyncio.sleep(1.5)

            messages = await user_client.get_messages(event.chat_id, limit=10)
            group_msgs = [msg for msg in messages if msg.grouped_id == event.grouped_id]

            media_files = []
            album_caption = ""

            for msg in group_msgs:
                if msg.file and msg.file.name and msg.file.name.lower().endswith('.apk'):
                    continue
                if msg.media:
                    media_files.append(msg.media)
                if msg.raw_text and not album_caption:
                    album_caption = replace_links_in_text(msg.raw_text, affiliate_link)

            if media_files:
                media_files.reverse()
                sent = await send_media_via_bot(dest_channel, media_files, caption=album_caption)
                if sent:
                    print(f"[SUCCESS] Album forwarded via BOT from {source_key} -> {dest_channel}")
                else:
                    print(f"[SKIPPED] Album could not be forwarded from {source_key} -> {dest_channel}")
            return

        message_text = event.raw_text
        modified_text = replace_links_in_text(message_text, affiliate_link)

        if event.media:
            sent = await send_media_via_bot(dest_channel, event.media, caption=modified_text)
            if sent:
                print(f"[SUCCESS] Media message forwarded via BOT from {source_key} -> {dest_channel}")
            else:
                print(f"[SKIPPED] Media message had no sendable content from {source_key}")
        elif modified_text:
            await bot_client.send_message(dest_channel, modified_text)
            print(f"[SUCCESS] Message forwarded via BOT from {source_key} -> {dest_channel}")

    except Exception as e:
        print(f"[ERROR] {e}")

async def main():
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN environment variable is missing!")

    await user_client.start()
    await bot_client.start(bot_token=BOT_TOKEN)
    print("User client & Bot client are running and listening for messages...")

    await asyncio.gather(
        user_client.run_until_disconnected(),
        bot_client.run_until_disconnected()
    )

if __name__ == "__main__":
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()

    print("Starting Telegram Clients...")
    asyncio.run(main())
