# SoundStack: Music Playlist Manager (DSA Project)

SoundStack is a music streaming web app. You upload songs to your **library**, create as many **playlists** as you want, add songs to them from the library or search, and play them with cover art and a now-playing bar at the bottom of the page.

The logic underneath uses hand-written data structures:

| Data structure | Used for |
|---|---|
| **Hash map** (`dict`) | the song library: `song_id → Song` with O(1) lookup |
| **Doubly linked list** | every playlist, including "All Songs". Next and previous are O(1) |
| **Circular linked list** | 🔁 Loop: the last song links back to the first, so a playlist repeats forever |
| **Stack** (linked list) | recently played history and undo |
| **Merge sort** | sorting any playlist by title, artist, duration or times played |

```
 Streamlit (frontend)  --HTTP/JSON-->  Flask (backend)  -->  dsa.py
 localhost:8501                        localhost:5000        hash map, linked lists, stacks, merge sort
        |                                     |
        +--- <audio> + cover images ----------+  backend/music/*.mp3
```

## Project structure

```
Music_Playlist_Manager/
├── backend/
│   ├── dsa.py          <- the DSA code: Song, Stack, Playlist (DLL + merge sort), MusicLibrary
│   ├── app.py          <- Flask REST API, audio streaming, cover art
│   ├── music/          <- your audio files live here
│   └── playlist.json   <- saved automatically (library, playlists, history, undo)
├── frontend/
│   └── app.py          <- Streamlit UI
├── .streamlit/config.toml  <- dark theme
├── cpp_version/        <- the original console version in C++
├── tests/              <- pytest suite for dsa.py and the Flask API
├── requirements.txt
├── requirements-dev.txt    <- pytest
└── run.bat             <- starts both servers on Windows
```

## Running the tests

```
pip install -r requirements-dev.txt
python -m pytest
```

The tests cover the stack, linked-list inserts and removes, merge sort (every key, both orders, stability), the player, every kind of undo, save/load, and the API's input checks. The API tests use a temporary folder, so they never touch your `playlist.json` or `music/` folder.

## How to run

1. Install the dependencies (once):
   ```
   pip install -r requirements.txt
   ```
2. Start the app. Either double-click **`run.bat`**, or use two terminals from the project folder:
   ```
   python backend/app.py
   python -m streamlit run frontend/app.py
   ```
3. Open http://localhost:8501. Go to **Your Library → Upload songs** and add your mp3/m4a/flac/wav/ogg files. You can also copy files into `backend/music/` and click **Import**. The title, artist, length and album art are read from the files' tags.

If you change the Python code, restart both servers.

## Using the app

| Where | What you can do |
|---|---|
| **Home** | playlist cards (Open / ▶ Play), recently played, recently added |
| **Search** | find songs by title or artist; ▶ to play, ＋ to add to a playlist |
| **Your Library** | all songs; upload or import; ▶ Play all; 🔁 loop; sort; 🗑 delete from the library |
| **Sidebar ＋** | create a new playlist |
| **Playlist page** | ▶ Play, 🔁 loop, ✏️ rename, 🗑 delete, sort, ✕ remove songs, "Add songs to this playlist" |
| **Now-playing bar** | ⏮ previous, ▶ play, ⏭ next, ↩ back in history, 🔁 loop the list that's playing, auto-play next |
| **Sidebar ↶ Undo** | undo the last delete or removal (song, playlist, or song removed from a playlist) |

The music keeps playing while you browse between pages.

## Features → data structure

| Feature | What happens in `dsa.py` | Time |
|---|---|---|
| Upload a song | insert into the hash map + append to the "All Songs" DLL | O(1) |
| Look up a song by ID | `songs[song_id]` (hash map) | O(1) |
| Create a playlist | new empty doubly linked list | O(1) |
| ＋ Add to playlist | duplicate check (linear scan), then append at `tail` | O(n) |
| ⏭ Next / ⏮ Previous | `current = current.next` / `.prev` inside the playlist being played. Stops at the ends unless the list is looped | O(1) |
| 🔁 Loop on / off | link `tail.next = head` and `head.prev = tail` (circular), or set both back to `None` | O(1) |
| ✕ Remove from playlist | find the node, relink `prev` ↔ `next`, push onto the **undo stack** | O(n) |
| 🗑 Delete song | remove it from the library and every playlist, push its old positions onto the undo stack | O(P·n) |
| ↶ Undo | pop the undo stack and put everything back in its old position | O(P·n) |
| Play a song | push its ID onto the **history stack** | O(1) |
| ↩ Back in history | pop the history stack, replay the song beneath it | O(1)* |
| ⇅ Sort | **merge sort** on the linked list (slow/fast-pointer split, then merge) | O(n log n) |
| 🔍 Search | linear scan of the library | O(n) |

