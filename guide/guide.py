"""live-guide: puts the stream in Jellyfin's guide (and so in Home -> "On Now") only while OBS is live.

Writes two files into OUT_DIR, a folder Jellyfin can read:
  playlist.m3u  the one-channel M3U for Jellyfin's tuner (written once at start)
  epg.xml       the XMLTV guide for that channel

Polls MediaMTX's HLS playlist. While OBS is publishing, epg.xml holds one programme (start = when the stream came up,
stop = a few hours ahead, extended hourly). When the stream ends, it has no programmes. On every live/offline change
it deletes Jellyfin's cached copy of this guide (Jellyfin caches XMLTV for an hour) and runs Jellyfin's "Refresh
Guide" task, so the card in "On Now" appears and disappears within about a minute. A missed refresh is caught by
Jellyfin's own scheduled guide refresh.
"""
import datetime as dt
import json
import logging
import os
import time
import urllib.error
import urllib.request
from xml.sax.saxutils import escape, quoteattr

env = os.environ.get
HLS_URL = env("HLS_URL", "http://obs-live-mediamtx:8888/live/index.m3u8")  # how this sidecar checks the stream
TUNER_STREAM_URL = env("TUNER_STREAM_URL", HLS_URL)                         # how Jellyfin plays it
JF_URL = env("JELLYFIN_URL", "http://jellyfin:8096").rstrip("/")
JF_API_KEY = env("JELLYFIN_API_KEY", "")                                    # optional: instant guide refresh
PROVIDER_ID = env("PROVIDER_ID", "")  # Jellyfin listings provider id for epg.xml (printed by add-to-jellyfin.sh)
OUT_DIR = env("OUT_DIR", "/out")
JF_CACHE_DIR = env("JF_CACHE_DIR", "/jfcache")  # Jellyfin's <cache>/xmltv folder, mounted
IMAGE_PATH = env("IMAGE_PATH", "")              # guide card image, as a path or URL Jellyfin can read
CHANNEL_ID = env("CHANNEL_ID", "obs-live")
CHANNEL_NUMBER = env("CHANNEL_NUMBER", "900")
TITLE = env("TITLE", "Live Stream")
DESC = env("DESC", "Live now.")
CATEGORY = env("CATEGORY", "Gaming")
POLL = int(env("POLL_SECONDS", "10"))
UP_POLLS = int(env("UP_POLLS", "2"))      # consecutive hits before "live"
DOWN_POLLS = int(env("DOWN_POLLS", "4"))  # consecutive misses before "offline" (ignores short OBS reconnects)
AHEAD_HOURS = int(env("AHEAD_HOURS", "4"))
EPG_FILE = os.path.join(OUT_DIR, "epg.xml")
M3U_FILE = os.path.join(OUT_DIR, "playlist.m3u")

log = logging.getLogger("guide")


def stream_up() -> bool:
    try:
        with urllib.request.urlopen(HLS_URL, timeout=5) as r:
            return r.status == 200 and b"#EXTM3U" in r.read(4096)
    except (urllib.error.URLError, OSError):
        return False


def xmltv_time(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y%m%d%H%M%S +0000")


def render(live_since: dt.datetime | None) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<tv generator-info-name="obs-to-jellyfin-live">',
        f"  <channel id={quoteattr(CHANNEL_ID)}><display-name>{escape(TITLE)}</display-name></channel>",
    ]
    if live_since:
        now = dt.datetime.now(dt.timezone.utc)
        stop = (now + dt.timedelta(hours=AHEAD_HOURS)).replace(minute=0, second=0, microsecond=0)
        lines += [
            f"  <programme start={quoteattr(xmltv_time(live_since))} stop={quoteattr(xmltv_time(stop))}"
            f" channel={quoteattr(CHANNEL_ID)}>",
            f"    <title>{escape(TITLE)}</title>",
            f"    <desc>{escape(DESC)}</desc>",
            f"    <category>{escape(CATEGORY)}</category>",
            "    <live />",
        ]
        if IMAGE_PATH:
            lines.append(f"    <icon src={quoteattr(IMAGE_PATH)} />")
        lines.append("  </programme>")
    lines.append("</tv>")
    return "\n".join(lines) + "\n"


def render_m3u() -> str:
    q = lambda s: s.replace('"', "'")
    return (f'#EXTM3U\n#EXTINF:-1 tvg-id="{q(CHANNEL_ID)}" tvg-chno="{q(CHANNEL_NUMBER)}" tvg-name="{q(TITLE)}" '
            f'group-title="{q(TITLE)}",{TITLE}\n{TUNER_STREAM_URL}\n')


def read_current() -> str:
    try:
        with open(EPG_FILE, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def write_atomic(path: str, text: str) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def jf(method: str, path: str):
    req = urllib.request.Request(JF_URL + path, method=method, headers={"X-Emby-Token": JF_API_KEY})
    with urllib.request.urlopen(req, timeout=15) as r:
        body = r.read()
        return json.loads(body) if body else None


def refresh_guide() -> bool:
    """Drop Jellyfin's cached copy of our file, then run Refresh Guide (after any run in progress)."""
    if not JF_API_KEY:
        return True  # no key: Jellyfin picks the file up on its own scheduled guide refresh
    try:
        task = next(t for t in jf("GET", "/ScheduledTasks?isHidden=false") if t["Key"] == "RefreshGuide")
        for _ in range(60):  # a run already in progress may have read the old file; wait it out
            if task["State"] == "Idle":
                break
            time.sleep(5)
            task = jf("GET", f"/ScheduledTasks/{task['Id']}")
        if PROVIDER_ID:
            try:
                os.remove(os.path.join(JF_CACHE_DIR, f"{PROVIDER_ID}.xml"))
            except FileNotFoundError:
                pass
        jf("POST", f"/ScheduledTasks/Running/{task['Id']}")
        log.info("triggered Jellyfin Refresh Guide")
        return True
    except Exception as e:  # Jellyfin down/restarting: retry next poll
        log.warning("guide refresh failed: %s", e)
        return False


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if JF_API_KEY and not PROVIDER_ID:
        log.warning("PROVIDER_ID not set: Jellyfin's 1 h guide cache can delay the card (see README)")
    if not JF_API_KEY:
        log.warning("JELLYFIN_API_KEY not set: the guide only updates on Jellyfin's scheduled refresh")
    write_atomic(M3U_FILE, render_m3u())
    current = read_current()
    live_since = None
    if "<programme" in current:  # restarted mid-stream: keep the original start time
        live_since = dt.datetime.strptime(current.split('start="', 1)[1][:20], "%Y%m%d%H%M%S +0000").replace(
            tzinfo=dt.timezone.utc)
    hits = misses = 0
    pending_refresh = False
    log.info("starting; guide says %s", "live" if live_since else "offline")
    while True:
        up = stream_up()
        hits, misses = (hits + 1, 0) if up else (0, misses + 1)
        if live_since is None and hits >= UP_POLLS:
            live_since = dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)
            log.info("OBS is live")
            pending_refresh = True
        elif live_since is not None and misses >= DOWN_POLLS:
            live_since = None
            log.info("OBS went offline")
            pending_refresh = True
        text = render(live_since)
        if text != current:
            write_atomic(EPG_FILE, text)
            current = text
        if pending_refresh and refresh_guide():
            pending_refresh = False
        time.sleep(POLL)


if __name__ == "__main__":
    main()
