import asyncio
import logging
import os
import random
import re
import sys
import tempfile
import time
from urllib.parse import urlparse

import requests
import yt_dlp
from dotenv import load_dotenv
from telethon import TelegramClient, events

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%d-%m-%Y %H:%M:%S",
)
log = logging.getLogger("xdllp")


def need(name):
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"Variável {name} ausente no .env")
    return value


def need_int(name):
    value = need(name)
    try:
        return int(value)
    except ValueError:
        sys.exit(f"Variável {name} precisa ser um número inteiro")


def parse_ids(raw):
    ids = set()
    for part in raw.replace(" ", "").split(","):
        if not part:
            continue
        try:
            ids.add(int(part))
        except ValueError:
            sys.exit(f"ALLOWED_IDS inválido: {part!r}")
    return ids


def parse_parallel(raw):
    try:
        return max(1, int(raw))
    except ValueError:
        sys.exit("MAX_PARALLEL precisa ser um número inteiro")


API_ID = need_int("API_ID")
API_HASH = need("API_HASH")
BOT_TOKEN = need("BOT_TOKEN")
ALLOWED_IDS = parse_ids(os.environ.get("ALLOWED_IDS", ""))
MAX_PARALLEL = parse_parallel(os.environ.get("MAX_PARALLEL", "3"))
COOKIES_FILE = os.environ.get("COOKIES_FILE", "").strip()

URL_RE = re.compile(
    r"https?://(?:www\.|mobile\.)?(?:x|twitter|fxtwitter|fixupx|vxtwitter)\.com/(\w+)/status/(\d+)",
    re.IGNORECASE,
)
MAX_SIZE = 2000 * 1024 * 1024
DEADLINE = 600
CACHE_LIMIT = 200
MAX_LINKS_PER_MESSAGE = 5
HEADERS = {"User-Agent": "Mozilla/5.0"}
FORMAT = "best[protocol^=http][ext=mp4]/best[protocol^=http]/best"
TOKEN_CHARS = "123456789abcdefghijklmnopqrstuvwxyz"

SEM = asyncio.Semaphore(MAX_PARALLEL)
CACHE = {}


class TooBig(Exception):
    pass


class Untrusted(Exception):
    pass


def trusted(url):
    host = urlparse(url).hostname or ""
    return host == "twimg.com" or host.endswith(".twimg.com")


def has_cookies():
    return bool(COOKIES_FILE) and os.path.exists(COOKIES_FILE)


def pick_video(media):
    for v in media.get("videos") or []:
        if v.get("url"):
            return v["url"]
    for m in media.get("all") or []:
        if m.get("type") in ("video", "gif") and m.get("url"):
            return m["url"]
    return None


def best_variant(details):
    for m in details:
        if m.get("type") not in ("video", "animated_gif"):
            continue
        variants = [
            v
            for v in (m.get("video_info") or {}).get("variants") or []
            if v.get("content_type") == "video/mp4" and v.get("url")
        ]
        if variants:
            return max(variants, key=lambda v: v.get("bitrate") or 0)["url"]
    return None


def make_caption(name, screen_name, text, post_url):
    head = f"{name or ''} (@{screen_name or ''})".strip()
    return f"{head}\n{post_url}\n\n{(text or '').strip()}"[:1024]


def from_fx(host, user, tweet_id, post_url):
    try:
        r = requests.get(
            f"https://{host}/{user}/status/{tweet_id}",
            headers=HEADERS,
            timeout=20,
        )
        if r.status_code != 200:
            log.warning("%s status %s", host, r.status_code)
            return None
        tweet = r.json().get("tweet") or {}
    except Exception as e:
        log.warning("%s falhou: %s", host, e)
        return None

    for source in (tweet, tweet.get("quote") or {}):
        url = pick_video(source.get("media") or {})
        if url:
            author = source.get("author") or {}
            return url, make_caption(
                author.get("name"), author.get("screen_name"), source.get("text"), post_url
            )
    return None


