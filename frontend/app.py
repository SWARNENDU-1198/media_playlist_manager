"""
SoundStack: Streamlit frontend for the Music Playlist Manager.

This file only draws the UI. Every operation (upload, create playlist, add to
playlist, next/previous, undo, sort, history ...) is a request to the Flask
backend, which runs the linked list / stack / merge sort code in backend/dsa.py.

Run:  python -m streamlit run frontend/app.py
"""

import datetime
import html
import os
from urllib.parse import quote

import requests
import streamlit as st

import sys

# Backend URL: `streamlit run frontend/app.py -- --api http://host:port`,
# or the PLAYLIST_API environment variable, or the default below.
def _normalize_url(value):
    """Accept a bare host (e.g. Render's `app.onrender.com`) and give it a
    scheme, so env vars can be a plain hostname. Local defaults keep http."""
    value = (value or "").strip()
    # Tolerate a pasted "KEY = value" / "KEY=value" (a common mistake when the
    # whole line is dropped into a host's env-var Value box): if the text
    # before the first '=' is a bare identifier, keep only the value part.
    if "=" in value:
        head, _, tail = value.partition("=")
        if "://" not in head and head.strip().replace("_", "").isalnum():
            value = tail.strip()
    value = value.rstrip("/")
    if value and "://" not in value:
        value = "https://" + value
    return value


API = _normalize_url(os.environ.get("PLAYLIST_API", "http://127.0.0.1:5000"))
if "--api" in sys.argv[:-1]:
    API = sys.argv[sys.argv.index("--api") + 1].rstrip("/")
# The browser loads audio/cover images straight from Flask, so it needs a URL
# that works from the browser (the same one when everything runs locally).
MEDIA = _normalize_url(os.environ.get("PLAYLIST_MEDIA_URL", "")) or API
LIBRARY_ID = 0

st.set_page_config(page_title="SoundStack", page_icon="🎧", layout="wide",
                   initial_sidebar_state="expanded")

st.html("""
<style>
  /* bottom "now playing" bar */
  .st-key-player_bar { position: fixed; left: 0; right: 0; bottom: 0; z-index: 1000001;
      background: #09090d; border-top: 1px solid #25252e; padding: 10px 28px 6px; }
  .st-key-player_bar iframe { display: block; }
  [data-testid="stMainBlockContainer"] { padding-top: 2.2rem; padding-bottom: 170px; }
  section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] { padding-bottom: 140px; }
  section[data-testid="stSidebar"] .stButton button { justify-content: flex-start; }
  section[data-testid="stSidebar"] .stButton button > div { justify-content: flex-start; }
  section[data-testid="stSidebar"] .stButton button { padding-left: 14px; font-size: 1rem; }

  /* song rows */
  .song { display: flex; align-items: center; gap: 12px; min-width: 0; }
  .song img { width: 42px; height: 42px; border-radius: 6px; object-fit: cover; flex: none; }
  .song .meta { min-width: 0; }
  .song .t { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .song .a { font-size: .85rem; opacity: .62; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .song.playing .t { color: #a78bfa; }
  .colhead { font-size: .75rem; letter-spacing: .08em; text-transform: uppercase; opacity: .55; }

  /* page header */
  .hero { display: flex; gap: 26px; align-items: flex-end; padding: 26px; border-radius: 16px;
          background: linear-gradient(180deg, rgba(139,92,246,.38) 0%, rgba(139,92,246,.05) 100%);
          margin-bottom: 14px; }
  .hero img { width: 170px; height: 170px; border-radius: 10px; object-fit: cover;
              box-shadow: 0 10px 30px rgba(0,0,0,.5); flex: none; }
  .hero .kind { font-size: .75rem; letter-spacing: .14em; text-transform: uppercase; opacity: .85; }
  .hero .name { font-size: 3rem; font-weight: 800; line-height: 1.05; margin: 4px 0 10px; word-break: break-word; }
  .hero .sub { opacity: .75; }

  /* cards on the home page */
  .card img { width: 100%; aspect-ratio: 1 / 1; border-radius: 10px; object-fit: cover;
              box-shadow: 0 6px 18px rgba(0,0,0,.35); }
  .card .n { font-weight: 700; margin-top: 8px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .card .c { opacity: .62; font-size: .85rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
</style>
""")