\* plus an O(n) search to find that song's node in the playlist.

### Design notes
- **Each playlist is its own doubly linked list.** The same `Song` object can sit in several lists. Its play count is shared, but each list has its own order. The player remembers which list it is playing from (the "context"), so Next and Previous follow that playlist's links.
- **Loop = a circular linked list.** Turning 🔁 Loop on joins the two ends of that playlist's list, so the last song's `next` is the first song and the first song's `prev` is the last. Next and Previous don't need an "if at the end, go back to the start" check: they just follow the pointer. With loop off, the ends point to `None` and playback stops after the last song. Each playlist (and All Songs) has its own loop setting, and it is saved.
- **Keeping the ring safe.** A circular list has no `None` at the end, so a `while node is not None` loop would never finish. Every traversal counts `count` steps instead. Methods that relink nodes (append, insert, remove, merge sort) open the ring first and close it again afterwards.
- **Why a hash map for the library?** The audio and cover routes look songs up by ID on every request. A dict makes that O(1) instead of walking a list.
- **Why a stack for undo?** You always undo the most recent action first, which is last-in, first-out. Each undo entry stores enough to reverse the action. For example, a deleted song remembers its index in the library and in every playlist it was in.
- **Why merge sort?** Linked lists have no random access, so quicksort and heapsort don't fit well. Merge sort only needs sequential access. It is O(n log n) in every case and stable. It relinks nodes instead of copying data, so the song that's playing keeps playing after a sort.

## REST API (Flask)

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/state` | library, playlists, current song, history, undo info |
| POST | `/api/songs` | upload an audio file (`file`, optional `title`, `artist`) |
| POST | `/api/import` | add new files found in `backend/music/` |
| DELETE | `/api/songs/<id>` | delete a song from the library and every playlist |
| GET | `/api/search?q=` | search the library by title or artist |
| POST | `/api/playlists` | create a playlist `{"name": ...}` |
| PATCH / DELETE | `/api/playlists/<pid>` | rename / delete a playlist |
| POST | `/api/playlists/<pid>/songs` | add a song `{"song_id": ...}` |
| DELETE | `/api/playlists/<pid>/songs/<id>` | remove a song from the playlist |
| POST | `/api/playlists/<pid>/sort` | `{"key": "title" \| "artist" \| "duration" \| "play_count", "order": "asc" \| "desc"}` (pid 0 = All Songs) |
| POST | `/api/playlists/<pid>/loop` | `{"on": true}` makes the playlist circular, `{"on": false}` makes it linear again (pid 0 = All Songs) |
| POST | `/api/play` | `{"playlist_id": p, "song_id": s}` plays s in p; `{"playlist_id": p}` plays p from the top; `{}` replays the current song |
| POST | `/api/next`, `/api/previous` | skip forward / backward |
| POST | `/api/history/back`, DELETE `/api/history` | go back in history / clear history |
| POST | `/api/undo` | undo the last delete or removal |
| GET | `/audio/<id>`, `/cover/<id>` | stream the audio (supports seeking) / album art or a generated cover |

Optional settings: `python backend/app.py --port 5050 --data some/folder`, and `streamlit run frontend/app.py -- --api http://127.0.0.1:5050`.

## Notes
- Browsers only autoplay audio after you've clicked something on the page. If the first song doesn't start by itself, press ▶ once.
- Deleting a song keeps its file in `backend/music/`, so the delete can still be undone.
- The history stack keeps the last 100 plays and the undo stack keeps the last 50 actions (`HISTORY_LIMIT` and `UNDO_LIMIT` in `dsa.py`). When a deleted song's entry drops off the bottom of the undo stack, its audio file is deleted for good.
- Uploads are limited to 200 MB per request, by both Streamlit and Flask. Bad IDs in API requests get a 400 error with a message.
- `.gitignore` keeps your music, `playlist.json` and the compiled `.exe` out of git.
- Need music to test with? Use your own files, or free-licensed tracks from sites such as Pixabay Music or the Free Music Archive.
