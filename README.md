# obs-to-jellyfin-live: stream from OBS to a Jellyfin Live TV channel

Go live from [OBS Studio](https://obsproject.com) and watch it as a regular channel
in [Jellyfin](https://jellyfin.org) Live TV, on any Jellyfin client (TV apps,
phones, the web). While you're live the stream also shows up in the guide and in
Home → **On Now**, with an optional card image; when you stop, it disappears again.
Nothing leaves your network unless you want it to.

```
OBS ──RTMP :1935──> MediaMTX ──HLS :8888 (Docker network only)──> Jellyfin M3U tuner (channel 900)
                       │
              live-guide sidecar: polls the HLS playlist every 10 s
                       ├── writes playlist.m3u (the tuner) and epg.xml (the guide) into a folder Jellyfin reads
                       └── on go-live / go-offline: clears Jellyfin's guide cache for it and runs "Refresh Guide"
```

## How it works

- **[MediaMTX](https://github.com/bluenviron/mediamtx)** takes RTMP from OBS on
  port 1935 (the only published port) and remuxes it to HLS with plain MPEG-TS
  2 s segments, which Jellyfin's ffmpeg reads most reliably. Publishing requires a
  user name and password; watching HLS is open, but HLS is only reachable on the
  Docker network.
- **No empty password.** Compose builds a small image (`mediamtx/`) with the
  official MediaMTX 1.21.2 binary and an entrypoint that refuses to start
  (exit 78, `refusing to start: the publish password is empty`) when the publish
  password is empty, blank or missing, including when its variable is removed from
  `compose.yaml`. The placeholder in `mediamtx.yml` is the hash of an unknown
  value, so even without the entrypoint nobody can publish without the real
  password. MediaMTX runs as uid 1000 with a read-only root filesystem, no
  capabilities and `no-new-privileges`.
- **Jellyfin** sees a one-channel M3U tuner pointing at
  `http://obs-live-mediamtx:8888/live/index.m3u8` and transcodes it like any live channel.
- **The guide sidecar** (`guide/guide.py`, standard library only) puts a single
  programme in the XMLTV guide while the stream is up (after 2 successful polls)
  and empties it after 4 failed polls (~40 s, so short OBS reconnects are ignored).
  Jellyfin caches XMLTV for an hour, so on every change the sidecar deletes the
  cached copy and starts **Refresh Guide**; the card appears and disappears in
  On Now within about a minute.
- When nothing is publishing, tuning the channel fails with a playback error. That
  is expected.

## Quick start

Requires Docker with Compose v2.24+, Jellyfin 10.9+ in Docker, and OBS.

1. `cp .env.example .env && chmod 600 .env`, then set `PUBLISH_PASS` (e.g.
   `openssl rand -hex 16`) and `JELLYFIN_NETWORK` (`docker network ls`).
2. Choose a folder **both** this stack and Jellyfin can see, e.g. a new folder in
   Jellyfin's config directory: set `JELLYFIN_GUIDE_DIR=/path/to/jellyfin/config/obs-live`
   (Jellyfin sees it as `/config/obs-live`). Set `JELLYFIN_XMLTV_CACHE_DIR` to the
   host path of Jellyfin's `<cache>/xmltv` folder. Make both writable by
   `GUIDE_UID:GUIDE_GID` (default 1000:1000):
   `mkdir -p "$JELLYFIN_GUIDE_DIR" "$JELLYFIN_XMLTV_CACHE_DIR" && sudo chown 1000:1000 "$JELLYFIN_GUIDE_DIR" "$JELLYFIN_XMLTV_CACHE_DIR"` (with the two paths you set in `.env`).
3. `docker compose up -d --build`. `playlist.m3u` and `epg.xml` appear in the guide
   folder. Without `PUBLISH_PASS`, Compose stops with `required variable
   PUBLISH_PASS is missing a value`.
4. Add the tuner and guide to Jellyfin, by hand (below) or with the helper, which
   prints the guide's provider id:
   ```sh
   JELLYFIN_URL=http://localhost:8096 JELLYFIN_API_KEY=<key> ./add-to-jellyfin.sh
   ```
   Put that id in `PROVIDER_ID`, and an API key (Dashboard → API Keys) in
   `JELLYFIN_API_KEY`, then `docker compose up -d` again.
5. Set up OBS (below), press **Start Streaming**, and within ~30 s
   `docker compose logs mediamtx` shows `is publishing to path 'live'` and
   `docker compose logs live-guide` shows `OBS is live`. Tune **Live TV → 900**
   in Jellyfin (expect 10–30 s of delay).

### Wiring it into Jellyfin Live TV by hand

1. Dashboard → **Live TV** → Tuner Devices → **+** → **M3U Tuner**. File or URL:
   `/config/obs-live/playlist.m3u` (the guide folder as Jellyfin sees it).
   Set **Simultaneous stream limit** above 0 (e.g. 4; with 0 Jellyfin can hand
   remote clients the internal stream URL). Save.
2. Dashboard → **Live TV** → TV Guide Data Providers → **+** → **XMLTV**. File or
   URL: `/config/obs-live/epg.xml`. Enable it for this tuner only. Save. The
   provider's id (for `PROVIDER_ID`) is in the address bar when you edit it, or in
   `ListingProviders` from `GET /System/Configuration/livetv`.
3. Dashboard → Scheduled Tasks → **Refresh Guide** → run.

### OBS settings

Settings → **Stream**: Service **Custom**.

- Server: `rtmp://streamhost.example:1935` (the machine running this stack)
- Stream key: `live?user=<PUBLISH_USER>&pass=<PUBLISH_PASS>`

RTMP listens on `127.0.0.1` by default, so only OBS on the same machine can
publish. To publish from another machine, set `RTMP_BIND` in `.env` to this
machine's LAN IP and run `docker compose up -d` again.

Settings → **Output** (Advanced) → Streaming: a hardware encoder if you have one
(**NVIDIA NVENC H.264**, **Intel QuickSync H.264** or **AMD HW H.264**), otherwise
**x264**. CBR 6000 Kbps, keyframe interval 2 s, profile high. Audio AAC 160.
Video: 1920x1080, 30 or 60 fps.

Use H.264, not HEVC or AV1, so every Jellyfin client can play it or Jellyfin can
transcode it cheaply. A wrong password makes OBS say "failed to connect" and the
MediaMTX log say `failed to authenticate`.

RTMP is unencrypted, password included. Streaming from outside your network?
Use a VPN to reach the server rather than exposing port 1935 to the internet, and
set `RTMP_BIND` to the address OBS connects on.

### Guide card (optional)

`art/banner.py` makes a 1280x720 card from any background image you have the
rights to: a red LIVE pill, your title and a subtitle.

```sh
pip install pillow
python3 art/banner.py background.jpg "$JELLYFIN_GUIDE_DIR/card.png" --title "Live Stream" --subtitle "Tonight: speedruns" --font SomeFont.ttf
```

Then set `IMAGE_PATH=/config/obs-live/card.png`. It shows from the next go-live.

## Configuration

Environment variables (in `.env`):

| Variable | Default | Purpose |
|---|---|---|
| `PUBLISH_USER` | `obs` | RTMP publish user name |
| `PUBLISH_PASS` | (required) | RTMP publish password; MediaMTX will not start if it is empty |
| `RTMP_PORT` | `1935` | Host port for RTMP |
| `RTMP_BIND` | `127.0.0.1` | Host address RTMP listens on; set this machine's LAN IP to publish from another machine |
| `JELLYFIN_NETWORK` | `jellyfin_default` | Existing Docker network Jellyfin is on |
| `JELLYFIN_URL` | `http://jellyfin:8096` | Jellyfin, as seen from the sidecar |
| `JELLYFIN_API_KEY` | empty | Lets the sidecar run Refresh Guide right away; without it the guide updates on Jellyfin's own schedule |
| `PROVIDER_ID` | empty | Jellyfin's id for the XMLTV guide, so its 1 h cache can be cleared |
| `JELLYFIN_GUIDE_DIR` | `./jellyfin-guide` | Host folder for `playlist.m3u` and `epg.xml`; Jellyfin must read it |
| `JELLYFIN_XMLTV_CACHE_DIR` | `./jellyfin-xmltv-cache` | Host path of Jellyfin's `<cache>/xmltv` |
| `GUIDE_UID` / `GUIDE_GID` | `1000` / `1000` | User the sidecar runs as (must be able to write both folders) |
| `CHANNEL_ID` | `obs-live` | XMLTV channel id |
| `CHANNEL_NUMBER` | `900` | Channel number in Jellyfin |
| `TITLE` | `Live Stream` | Channel name and guide title |
| `DESC` | `Live now.` | Guide description |
| `CATEGORY` | `Gaming` | Guide category |
| `IMAGE_PATH` | empty | Guide card, as a path or URL Jellyfin can read |

Advanced (sidecar, also read from `.env`):

| Variable | Default | Purpose |
|---|---|---|
| `POLL_SECONDS` | `10` | Seconds between checks of the HLS playlist |
| `UP_POLLS` | `2` | Consecutive successful checks before the stream counts as live |
| `DOWN_POLLS` | `4` | Consecutive failed checks before it counts as offline (ignores short OBS reconnects) |
| `AHEAD_HOURS` | `4` | How far ahead the live programme's end is set (extended hourly) |
| `TUNER_STREAM_URL` | `http://obs-live-mediamtx:8888/live/index.m3u8` | The HLS URL written into `playlist.m3u` for Jellyfin to play |

The stream path is fixed to `live` in `mediamtx.yml`.

## Operations

The containers are named `obs-live-mediamtx` and `obs-live-guide` (for `docker logs`
and friends), so they don't clash with another stack's `mediamtx`. The
`obs-live-mediamtx` name is also how Jellyfin and the sidecar reach MediaMTX on the
shared Jellyfin network. Inside this folder, `docker compose` uses the service names:

```sh
docker compose logs -f mediamtx     # "is publishing to path 'live'" = OBS connected
docker compose logs -f live-guide   # "OBS is live" / "OBS went offline" + "triggered Jellyfin Refresh Guide"
```

To remove it: delete the tuner and its guide provider in Jellyfin (Dashboard →
Live TV), revoke the API key, then `docker compose down`.

## License

MIT, see [LICENSE](LICENSE). MediaMTX is a separate project under its own (MIT)
license.