# =============================================================================
#  Helpers
# =============================================================================
def fmt(seconds):
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


def fmt_long(seconds):
    seconds = int(seconds or 0)
    if seconds >= 3600:
        return "%d hr %d min" % (seconds // 3600, seconds % 3600 // 60)
    if seconds >= 60:
        return "%d min %d sec" % divmod(seconds, 60)
    return "%d sec" % seconds


def cover_url(song_id):
    return "%s/cover/%d" % (MEDIA, song_id)


def playlist_cover(pl):
    if pl.get("cover_song_id"):
        return cover_url(pl["cover_song_id"])
    return "%s/cover/playlist/%s" % (MEDIA, quote(pl["name"] or "?", safe=""))


def esc(text):
    return html.escape(str(text))


# =============================================================================
#  Talking to the backend
# =============================================================================
def call(method, path, **kwargs):
    """Send a request; remember the backend's message so we can toast it."""
    try:
        r = requests.request(method, API + path, timeout=120, **kwargs)
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        st.session_state.flash = ("error", "Backend error: %s" % e)
        return None
    st.session_state.flash = ("ok" if data.get("ok") else "warn", data.get("message", ""))
    return data


def get_state():
    # A hosted backend on a free tier sleeps when idle and takes ~30-50s to
    # wake, so use a generous timeout and retry once before giving up.
    last_err = None
    for _ in range(2):
        try:
            return requests.get(API + "/api/state", timeout=60).json()
        except requests.RequestException as e:
            last_err = e
    st.error("Can't reach the backend at **%s** (%s).\n\n"
             "If it's hosted on a free tier it may be waking up — wait a few "
             "seconds and reload. Running locally? Start it with "
             "`python backend/app.py`." % (API, last_err))
    st.stop()


# ---------------------------------------------------------------- callbacks
def do(method, path, json=None):
    call(method, path, json=json)


def go(view, pid=None):
    st.session_state.view = view
    st.session_state.pid = pid


def create_playlist(add_song_id=None):
    name = st.session_state.get("new_pl_name", "").strip()
    if not name:
        st.session_state.flash = ("warn", "Type a name for the playlist first.")
        return
    data = call("POST", "/api/playlists", json={"name": name})
    st.session_state.new_pl_name = ""
    if data and data.get("ok"):
        go("playlist", data["playlist_id"])


def rename_playlist(pid):
    name = st.session_state.get("rename_%d" % pid, "").strip()
    call("PATCH", "/api/playlists/%d" % pid, json={"name": name})


def delete_playlist(pid):
    data = call("DELETE", "/api/playlists/%d" % pid)
    if data and data.get("ok"):
        go("home")


def sort_now(pid, prefix):
    keys = {"Title": "title", "Artist": "artist", "Duration": "duration",
            "Times played": "play_count"}
    order = "desc" if st.session_state[prefix + "_order"] == "Descending" else "asc"
    call("POST", "/api/playlists/%d/sort" % pid,
         json={"key": keys[st.session_state[prefix + "_key"]], "order": order})


def uploader_key():
    return "uploader_%d" % st.session_state.get("uploader_id", 0)


def upload_files():
    files = st.session_state.get(uploader_key()) or []
    if not files:
        st.session_state.flash = ("warn", "Choose at least one audio file first.")
        return
    title = st.session_state.get("new_title", "").strip()
    artist = st.session_state.get("new_artist", "").strip()
    added = 0
    for f in files:
        form = {"title": title, "artist": artist} if len(files) == 1 else {}
        data = call("POST", "/api/songs", data=form,
                    files={"file": (f.name, f.getvalue(), f.type or "application/octet-stream")})
        if data and data.get("ok"):
            added += 1
    if len(files) > 1:
        st.session_state.flash = ("ok", "Added %d of %d songs to your library." % (added, len(files)))
    st.session_state.uploader_id = st.session_state.get("uploader_id", 0) + 1
    st.session_state.new_title = ""
    st.session_state.new_artist = ""


# =============================================================================
#  Reusable UI pieces
# =============================================================================
def player_frame(song, token):
    """HTML5 <audio> streamed from Flask. The URL carries the play token, so
    Play/Next/Previous swap the src (restart audio); other actions leave the
    iframe untouched and the song keeps playing. When a song ends and
    'Auto-play next' is ticked, it presses the Next button."""
    st.iframe("""
<style>
  html, body { margin:0; background:transparent; font-family:"Source Sans Pro",sans-serif; color:#f1f1f4; }
  .bar { display:flex; align-items:center; gap:14px; height:68px; }
  img { width:56px; height:56px; border-radius:6px; object-fit:cover; flex:none; }
  .meta { width:200px; flex:none; min-width:0; }
  .t { font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .a { font-size:13px; opacity:.65; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  audio { flex:1; min-width:120px; height:40px; }
</style>
<div class="bar">
  <img src="%s" alt="">
  <div class="meta"><div class="t">%s</div><div class="a">%s</div></div>
  <audio id="player" controls autoplay preload="auto" src="%s/audio/%d?t=%d"></audio>
</div>
<script>
  document.getElementById("player").addEventListener("ended", () => {
    try {
      const doc = window.parent.document;
      const auto = doc.querySelector(".st-key-auto_next input");
      if (auto && auto.checked) doc.querySelector(".st-key-btn_next button").click();
    } catch (e) { console.log("auto-next unavailable", e); }
  });
</script>
""" % (cover_url(song["id"]), esc(song["title"]), esc(song["artist"]), MEDIA, song["id"], token),
              height=72)


def hero(kind, name, sub, image):
    st.markdown(
        '<div class="hero"><img src="%s" alt=""><div><div class="kind">%s</div>'
        '<div class="name">%s</div><div class="sub">%s</div></div></div>'
        % (image, esc(kind), esc(name), sub), unsafe_allow_html=True)


def add_to_playlist_menu(song, key):
    """The ＋ popover on each song row."""
    with st.popover("＋", help="Add to playlist", type="tertiary"):
        st.caption("Add to playlist")
        if not playlists:
            st.write("You don't have any playlists yet. Create one from the sidebar.")
        for pl in playlists:
            already = any(s["id"] == song["id"] for s in pl["songs"])
            st.button(("✓ " if already else "") + pl["name"], key="%s_add_%d" % (key, pl["id"]),
                      disabled=already, width="stretch",
                      on_click=do, args=("POST", "/api/playlists/%d/songs" % pl["id"]),
                      kwargs={"json": {"song_id": song["id"]}})


def song_rows(songs, ctx_id, prefix, remove_from=None):
    """Song table. `ctx_id` is the playlist that ▶ plays from (so Next/Previous
    walk that linked list). `remove_from` = playlist id to remove from;
    None means the 🗑 button deletes from the whole library."""
    widths = [0.45, 6, 0.9, 0.9, 0.55, 0.55, 0.55]
    head = st.columns(widths, vertical_alignment="center")
    for col, label in zip(head, ["#", "Title", "Plays", "Time"]):
        col.markdown('<span class="colhead">%s</span>' % label, unsafe_allow_html=True)

    for i, s in enumerate(songs, start=1):
        key = "%s_%d_%d" % (prefix, i, s["id"])
        playing = bool(current) and s["id"] == current["id"] and context["id"] == ctx_id
        row = st.columns(widths, vertical_alignment="center")
        row[0].markdown("🔊" if playing else '<span class="colhead">%d</span>' % i,
                        unsafe_allow_html=True)
        row[1].markdown(
            '<div class="song%s"><img src="%s" alt=""><div class="meta"><div class="t">%s</div>'
            '<div class="a">%s</div></div></div>'
            % (" playing" if playing else "", cover_url(s["id"]), esc(s["title"]), esc(s["artist"])),
            unsafe_allow_html=True)
        row[2].write(str(s["play_count"]))
        row[3].write(fmt(s["duration"]))
        row[4].button("▶", key=key + "_play", help="Play", type="tertiary",
                      on_click=do, args=("POST", "/api/play"),
                      kwargs={"json": {"playlist_id": ctx_id, "song_id": s["id"]}})
        with row[5]:
            add_to_playlist_menu(s, key)
        if remove_from is None:
            row[6].button("🗑", key=key + "_del", type="tertiary",
                          help="Delete from library (and all playlists). Undo is available.",
                          on_click=do, args=("DELETE", "/api/songs/%d" % s["id"]))
        else:
            row[6].button("✕", key=key + "_rm", type="tertiary", help="Remove from this playlist",
                          on_click=do,
                          args=("DELETE", "/api/playlists/%d/songs/%d" % (remove_from, s["id"])))


def loop_button(pid, looped, key, label=True):
    """Toggle loop for a playlist: on = circular linked list, off = linear."""
    text = ("🔁 Loop on" if looped else "🔁 Loop off") if label else "🔁"
    st.button(text, key=key, width="stretch", type="primary" if looped else "secondary",
              help=("Looping: the last song links back to the first (circular linked list). "
                    "Click to stop after the last song.") if looped else
                   ("Click to loop: links the last song back to the first, "
                    "making the playlist a circular linked list."),
              on_click=do, args=("POST", "/api/playlists/%d/loop" % pid),
              kwargs={"json": {"on": not looped}})


def sort_controls(pid, prefix, disabled):
    c1, c2, c3 = st.columns([1.4, 1.6, 0.8], vertical_alignment="bottom")
    c1.selectbox("Sort by", ["Title", "Artist", "Duration", "Times played"], key=prefix + "_key")
    c2.radio("Order", ["Ascending", "Descending"], key=prefix + "_order", horizontal=True)
    c3.button("⇅ Sort", key=prefix + "_sortbtn", on_click=sort_now, args=(pid, prefix),
              disabled=disabled, width="stretch", help="Merge sort on the linked list")


def card(image, name, caption):
    st.markdown('<div class="card"><img src="%s" alt=""><div class="n">%s</div>'
                '<div class="c">%s</div></div>' % (image, esc(name), esc(caption)),
                unsafe_allow_html=True)


# =============================================================================
#  Load state
# =============================================================================
state = get_state()
library = state["library"]
playlists = state["playlists"]
current, context = state["current"], state["context"]
st.session_state.setdefault("view", "home")
st.session_state.setdefault("pid", None)
view, pid = st.session_state.view, st.session_state.pid

# =============================================================================
#  Now-playing bar (rendered first so its position never changes between
#  pages: that keeps the audio element alive while you browse)
# =============================================================================
with st.container(key="player_bar"):
    if current:
        c1, c2, c3 = st.columns([4.2, 2.2, 1.6], vertical_alignment="center")
        with c1:
            player_frame(current, state["play_token"])
        with c2:
            b = st.columns(5)
            b[0].button("⏮", key="btn_prev", help="Previous (linked list prev)", width="stretch",
                        on_click=do, args=("POST", "/api/previous"))
            b[1].button("▶", key="btn_play", help="Play / restart", type="primary", width="stretch",
                        on_click=do, args=("POST", "/api/play"))
            b[2].button("⏭", key="btn_next", help="Next (linked list next)", width="stretch",
                        on_click=do, args=("POST", "/api/next"))
            b[3].button("↩", key="btn_back", help="Back in history (pop the history stack)",
                        width="stretch", disabled=len(state["history"]) < 2,
                        on_click=do, args=("POST", "/api/history/back"))
            with b[4]:
                loop_button(context["id"], context["looped"], "btn_loop", label=False)
        with c3:
            st.caption("Playing from **%s**%s"
                       % (context["name"], " · 🔁 looping" if context["looped"] else ""))
            st.checkbox("Auto-play next", key="auto_next", value=True)
    else:
        st.caption("🎧 Nothing playing yet. Upload some songs to your library to get started.")

flash = st.session_state.pop("flash", None)
if flash and flash[1]:
    st.toast(flash[1], icon={"ok": "✅", "warn": "⚠️", "error": "❌"}[flash[0]])

# =============================================================================
#  Sidebar
# =============================================================================
with st.sidebar:
    st.markdown("## 🎧 SoundStack")
    for label, v in [("🏠  Home", "home"), ("🔍  Search", "search"),
                     ("📚  Your Library", "library"), ("🕘  Recently played", "history")]:
        st.button(label, key="nav_" + v, width="stretch",
                  type="primary" if view == v else "tertiary", on_click=go, args=(v,))

    if state["undo_count"]:
        st.button("↶  Undo: %s" % state["undo_label"], key="btn_undo", width="stretch",
                  help="Pops the undo stack (%d action(s) stored)" % state["undo_count"],
                  on_click=do, args=("POST", "/api/undo"))

    st.divider()
    h1, h2 = st.columns([3, 1], vertical_alignment="center")
    h1.markdown("**Your playlists**")
    with h2.popover("＋", help="Create playlist", type="tertiary"):
        st.text_input("Playlist name", key="new_pl_name", placeholder="My Playlist #1")
        st.button("Create", type="primary", on_click=create_playlist, width="stretch")
    if not playlists:
        st.caption("No playlists yet. Click ＋ to create one.")
    for pl in playlists:
        active = view == "playlist" and pid == pl["id"]
        st.button("🎵  %s" % pl["name"], key="nav_pl_%d" % pl["id"], width="stretch",
                  type="primary" if active else "tertiary",
                  on_click=go, args=("playlist", pl["id"]))


# =============================================================================
#  Pages
# =============================================================================
def page_home():
    hour = datetime.datetime.now().hour
    greet = "Good morning" if hour < 12 else "Good afternoon" if hour < 17 else "Good evening"
    st.title(greet)

    if not library["songs"]:
        st.info("Your library is empty. Go to **Your Library** and upload some songs "
                "(mp3, m4a, flac, wav, ogg), then build playlists from them.")
        st.button("📚 Go to Your Library", on_click=go, args=("library",), type="primary")
        return

    st.subheader("Your playlists")
    items = [dict(library, name="All Songs")] + playlists
    cols = st.columns(5)
    for i, pl in enumerate(items):
        with cols[i % 5]:
            card(playlist_cover(pl), pl["name"],
                 "%d songs%s" % (pl["count"], " · 🔁 loop" if pl["looped"] else ""))
            a, b = st.columns(2)
            a.button("Open", key="home_open_%d" % pl["id"], width="stretch",
                     on_click=go, args=(("library",) if pl["id"] == LIBRARY_ID else ("playlist", pl["id"])))
            b.button("▶", key="home_play_%d" % pl["id"], width="stretch", type="primary",
                     disabled=pl["count"] == 0, help="Play from the top",
                     on_click=do, args=("POST", "/api/play"), kwargs={"json": {"playlist_id": pl["id"]}})

    recent, seen = [], set()
    for s in state["history"]:
        if s["id"] not in seen:
            seen.add(s["id"])
            recent.append(s)
    newest = sorted(library["songs"], key=lambda s: -s["id"])[:5]   # display only
    for title, songs, prefix in [("Recently played", recent[:5], "home_recent"),
                                 ("Recently added", newest, "home_new")]:
        if not songs:
            continue
        st.subheader(title)
        cols = st.columns(5)
        for i, s in enumerate(songs):
            with cols[i]:
                card(cover_url(s["id"]), s["title"], s["artist"])
                st.button("▶ Play", key="%s_%d" % (prefix, s["id"]), width="stretch",
                          on_click=do, args=("POST", "/api/play"),
                          kwargs={"json": {"playlist_id": LIBRARY_ID, "song_id": s["id"]}})


def page_library():
    songs = library["songs"]
    hero("Library", "All Songs", "%d songs · %s" % (len(songs), fmt_long(library["duration"])),
         playlist_cover(dict(library, name="All Songs")))

    with st.expander("⬆  Upload songs", expanded=not songs):
        st.file_uploader("Audio files", type=["mp3", "wav", "ogg", "m4a", "flac", "aac"],
                         accept_multiple_files=True, key=uploader_key())
        t1, t2 = st.columns(2)
        t1.text_input("Title (optional)", key="new_title",
                      help="Only used for a single file; otherwise read from the file's tags.")
        t2.text_input("Artist (optional)", key="new_artist")
        u1, u2 = st.columns(2)
        u1.button("Add to library", type="primary", on_click=upload_files, width="stretch")
        u2.button("📂 Import files from backend/music/", width="stretch",
                  on_click=do, args=("POST", "/api/import"))

    if not songs:
        return
    a, l, b = st.columns([1, 1, 4], vertical_alignment="bottom")
    a.button("▶ Play all", type="primary", width="stretch", on_click=do, args=("POST", "/api/play"),
             kwargs={"json": {"playlist_id": LIBRARY_ID}})
    with l:
        loop_button(LIBRARY_ID, library["looped"], "loop_lib")
    with b:
        sort_controls(LIBRARY_ID, "sort_lib", len(songs) < 2)
    song_rows(songs, LIBRARY_ID, "lib")


def page_playlist(pl_id):
    pl = next((p for p in playlists if p["id"] == pl_id), None)
    if pl is None:
        st.warning("That playlist no longer exists.")
        st.button("Go home", on_click=go, args=("home",))
        return
    hero("Playlist", pl["name"], "%d songs · %s" % (pl["count"], fmt_long(pl["duration"])),
         playlist_cover(pl))

    a, l, b, c, d = st.columns([1, 1, 0.5, 0.5, 3.4], vertical_alignment="bottom")
    a.button("▶ Play", type="primary", width="stretch", disabled=not pl["songs"],
             key="pl_play_%d" % pl_id, on_click=do, args=("POST", "/api/play"),
             kwargs={"json": {"playlist_id": pl_id}})
    with l:
        loop_button(pl_id, pl["looped"], "loop_pl_%d" % pl_id)
    with b.popover("✏️", help="Rename"):
        st.text_input("New name", value=pl["name"], key="rename_%d" % pl_id)
        st.button("Save", key="rename_btn_%d" % pl_id, type="primary",
                  on_click=rename_playlist, args=(pl_id,))
    with c.popover("🗑", help="Delete playlist"):
        st.write("Delete **%s**? (Undo is available.)" % pl["name"])
        st.button("Delete playlist", key="delpl_%d" % pl_id, type="primary",
                  on_click=delete_playlist, args=(pl_id,))
    with d:
        sort_controls(pl_id, "sort_pl%d" % pl_id, len(pl["songs"]) < 2)

    if pl["songs"]:
        song_rows(pl["songs"], pl_id, "pl%d" % pl_id, remove_from=pl_id)
    else:
        st.info("This playlist is empty. Add songs below, or use ＋ on any song in "
                "Library or Search.")

    # Suggestions: library songs not yet in this playlist
    in_pl = {s["id"] for s in pl["songs"]}
    others = [s for s in library["songs"] if s["id"] not in in_pl]
    if others:
        st.divider()
        st.subheader("Add songs to this playlist")
        q = st.text_input("Filter", key="pl_filter_%d" % pl_id, placeholder="Search your library",
                          label_visibility="collapsed").strip().lower()
        if q:
            others = [s for s in others if q in s["title"].lower() or q in s["artist"].lower()]
        for s in others[:30]:
            r = st.columns([6, 1], vertical_alignment="center")
            r[0].markdown('<div class="song"><img src="%s" alt=""><div class="meta"><div class="t">%s'
                          '</div><div class="a">%s · %s</div></div></div>'
                          % (cover_url(s["id"]), esc(s["title"]), esc(s["artist"]), fmt(s["duration"])),
                          unsafe_allow_html=True)
            r[1].button("Add", key="sugg_%d_%d" % (pl_id, s["id"]), width="stretch",
                        on_click=do, args=("POST", "/api/playlists/%d/songs" % pl_id),
                        kwargs={"json": {"song_id": s["id"]}})


def page_search():
    st.title("Search")
    q = st.text_input("Search", key="search_q", placeholder="What do you want to listen to?",
                      label_visibility="collapsed", icon="🔍").strip()
    if not library["songs"]:
        st.info("Your library is empty, so there's nothing to search yet.")
        return
    if q:
        try:
            results = requests.get(API + "/api/search", params={"q": q}, timeout=10).json()
        except requests.RequestException:
            results = []
        st.caption("%d result(s) for “%s”" % (len(results), q))
        if results:
            song_rows(results, LIBRARY_ID, "search")
    else:
        st.subheader("Browse all songs")
        song_rows(library["songs"], LIBRARY_ID, "browse")


def page_history():
    st.title("Recently played")
    st.caption("This is the history **stack**: the top (#1) is the song played most recently. "
               "↩ pops the top and replays the song beneath it.")
    hist = state["history"]
    if not hist:
        st.write("Nothing played yet.")
        return
    a, b, _ = st.columns([1, 1, 4])
    a.button("↩ Back in history", width="stretch", disabled=len(hist) < 2,
             on_click=do, args=("POST", "/api/history/back"))
    b.button("Clear history", width="stretch", on_click=do, args=("DELETE", "/api/history"))
    song_rows(hist, LIBRARY_ID, "hist")


if view == "playlist":
    page_playlist(pid)
elif view == "library":
    page_library()
elif view == "search":
    page_search()
elif view == "history":
    page_history()
else:
    page_home()