def from_vx(user, tweet_id, post_url):
    try:
        r = requests.get(
            f"https://api.vxtwitter.com/{user}/status/{tweet_id}",
            headers=HEADERS,
            timeout=20,
        )
        if r.status_code != 200:
            log.warning("vxtwitter status %s", r.status_code)
            return None
        tweet = r.json()
    except Exception as e:
        log.warning("vxtwitter falhou: %s", e)
        return None

    for source in (tweet, tweet.get("qrt") or {}):
        for m in source.get("media_extended") or []:
            if m.get("type") in ("video", "gif") and m.get("url"):
                return m["url"], make_caption(
                    source.get("user_name"),
                    source.get("user_screen_name"),
                    source.get("text"),
                    post_url,
                )
    return None


def from_syndication(tweet_id, post_url):
    try:
        r = requests.get(
            "https://cdn.syndication.twimg.com/tweet-result",
            params={
                "id": tweet_id,
                "lang": "en",
                "token": "".join(random.choices(TOKEN_CHARS, k=10)),
            },
            headers=HEADERS,
            timeout=20,
        )
        if r.status_code != 200:
            log.warning("syndication status %s", r.status_code)
            return None
        data = r.json()
    except Exception as e:
        log.warning("syndication falhou: %s", e)
        return None

    for source in (data, data.get("quoted_tweet") or {}, data.get("parent") or {}):
        url = best_variant(source.get("mediaDetails") or [])
        if url:
            author = source.get("user") or {}
            return url, make_caption(
                author.get("name"), author.get("screen_name"), source.get("text"), post_url
            )
    return None


def from_ytdlp(post_url):
    variants = []
    if has_cookies():
        variants.append(("cookies", {"cookiefile": COOKIES_FILE}))
    else:
        variants.append(("padrao", {}))
        variants.append(
            (
                "apis",
                {
                    "extractor_args": {
                        "twitter": {"api": ["graphql", "legacy", "syndication"]}
                    }
                },
            )
        )

    for name, extra in variants:
        opts = {
            "format": FORMAT,
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "socket_timeout": 20,
            **extra,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(post_url, download=False)
                if info.get("entries"):
                    info = next(e for e in info["entries"] if e)
                url = info.get("url")
                if not url:
                    formats = [f for f in info.get("formats") or [] if f.get("url")]
                    url = formats[-1]["url"] if formats else None
                if url:
                    return url, make_caption(
                        info.get("uploader"),
                        info.get("uploader_id"),
                        info.get("description"),
                        post_url,
                    )
        except Exception as e:
            log.warning("yt-dlp (%s) falhou: %s", name, e)
    return None


def resolve(user, tweet_id, post_url):
    sources = [
        ("fxtwitter", lambda: from_fx("api.fxtwitter.com", user, tweet_id, post_url)),
        ("fxtwitter/i", lambda: from_fx("api.fxtwitter.com", "i", tweet_id, post_url)),
        ("vxtwitter", lambda: from_vx(user, tweet_id, post_url)),
        ("vxtwitter/i", lambda: from_vx("i", tweet_id, post_url)),
        ("syndication", lambda: from_syndication(tweet_id, post_url)),
        ("yt-dlp", lambda: from_ytdlp(post_url)),
    ]
    if has_cookies():
        sources.insert(0, sources.pop())

    for name, fn in sources:
        try:
            found = fn()
        except Exception:
            log.exception("fonte %s quebrou", name)
            continue
        if found and trusted(found[0]):
            log.info("fonte usada: %s", name)
            return found
        log.info("fonte sem resultado: %s", name)
    return None


def download(url, path):
    start = time.monotonic()
    size = 0
    with requests.get(url, headers=HEADERS, stream=True, timeout=(10, 30)) as r:
        r.raise_for_status()
        if not trusted(r.url):
            raise Untrusted()
        try:
            declared = int(r.headers.get("Content-Length", 0))
        except ValueError:
            declared = 0
        if declared > MAX_SIZE:
            raise TooBig()
        with open(path, "wb") as f:
            for chunk in r.iter_content(256 * 1024):
                size += len(chunk)
                if size > MAX_SIZE or time.monotonic() - start > DEADLINE:
                    raise TooBig()
                f.write(chunk)


def make_progress(status):
    state = {"t": 0.0, "p": -1}

    async def progress(sent, total):
        p = int(sent * 100 / total) if total else 0
        now = time.monotonic()
        if p == state["p"] or now - state["t"] < 3:
            return
        state["p"] = p
        state["t"] = now
        try:
            await status.edit(f"Enviando... {p}%")
        except Exception:
            pass

    return progress


def remember(tweet_id, media, caption):
    if media is None:
        return
    CACHE[tweet_id] = (media, caption)
    while len(CACHE) > CACHE_LIMIT:
        CACHE.pop(next(iter(CACHE)))


def allowed(event):
    return not ALLOWED_IDS or event.sender_id in ALLOWED_IDS


async def drop(status):
    try:
        await status.delete()
    except Exception:
        log.warning("não consegui apagar a mensagem de status")


async def resend_cached(event, status, tweet_id):
    cached = CACHE.get(tweet_id)
    if not cached:
        return False
    try:
        await event.client.send_file(
            event.chat_id, cached[0], caption=cached[1], reply_to=event.id
        )
    except Exception:
        log.exception("reenvio do cache falhou")
        CACHE.pop(tweet_id, None)
        return False
    await drop(status)
    return True


async def work(event, status, user, tweet_id, post_url):
    if await resend_cached(event, status, tweet_id):
        return

    found = await asyncio.to_thread(resolve, user, tweet_id, post_url)
    if not found:
        msg = "Não achei vídeo nesse post."
        if not has_cookies():
            msg += " Pode ser conteúdo sensível: configure COOKIES_FILE."
        await status.edit(msg)
        return
    video_url, caption = found

    await status.edit("Baixando...")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, f"{tweet_id}.mp4")
        try:
            await asyncio.to_thread(download, video_url, path)
        except TooBig:
            await status.edit("Vídeo maior que 2 GB ou download lento demais.")
            return
        except Untrusted:
            log.warning("redirecionamento para domínio não confiável")
            await status.edit("Falha ao baixar o vídeo.")
            return
        except Exception:
            log.exception("download falhou")
            await status.edit("Falha ao baixar o vídeo.")
            return

        await status.edit("Enviando... 0%")
        try:
            sent = await event.client.send_file(
                event.chat_id,
                path,
                caption=caption,
                reply_to=event.id,
                supports_streaming=True,
                progress_callback=make_progress(status),
            )
        except Exception:
            log.exception("envio falhou")
            await status.edit("Falha ao enviar o vídeo.")
            return

    remember(tweet_id, getattr(sent, "media", None), caption)
    await drop(status)


