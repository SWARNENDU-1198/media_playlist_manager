"""
Flask backend for SoundStack (Music Playlist Manager).

It holds one `MusicLibrary` object (see dsa.py) and exposes it as a REST API.
It also streams the audio files and their cover art to the browser.

Run:  python backend/app.py        -> http://127.0.0.1:5000
"""

import argparse
import hashlib
import json
import os
import threading
from xml.sax.saxutils import escape

from flask import Flask, Response, abort, jsonify, request, send_from_directory
from werkzeug.utils import secure_filename

from dsa import LIBRARY_ID, SORT_KEYS, MusicLibrary

try:
    import mutagen          # reads length, title/artist tags and cover art
except ImportError:         # the app still works without it, just less smart
    mutagen = None

parser = argparse.ArgumentParser(description="SoundStack backend")
parser.add_argument("--port", type=int, default=5000)
parser.add_argument("--data", default=os.path.dirname(os.path.abspath(__file__)),
                    help="folder that holds music/ and playlist.json (default: backend/)")
ARGS, _ = parser.parse_known_args()

# PLAYLIST_DATA (env var) wins over --data, so a hosted deploy can point the
# data folder at a mounted disk without touching the start command.
BASE_DIR = os.path.abspath(os.environ.get("PLAYLIST_DATA") or ARGS.data)
MUSIC_DIR = os.path.join(BASE_DIR, "music")
DATA_FILE = os.path.join(BASE_DIR, "playlist.json")
AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac"}

os.makedirs(MUSIC_DIR, exist_ok=True)

MAX_UPLOAD_MB = 200         # same cap as .streamlit/config.toml

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
lock = threading.Lock()     # Flask serves requests on several threads


# =============================================================================
#  Persistence: the library survives a server restart
# =============================================================================
def load_library():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return MusicLibrary.from_dict(json.load(f))
        except (ValueError, KeyError, TypeError, OSError) as e:
            print("Could not read %s (%s), starting empty." % (DATA_FILE, e))
    return MusicLibrary()


def save_library():
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(lib.to_dict(), f, indent=2)
    os.replace(tmp, DATA_FILE)


lib = load_library()


# =============================================================================
#  Audio metadata + cover art
# =============================================================================
def read_metadata(path):
    """Return (title, artist, duration_seconds) from the audio file's tags."""
    title = artist = None
    duration = 0
    if mutagen is not None:
        try:
            audio = mutagen.File(path, easy=True)
            if audio is not None:
                if audio.info is not None:
                    duration = int(round(audio.info.length))
                tags = audio.tags or {}
                title = (tags.get("title") or [None])[0]
                artist = (tags.get("artist") or [None])[0]
                # formats without an "easy" tag view (e.g. WAV with ID3) use frame names
                if not title and tags.get("TIT2"):
                    title = str(tags["TIT2"])
                if not artist and tags.get("TPE1"):
                    artist = str(tags["TPE1"])
        except Exception:
            pass
    if not title:
        title = os.path.splitext(os.path.basename(path))[0].replace("_", " ")
    return title, artist or "Unknown Artist", duration


_cover_cache = {}


def extract_cover(path):
    """Embedded album art as (bytes, mime), or None. Works for mp3/flac/m4a."""
    if path in _cover_cache:
        return _cover_cache[path]
    result = None
    if mutagen is not None:
        try:
            f = mutagen.File(path)
            tags = f.tags if f is not None else None
            if tags is not None and hasattr(tags, "getall") and tags.getall("APIC"):
                pic = tags.getall("APIC")[0]                      # MP3 (ID3)
                result = (pic.data, pic.mime or "image/jpeg")
            elif f is not None and getattr(f, "pictures", None):  # FLAC
                result = (f.pictures[0].data, f.pictures[0].mime or "image/jpeg")
            elif tags is not None and "covr" in tags:             # M4A
                c = tags["covr"][0]
                result = (bytes(c), "image/png" if getattr(c, "imageformat", 0) == 14 else "image/jpeg")
        except Exception:
            result = None
    _cover_cache[path] = result
    return result


