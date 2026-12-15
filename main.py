import os
import re
import asyncio
import tempfile
import threading
from flask import Flask
from telethon import TelegramClient, events
from telethon.errors import FloodWaitError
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

REPLACEMENT_USERNAME = "@NextGen_Admin0"

# --- Active Channel Mapping ---
CHANNEL_MAPPING = {
    -1003236778734: {
        "name": "Channel-1",
        "destination": "godxwingo",
        "affiliate_link": "https://www.raxi888.com/#/register?invitationCode=39146145800",
    },
    -1001917289961: {
        "name": "Raxi Win game prediction",
        "destination": "NumberShurshot",
        "affiliate_link": "https://www.raxi11.com/#/register?invitationCode=123291271541",
    },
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
bot_client = TelegramClient(StringSession(), API_ID, API_HASH)

FULL_URL_REGEX = re.compile(r'(?:https?://|www\.|t\.me/)[^\s\]\)\}>"\']+', re.IGNORECASE)
BARE_DOMAIN_REGEX = re.compile(
    r'(?<![A-Za-z0-9@/\.\u2060])([A-Za-z0-9-]+)\.(win|com|net|org|in|vip|xyz|io|me|co|bet|club|top|site|online|app)(?![A-Za-z0-9-])',
    re.IGNORECASE
)
USERNAME_REGEX = re.compile(r'(?<![A-Za-z0-9_])@[A-Za-z0-9_]{3,}')
AFFILIATE_PLACEHOLDER = "__AFF_LINK_PLACEHOLDER__"

def clean_text_content(text, replacement_link):
    if not text:
        return text
    # 1. Full URLs ko placeholder se replace karo
    updated = FULL_URL_REGEX.sub(AFFILIATE_PLACEHOLDER, text)
    # 2. Bare domains (jaise RAXI.WIN) ko plain text banao (Word Joiner \u2060 daal kar auto-link break)
    updated = BARE_DOMAIN_REGEX.sub(lambda m: f"{m.group(1)}.\u2060{m.group(2)}", updated)
    # 3. @usernames replace karo
    updated = USERNAME_REGEX.sub(REPLACEMENT_USERNAME, updated)
    # 4. Affiliate link wapas restore karo
    updated = updated.replace(AFFILIATE_PLACEHOLDER, replacement_link)
    return updated

async def safe_bot_send_file(dest_channel, file_or_list, caption=None):
    while True:
        try:
            await bot_client.send_file(dest_channel, file_or_list, caption=caption)
            return True
        except FloodWaitError as fw:
            wait_sec = fw.seconds + 2
            print(f"[FLOODWAIT] Sleeping for {wait_sec}s before sending media to {dest_channel}...")
            await asyncio.sleep(wait_sec)
        except Exception:
            raise

async def safe_bot_send_message(dest_channel, text):
    while True:
        try:
            await bot_client.send_message(dest_channel, text)
            return True
        except FloodWaitError as fw:
            wait_sec = fw.seconds + 2
            print(f"[FLOODWAIT] Sleeping for {wait_sec}s before sending text to {dest_channel}...")
            await asyncio.sleep(wait_sec)
        except Exception:
            raise

async def send_media_via_bot(dest_channel, media_or_list, caption=None):
    # 1. Direct transfer try
    try:
        await safe_bot_send_file(dest_channel, media_or_list, caption=caption)
        return True
    except Exception as direct_err:
        print(f"[INFO] Direct media transfer fallback triggered: {direct_err}")

    # 2. Download via user_client & upload via bot_client
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            if isinstance(media_or_list, list):
                downloaded_paths = []
                for idx, item in enumerate(media_or_list):
                    try:
                        path = await user_client.download_media(
                            item, file=os.path.join(tmpdir, f"file_{idx}")
                        )
                        if path and os.path.exists(path) and os.path.getsize(path) > 0:
                            downloaded_paths.append(path)
                    except Exception as item_err:
                        print(f"[WARNING] Skipped an album media item during download: {item_err}")
                if downloaded_paths:
                    await safe_bot_send_file(dest_channel, downloaded_paths, caption=caption)
                    return True
            else:
                path = await user_client.download_media(media_or_list, file=tmpdir)
                if path and os.path.exists(path) and os.path.getsize(path) > 0:
                    await safe_bot_send_file(dest_channel, path, caption=caption)
                    return True
    except Exception as fallback_err:
        print(f"[WARNING] Fallback media upload failed: {fallback_err}")

    # 3. Last resort: caption/text bhej do
    if caption:
        try:
            await safe_bot_send_message(dest_channel, caption)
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
        route_label = config.get("name", str(source_key))
        dest_channel = config["destination"]
        affiliate_link = config["affiliate_link"]

        if event.file and event.file.name and event.file.name.lower().endswith('.apk'):
            print(f"[SKIPPED] APK file detected from {route_label} ({source_key}).")
            return

        if event.grouped_id:
            if event.grouped_id in processed_albums:
                return
            processed_albums.add(event.grouped_id)
            asyncio.get_running_loop().call_later(45, processed_albums.discard, event.grouped_id)
            await asyncio.sleep(1.5)

            messages = await user_client.get_messages(event.chat_id, limit=15)
            group_msgs = [msg for msg in messages if msg.grouped_id == event.grouped_id]
            group_msgs.sort(key=lambda m: m.id)

            media_files = []
            album_caption = ""
            for msg in group_msgs:
                if msg.file and msg.file.name and msg.file.name.lower().endswith('.apk'):
                    continue
                if msg.media:
                    media_files.append(msg.media)
                if msg.raw_text and not album_caption:
                    album_caption = clean_text_content(msg.raw_text, affiliate_link)

            if media_files:
                sent = await send_media_via_bot(dest_channel, media_files, caption=album_caption)
                if sent:
                    print(f"[SUCCESS] Album forwarded via BOT from {route_label} ({source_key}) -> {dest_channel}")
                else:
                    print(f"[SKIPPED] Album could not be forwarded from {route_label} ({source_key}) -> {dest_channel}")
            return

        message_text = event.raw_text
        modified_text = clean_text_content(message_text, affiliate_link)

        if event.media:
            sent = await send_media_via_bot(dest_channel, event.media, caption=modified_text)
            if sent:
                print(f"[SUCCESS] Media message forwarded via BOT from {route_label} ({source_key}) -> {dest_channel}")
            else:
                print(f"[SKIPPED] Media message had no sendable content from {route_label} ({source_key})")
        elif modified_text:
            await safe_bot_send_message(dest_channel, modified_text)
            print(f"[SUCCESS] Message forwarded via BOT from {route_label} ({source_key}) -> {dest_channel}")

    except Exception as e:
        print(f"[ERROR] {e}")

async def main():
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN environment variable is missing!")
    if not STRING_SESSION:
        raise ValueError("STRING_SESSION environment variable is missing!")

    await user_client.start()
    try:
        await user_client.get_dialogs()
    except Exception as e:
        print(f"[WARNING] Could not fetch dialogs: {e}")

    await bot_client.start(bot_token=BOT_TOKEN)
    print("User client & Bot client are running and listening for messages...")
    await asyncio.gather(
        user_client.run_until_disconnected(),
        bot_client.run_until_disconnected(),
    )

if __name__ == "__main__":
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()
    print("Starting Telegram Clients...")
    asyncio.run(main())