async def process(event, user, tweet_id):
    post_url = f"https://x.com/{user}/status/{tweet_id}"
    status = await event.reply("Na fila...")
    try:
        async with SEM:
            await status.edit("Verificando...")
            await work(event, status, user, tweet_id, post_url)
    except Exception:
        log.exception("erro inesperado em %s", post_url)
        try:
            await status.edit("Erro inesperado ao processar esse link.")
        except Exception:
            pass


async def on_start(event):
    if allowed(event):
        await event.reply(
            "Envie um ou mais links de posts do X com vídeo (até "
            f"{MAX_LINKS_PER_MESSAGE} por mensagem)."
        )


async def on_message(event):
    if not allowed(event):
        return
    text = event.raw_text or ""
    if text.startswith("/"):
        return

    jobs = {tid: user for user, tid in URL_RE.findall(text)}
    if not jobs:
        if event.is_private:
            await event.reply("Envie um link válido de post do X.")
        return

    await asyncio.gather(
        *(
            process(event, user, tid)
            for tid, user in list(jobs.items())[:MAX_LINKS_PER_MESSAGE]
        )
    )


async def main():
    if COOKIES_FILE and not os.path.exists(COOKIES_FILE):
        log.warning("COOKIES_FILE definido mas o arquivo não existe: %s", COOKIES_FILE)
    elif has_cookies():
        log.info("Cookies carregados")
    else:
        log.info("Sem cookies: conteúdo sensível não vai funcionar")

    client = TelegramClient(os.path.join(BASE_DIR, "bot_session"), API_ID, API_HASH)
    client.add_event_handler(
        on_start, events.NewMessage(incoming=True, pattern=r"^/(start|help)\b")
    )
    client.add_event_handler(on_message, events.NewMessage(incoming=True))
    await client.start(bot_token=BOT_TOKEN)
    log.info("Bot online")
    try:
        await client.run_until_disconnected()
    finally:
        await client.disconnect()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Bot encerrado")