PALETTES = [("#7c3aed", "#2563eb"), ("#db2777", "#7c3aed"), ("#ea580c", "#db2777"),
            ("#0891b2", "#4f46e5"), ("#16a34a", "#0891b2"), ("#ca8a04", "#ea580c"),
            ("#4f46e5", "#0f766e"), ("#be123c", "#ea580c")]


def placeholder_cover(text):
    """A generated gradient square with the first letter, as SVG."""
    h = int(hashlib.md5(text.encode("utf-8")).hexdigest(), 16)
    c1, c2 = PALETTES[h % len(PALETTES)]
    letter = escape((text.strip()[:1] or "♪").upper())
    return ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>"
            "<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'>"
            "<stop offset='0' stop-color='%s'/><stop offset='1' stop-color='%s'/>"
            "</linearGradient></defs><rect width='100' height='100' fill='url(#g)'/>"
            "<text x='50' y='50' dy='.35em' text-anchor='middle' font-family='Arial, sans-serif' "
            "font-size='46' font-weight='700' fill='rgba(255,255,255,.92)'>%s</text></svg>"
            % (c1, c2, letter))


# =============================================================================
#  Helpers
# =============================================================================
def files_in_use():
    used = {s.filename for s in lib.songs.values()}
    for e in lib.undo_stack.to_list():
        if e.get("type") == "song":
            used.add(e["song"]["filename"])
    return used


def playlist_json(pl):
    first = pl.head.song.id if pl.head else None
    return {"id": pl.id, "name": pl.name, "count": len(pl), "looped": pl.looped,
            "duration": pl.total_duration(), "cover_song_id": first,
            "songs": [s.to_dict() for s in pl]}


def state():
    """Everything the frontend needs to draw itself."""
    cur = lib.current_song()
    return {
        "library": playlist_json(lib.library),
        "playlists": [playlist_json(pl) for pl in lib.all_playlists()],
        "current": cur.to_dict() if cur else None,
        "context": {"id": lib.context.id, "name": lib.context.name,
                    "looped": lib.context.looped},
        "history": [s.to_dict() for s in lib.history_songs()],
        "undo_count": len(lib.undo_stack),
        "undo_label": lib.undo_label(),
        "play_token": lib.play_token,
    }


def delete_orphan_files():
    """Delete audio files whose song can no longer be restored by undo."""
    used = files_in_use()
    for name in lib.take_orphan_files():
        path = os.path.join(MUSIC_DIR, name)
        if name not in used and os.path.isfile(path):
            try:
                os.remove(path)
            except OSError as e:
                print("Could not delete %s (%s)" % (path, e))


def reply(message, ok=True, status=200, **extra):
    if ok:
        save_library()
        delete_orphan_files()
    body = {"ok": ok, "message": message, "state": state()}
    body.update(extra)
    return jsonify(body), status


def body_json():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def int_field(body, name):
    """Read an integer ID from a JSON body. Accepts 3 or "3"; returns None
    for anything else (missing, bool, float, text)."""
    value = body.get(name)
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return None


@app.errorhandler(413)
def too_large(_e):
    return jsonify({"ok": False, "message": "File is too large (limit %d MB)." % MAX_UPLOAD_MB}), 413


# =============================================================================
#  Library routes
# =============================================================================
@app.get("/api/state")
def get_state():
    with lock:
        return jsonify(state())


@app.post("/api/songs")
def upload_song():
    """Upload one audio file. Optional form fields: title, artist, playlist_id."""
    file = request.files.get("file")
    if file is None or not file.filename:
        return reply("No file was sent.", ok=False, status=400)
    name = secure_filename(file.filename)
    ext = os.path.splitext(name)[1].lower()
    if ext not in AUDIO_EXTENSIONS:
        return reply("Unsupported file type '%s'." % ext, ok=False, status=400)

    with lock:
        base, n = os.path.splitext(name)[0] or "song", 1
        name = base + ext
        while os.path.exists(os.path.join(MUSIC_DIR, name)):   # never overwrite
            n += 1
            name = "%s_%d%s" % (base, n, ext)
        path = os.path.join(MUSIC_DIR, name)
        file.save(path)

        title, artist, duration = read_metadata(path)
        title = request.form.get("title", "").strip() or title
        artist = request.form.get("artist", "").strip() or artist
        song = lib.add_song(title, artist, duration, name)
        return reply("Added \"%s\" by %s to your library." % (song.title, song.artist), status=201)


@app.post("/api/import")
def import_folder():
    """Add every audio file in backend/music/ that isn't in the library yet."""
    with lock:
        used = files_in_use()
        added = 0
        for name in sorted(os.listdir(MUSIC_DIR)):
            if os.path.splitext(name)[1].lower() in AUDIO_EXTENSIONS and name not in used:
                title, artist, duration = read_metadata(os.path.join(MUSIC_DIR, name))
                lib.add_song(title, artist, duration, name)
                added += 1
        return reply("Imported %d new song(s) from the music folder." % added)


@app.delete("/api/songs/<int:song_id>")
def delete_song(song_id):
    with lock:
        song = lib.delete_song(song_id)
        if song is None:
            return reply("No song with ID %d." % song_id, ok=False, status=404)
        return reply("Removed \"%s\" from your library. You can undo this." % song.title)


@app.get("/api/search")
def search():
    q = request.args.get("q", "")
    with lock:
        return jsonify([s.to_dict() for s in lib.search(q)])


# =============================================================================
#  Playlist routes   (playlist id 0 = "All Songs")
# =============================================================================
@app.post("/api/playlists")
def create_playlist():
    name = str(body_json().get("name", "")).strip()
    if not name:
        return reply("Give the playlist a name.", ok=False, status=400)
    with lock:
        pl = lib.create_playlist(name[:60])
        return reply("Created playlist \"%s\"." % pl.name, status=201, playlist_id=pl.id)


@app.patch("/api/playlists/<int:pid>")
def rename_playlist(pid):
    name = str(body_json().get("name", "")).strip()
    if not name:
        return reply("Name can't be empty.", ok=False, status=400)
    with lock:
        if lib.rename_playlist(pid, name[:60]) is None:
            return reply("No such playlist.", ok=False, status=404)
        return reply("Renamed to \"%s\"." % name[:60])


@app.delete("/api/playlists/<int:pid>")
def delete_playlist(pid):
    with lock:
        pl = lib.delete_playlist(pid)
        if pl is None:
            return reply("No such playlist.", ok=False, status=404)
        return reply("Deleted playlist \"%s\". You can undo this." % pl.name)


@app.post("/api/playlists/<int:pid>/songs")
def add_to_playlist(pid):
    song_id = int_field(body_json(), "song_id")
    if song_id is None:
        return reply("song_id must be a whole number.", ok=False, status=400)
    with lock:
        pl = lib.playlists.get(pid)
        song = lib.songs.get(song_id)
        if pl is None or song is None:
            return reply("Playlist or song not found.", ok=False, status=404)
        if lib.add_to_playlist(pid, song_id) is None:
            return reply("\"%s\" is already in %s." % (song.title, pl.name), ok=False)
        return reply("Added \"%s\" to %s." % (song.title, pl.name))


@app.delete("/api/playlists/<int:pid>/songs/<int:song_id>")
def remove_from_playlist(pid, song_id):
    with lock:
        song = lib.remove_from_playlist(pid, song_id)
        if song is None:
            return reply("Song is not in that playlist.", ok=False, status=404)
        return reply("Removed \"%s\" from %s." % (song.title, lib.playlists[pid].name))


@app.post("/api/playlists/<int:pid>/sort")
def sort_playlist(pid):
    body = body_json()
    key = body.get("key", "title")
    order = body.get("order", "asc")
    if order not in ("asc", "desc"):
        return reply("Order must be asc or desc.", ok=False, status=400)
    ascending = order == "asc"
    if key not in SORT_KEYS:
        return reply("Sort key must be one of %s." % ", ".join(SORT_KEYS), ok=False, status=400)
    with lock:
        pl = lib.sort_playlist(pid, key, ascending)
        if pl is None:
            return reply("No such playlist.", ok=False, status=404)
        return reply("Sorted %s by %s (%s) using merge sort."
                     % (pl.name, key.replace("_", " "), "ascending" if ascending else "descending"))


# =============================================================================
#  Player routes
# =============================================================================
@app.post("/api/play")
def play():
    """{"playlist_id": p, "song_id": s} plays s inside playlist p.
    {"playlist_id": p} plays p from the top. {} replays the current song."""
    body = body_json()
    pid = sid = None
    if "playlist_id" in body:
        pid = int_field(body, "playlist_id")
        if pid is None:
            return reply("playlist_id must be a whole number.", ok=False, status=400)
    if body.get("song_id") is not None:
        sid = int_field(body, "song_id")
        if sid is None:
            return reply("song_id must be a whole number.", ok=False, status=400)
    with lock:
        if pid is not None:
            song = lib.play(pid, sid)
        else:
            song = lib.play_current()
        if song is None:
            return reply("Nothing to play.", ok=False)
        return reply("Playing \"%s\" from %s." % (song.title, lib.context.name))


@app.post("/api/next")
def next_song():
    with lock:
        if lib.at_end():
            return reply("End of %s. Turn on 🔁 Loop to start again from the first song."
                         % lib.context.name, ok=False)
        song = lib.next()
        if song is None:
            return reply("Nothing to play.", ok=False)
        return reply("Next: \"%s\"." % song.title)


@app.post("/api/previous")
def previous_song():
    with lock:
        if lib.at_start():
            return reply("This is the first song in %s. Turn on 🔁 Loop to wrap to the last one."
                         % lib.context.name, ok=False)
        song = lib.previous()
        if song is None:
            return reply("Nothing to play.", ok=False)
        return reply("Previous: \"%s\"." % song.title)


@app.post("/api/playlists/<int:pid>/loop")
def set_loop(pid):
    """{"on": true} links the playlist's tail back to its head (circular
    linked list); {"on": false} breaks the ring. pid 0 = All Songs."""
    on = body_json().get("on")
    if not isinstance(on, bool):
        return reply("\"on\" must be true or false.", ok=False, status=400)
    with lock:
        pl = lib.set_loop(pid, on)
        if pl is None:
            return reply("No such playlist.", ok=False, status=404)
        if on:
            return reply("🔁 Loop on: %s is now a circular list, so it repeats forever." % pl.name)
        return reply("Loop off: %s stops after its last song." % pl.name)


@app.post("/api/history/back")
def history_back():
    with lock:
        song = lib.back_in_history()
        if song is None:
            return reply("No earlier song in history.", ok=False)
        return reply("Back in history: \"%s\"." % song.title)


@app.delete("/api/history")
def clear_history():
    with lock:
        lib.clear_history()
        return reply("History cleared.")


@app.post("/api/undo")
def undo():
    with lock:
        message = lib.undo()
        if message is None:
            return reply("Nothing to undo.", ok=False)
        return reply(message)


# =============================================================================
#  Media
# =============================================================================
@app.get("/audio/<int:song_id>")
def stream_audio(song_id):
    """conditional=True enables HTTP range requests, so the browser can seek."""
    with lock:
        song = lib.songs.get(song_id)
    if song is None:
        abort(404)
    return send_from_directory(MUSIC_DIR, song.filename, conditional=True)


@app.get("/cover/<int:song_id>")
def cover(song_id):
    """Embedded album art if the file has one, otherwise a generated cover."""
    with lock:
        song = lib.songs.get(song_id)
    if song is None:
        return Response(placeholder_cover("?"), mimetype="image/svg+xml")
    art = extract_cover(os.path.join(MUSIC_DIR, song.filename))
    if art:
        resp = Response(art[0], mimetype=art[1])
    else:
        resp = Response(placeholder_cover(song.title), mimetype="image/svg+xml")
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@app.get("/cover/playlist/<path:name>")
def playlist_cover(name):
    """Generated cover for an empty playlist."""
    return Response(placeholder_cover(name), mimetype="image/svg+xml")


if __name__ == "__main__":
    print("Music folder:", MUSIC_DIR)
    app.run(host="127.0.0.1", port=ARGS.port, debug=False, threaded=True)
