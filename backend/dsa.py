"""
Core DSA logic for SoundStack, the music playlist manager.

Everything here is implemented by hand (no list.sort(), no deque, no
collections) because that is the point of the assignment:

    * Hash map (dict)     -> the song library, song_id -> Song, O(1) lookup.
    * Doubly linked list  -> every playlist, including "All Songs".
                             `prev` and `next` pointers make skip backward and
                             forward O(1).
    * Circular linked list-> "Loop" mode. Turning loop on links tail.next to
                             head and head.prev to tail in O(1), so Next on the
                             last song simply follows the pointer back to the
                             first. Loop off breaks the ring again.
    * Stack               -> (a) recently played history, (b) undo.
                             Linked-list based, push/pop at the top in O(1).
    * Merge sort          -> sorts any playlist by title, artist, duration or
                             times played in O(n log n). Stable.

The Flask server (app.py) only calls methods on `MusicLibrary`.
"""

LIBRARY_ID = 0          # the built-in "All Songs" playlist
SORT_KEYS = ("title", "artist", "duration", "play_count")
HISTORY_LIMIT = 100     # most recent plays kept in the history stack
UNDO_LIMIT = 50         # most recent undoable actions kept


# =============================================================================
#  Song record
# =============================================================================
class Song:
    def __init__(self, song_id, title, artist, duration, filename, play_count=0):
        self.id = song_id
        self.title = title
        self.artist = artist
        self.duration = duration      # seconds (int)
        self.filename = filename      # audio file inside backend/music/
        self.play_count = play_count

    def to_dict(self):
        return {"id": self.id, "title": self.title, "artist": self.artist,
                "duration": self.duration, "filename": self.filename,
                "play_count": self.play_count}

    @staticmethod
    def from_dict(d):
        return Song(d["id"], d["title"], d["artist"], d["duration"],
                    d["filename"], d.get("play_count", 0))


# =============================================================================
#  STACK (singly linked list; the head is the top)
# =============================================================================
class _StackNode:
    __slots__ = ("data", "next")

    def __init__(self, data, nxt):
        self.data = data
        self.next = nxt


class Stack:
    def __init__(self, max_size=None):
        self._top = None
        self._size = 0
        self.max_size = max_size          # None = unlimited

    def push(self, item):
        """O(1). If the stack is over `max_size`, the oldest item (the bottom)
        is dropped and returned; otherwise returns None. Dropping the bottom
        walks the list, so a full push is O(max_size)."""
        self._top = _StackNode(item, self._top)
        self._size += 1
        if self.max_size is not None and self._size > self.max_size:
            return self._drop_bottom()
        return None

    def _drop_bottom(self):
        if self._top.next is None:        # only one item
            item, self._top = self._top.data, None
        else:
            node = self._top
            while node.next.next is not None:
                node = node.next
            item, node.next = node.next.data, None
        self._size -= 1
        return item

    def pop(self):                        # O(1)
        if self._top is None:
            raise IndexError("pop from empty stack")
        item = self._top.data
        self._top = self._top.next
        self._size -= 1
        return item

    def peek(self):                       # O(1)
        if self._top is None:
            raise IndexError("peek from empty stack")
        return self._top.data

    def is_empty(self):
        return self._top is None

    def clear(self):
        self._top = None
        self._size = 0

    def __len__(self):
        return self._size

    def to_list(self):
        """Items from top (most recent) to bottom, without popping."""
        out, node = [], self._top
        while node is not None:
            out.append(node.data)
            node = node.next
        return out


# =============================================================================
#  PLAYLIST (doubly linked list of songs)
# =============================================================================
class _Node:
    __slots__ = ("song", "prev", "next")

    def __init__(self, song):
        self.song = song
        self.prev = None
        self.next = None


class Playlist:
    """A doubly linked list of songs that can be switched into a circular
    doubly linked list ("loop" mode).

    Linear:    None <- head <-> ... <-> tail -> None
    Circular:  tail.next is head and head.prev is tail

    Every traversal counts `self.count` steps instead of waiting for None, so
    the same code works for both shapes and never loops forever. Methods that
    relink nodes open the ring first and close it again afterwards."""

    def __init__(self, playlist_id, name):
        self.id = playlist_id
        self.name = name
        self.head = None
        self.tail = None
        self.count = 0
        self.looped = False

    def __len__(self):
        return self.count

    def _nodes(self):                         # head -> tail, exactly `count` nodes
        node = self.head
        for _ in range(self.count):
            yield node
            node = node.next

    def __iter__(self):                       # iterate songs head -> tail
        for node in self._nodes():
            yield node.song

    def find(self, song_id):
        """Linear search: returns (node, index) or (None, -1). O(n)."""
        for index, node in enumerate(self._nodes()):
            if node.song.id == song_id:
                return node, index
        return None, -1

    # --------------------------------------------------- circular (loop) mode
    def _close_ring(self):                    # O(1)
        if self.looped and self.head is not None:
            self.tail.next = self.head
            self.head.prev = self.tail

    def _open_ring(self):                     # O(1)
        if self.head is not None:
            self.tail.next = None
            self.head.prev = None

    def set_loop(self, on):
        """Loop on = make the list circular; loop off = make it linear."""
        if on:
            self.looped = True
            self._close_ring()
        else:
            self._open_ring()
            self.looped = False

    def is_circular(self):
        return self.head is not None and self.tail.next is self.head \
            and self.head.prev is self.tail

    def contains(self, song_id):
        return self.find(song_id)[0] is not None

    def total_duration(self):
        return sum(s.duration for s in self)

    def append(self, song):                   # O(1) thanks to `tail`
        self._open_ring()
        node = self._append(song)
        self._close_ring()
        return node

    def _append(self, song):
        node = _Node(song)
        node.prev = self.tail
        if self.tail:
            self.tail.next = node
        else:
            self.head = node
        self.tail = node
        self.count += 1
        return node

    def insert_at(self, song, pos):           # O(n)
        self._open_ring()
        node = self._insert_at(song, pos)
        self._close_ring()
        return node

    def _insert_at(self, song, pos):
        if pos >= self.count:
            return self._append(song)
        node = _Node(song)
        if pos <= 0:
            node.next = self.head
            self.head.prev = node
            self.head = node
        else:
            at = self.head
            for _ in range(pos):
                at = at.next
            node.prev, node.next = at.prev, at
            at.prev.next = node
            at.prev = node
        self.count += 1
        return node

    def remove(self, song_id):
        """Unlink a song. Returns (node, old_index, neighbour) where
        neighbour is the node that should become 'current' if needed."""
        node, index = self.find(song_id)
        if node is None:
            return None, -1, None
        self._open_ring()
        neighbour = node.next or node.prev
        if node.prev:
            node.prev.next = node.next
        else:
            self.head = node.next
        if node.next:
            node.next.prev = node.prev
        else:
            self.tail = node.prev
        self.count -= 1
        node.prev = node.next = None
        self._close_ring()
        return node, index, neighbour

    # -------------------------------------------------- MERGE SORT, O(n log n)
    def sort(self, key, ascending=True):
        if key not in SORT_KEYS:
            raise ValueError("unknown sort key: %s" % key)
        if self.count < 2:
            return
        self._open_ring()                     # merge sort needs None-terminated lists
        self.head = self._merge_sort(self.head, key, ascending)

        # Merge sort only relinks `next`, so rebuild `prev` and `tail`.
        prev, node = None, self.head
        while node is not None:
            node.prev = prev
            prev, node = node, node.next
        self.tail = prev
        self._close_ring()
        # Nodes were relinked, not copied, so a playing node stays valid.

    @staticmethod
    def _sort_value(song, key):
        if key == "title":
            return (song.title.lower(),)
        if key == "artist":
            return (song.artist.lower(), song.title.lower())
        if key == "duration":
            return (song.duration,)
        return (song.play_count,)

    @classmethod
    def _comes_before(cls, a, b, key, ascending):
        va, vb = cls._sort_value(a, key), cls._sort_value(b, key)
        # "<=" / ">=" keep equal elements in original order -> stable sort
        return va <= vb if ascending else va >= vb

    @staticmethod
    def _split(start):
        """Cut the list in half using slow/fast pointers; return 2nd half."""
        slow, fast = start, start.next
        while fast is not None and fast.next is not None:
            slow = slow.next
            fast = fast.next.next
        second = slow.next
        slow.next = None
        return second

    @classmethod
    def _merge(cls, a, b, key, ascending):
        dummy = _Node(None)
        tail = dummy
        while a is not None and b is not None:
            if cls._comes_before(a.song, b.song, key, ascending):
                tail.next, a = a, a.next
            else:
                tail.next, b = b, b.next
            tail = tail.next
        tail.next = a if a is not None else b
        return dummy.next

    @classmethod
    def _merge_sort(cls, start, key, ascending):
        if start is None or start.next is None:
            return start
        second = cls._split(start)
        left = cls._merge_sort(start, key, ascending)
        right = cls._merge_sort(second, key, ascending)
        return cls._merge(left, right, key, ascending)

    def to_dict(self):
        return {"id": self.id, "name": self.name, "song_ids": [s.id for s in self],
                "looped": self.looped}


# =============================================================================
#  MUSIC LIBRARY  = song hash map + "All Songs" list + user playlists + player
# =============================================================================
class MusicLibrary:
    def __init__(self):
        self.songs = {}                                  # hash map: id -> Song
        self.library = Playlist(LIBRARY_ID, "All Songs")  # every song, in a DLL
        self.playlists = {}                              # id -> Playlist (insertion ordered)
        self.next_song_id = 1
        self.next_playlist_id = 1

        # player state
        self.context = self.library   # the playlist we are playing from
        self.current = None           # node inside `context`
        self.play_token = 0           # bumps on every play (UI restarts audio)

        self.history = Stack(HISTORY_LIMIT)    # song ids, most recent on top
        self.undo_stack = Stack(UNDO_LIMIT)    # dicts describing how to undo an action
        # Audio files of deleted songs whose undo entry fell off the bottom of
        # the undo stack. The server deletes these files (see app.py).
        self.orphan_files = []

    def _push_undo(self, entry):
        dropped = self.undo_stack.push(entry)
        if dropped and dropped.get("type") == "song":
            self.orphan_files.append(dropped["song"]["filename"])

    def take_orphan_files(self):
        files, self.orphan_files = self.orphan_files, []
        return files

    # ------------------------------------------------------------- lookups
    def get_playlist(self, playlist_id):
        if playlist_id == LIBRARY_ID:
            return self.library
        return self.playlists.get(playlist_id)

    def all_playlists(self):
        return list(self.playlists.values())

    def current_song(self):
        return self.current.song if self.current else None

    def _after_unlink(self, playlist, node, neighbour):
        """If the node we just removed was playing, move the player."""
        if self.context is playlist and self.current is node:
            self.current = neighbour

    def _ensure_current(self):
        if self.current is None and len(self.library):
            self.context, self.current = self.library, self.library.head

    # --------------------------------------------------------------- songs
    def add_song(self, title, artist, duration, filename):
        song = Song(self.next_song_id, title, artist, int(duration), filename)
        self.next_song_id += 1
        self.songs[song.id] = song           # O(1) hash map insert
        self.library.append(song)            # O(1) append to DLL
        self._ensure_current()
        return song

    def delete_song(self, song_id):
        """Remove a song from the library AND every playlist (undoable)."""
        song = self.songs.get(song_id)
        if song is None:
            return None
        memberships = []
        for pl in self.all_playlists():
            node, index, neighbour = pl.remove(song_id)
            if node is not None:
                memberships.append([pl.id, index])
                self._after_unlink(pl, node, neighbour)
        node, lib_index, neighbour = self.library.remove(song_id)
        self._after_unlink(self.library, node, neighbour)
        del self.songs[song_id]
        self._push_undo({"type": "song", "song": song.to_dict(),
                              "position": lib_index, "memberships": memberships})
        self._ensure_current()
        return song

    # ----------------------------------------------------------- playlists
    def create_playlist(self, name):
        pl = Playlist(self.next_playlist_id, name)
        self.next_playlist_id += 1
        self.playlists[pl.id] = pl
        return pl

    def rename_playlist(self, playlist_id, name):
        pl = self.playlists.get(playlist_id)
        if pl:
            pl.name = name
        return pl

    def delete_playlist(self, playlist_id):
        pl = self.playlists.get(playlist_id)
        if pl is None:
            return None
        order = list(self.playlists.keys()).index(playlist_id)
        del self.playlists[playlist_id]
        if self.context is pl:              # keep playing the same song from the library
            song = self.current_song()
            self.context = self.library
            self.current = self.library.find(song.id)[0] if song else None
            self._ensure_current()
        self._push_undo({"type": "playlist", "playlist": pl.to_dict(), "order": order})
        return pl

    def add_to_playlist(self, playlist_id, song_id):
        pl, song = self.playlists.get(playlist_id), self.songs.get(song_id)
        if pl is None or song is None or pl.contains(song_id):
            return None
        pl.append(song)
        return pl

    def remove_from_playlist(self, playlist_id, song_id):
        pl = self.playlists.get(playlist_id)
        if pl is None:
            return None
        node, index, neighbour = pl.remove(song_id)
        if node is None:
            return None
        self._after_unlink(pl, node, neighbour)
        if self.current is None:            # playlist became empty while playing it
            self.context = self.library
            self.current = self.library.find(song_id)[0]
        self._push_undo({"type": "remove", "playlist_id": playlist_id,
                              "song_id": song_id, "position": index})
        return node.song

    def sort_playlist(self, playlist_id, key, ascending=True):
        pl = self.get_playlist(playlist_id)
        if pl is not None:
            pl.sort(key, ascending)
        return pl

    # ---------------------------------------------------------------- undo
    @staticmethod
    def describe_undo(entry):
        if entry["type"] == "song":
            return "Restore song \"%s\"" % entry["song"]["title"]
        if entry["type"] == "playlist":
            return "Restore playlist \"%s\"" % entry["playlist"]["name"]
        return "Put song back in playlist"

    def undo_label(self):
        return None if self.undo_stack.is_empty() else self.describe_undo(self.undo_stack.peek())

    def undo(self):
        """Pop the last undoable action and reverse it. Returns a message."""
        if self.undo_stack.is_empty():
            return None
        e = self.undo_stack.pop()

        if e["type"] == "song":
            song = Song.from_dict(e["song"])
            self.songs[song.id] = song
            self.library.insert_at(song, e["position"])
            for pid, pos in e["memberships"]:
                pl = self.playlists.get(pid)
                if pl is not None:
                    pl.insert_at(song, pos)
            self._ensure_current()
            return "Restored \"%s\"." % song.title

        if e["type"] == "playlist":
            d = e["playlist"]
            pl = Playlist(d["id"], d["name"])
            for sid in d["song_ids"]:
                if sid in self.songs:
                    pl.append(self.songs[sid])
            pl.set_loop(d.get("looped", False))
            items = list(self.playlists.items())
            items.insert(min(e["order"], len(items)), (pl.id, pl))
            self.playlists = dict(items)
            return "Restored playlist \"%s\"." % pl.name

        # "remove": put a song back into a playlist at its old position
        pl, song = self.playlists.get(e["playlist_id"]), self.songs.get(e["song_id"])
        if pl is None or song is None or pl.contains(song.id):
            return "That playlist or song no longer exists."
        pl.insert_at(song, e["position"])
        return "Put \"%s\" back in %s." % (song.title, pl.name)

    # -------------------------------------------------------------- player
    def play(self, playlist_id, song_id=None):
        """Start playing a playlist (from the top, or at a given song)."""
        pl = self.get_playlist(playlist_id)
        if pl is None or len(pl) == 0:
            return None
        node = pl.head if song_id is None else pl.find(song_id)[0]
        if node is None:
            return None
        self.context, self.current = pl, node
        return self.play_current()

    def play_current(self):
        if self.current is None:
            return None
        song = self.current.song
        song.play_count += 1
        self.history.push(song.id)
        self.play_token += 1
        return song

    def at_end(self):
        """True when Next has nowhere to go (last song of a list that isn't looped)."""
        return self.current is not None and self.current.next is None

    def at_start(self):
        return self.current is not None and self.current.prev is None

    def next(self):
        """Skip forward: O(1). In a looped (circular) list the last song's
        `next` is the first song, so this wraps with no special case.
        In a linear list it returns None at the end."""
        if self.current is None or self.current.next is None:
            return None
        self.current = self.current.next
        return self.play_current()

    def previous(self):
        """Skip backward: O(1). Wraps to the last song only when looped."""
        if self.current is None or self.current.prev is None:
            return None
        self.current = self.current.prev
        return self.play_current()

    def set_loop(self, playlist_id, on):
        """Turn loop (circular linking) on or off for a playlist. O(1)."""
        pl = self.get_playlist(playlist_id)
        if pl is not None:
            pl.set_loop(bool(on))
        return pl

    def back_in_history(self):
        """Pop the song playing now and replay the one played before it."""
        if len(self.history) < 2:
            return None
        now_playing = self.history.pop()
        while not self.history.is_empty():
            sid = self.history.pop()
            if sid not in self.songs:
                continue                      # deleted since; skip it
            node = self.context.find(sid)[0]
            if node is None:                  # not in this playlist -> play from library
                self.context, node = self.library, self.library.find(sid)[0]
            self.current = node
            return self.play_current()        # pushes it back on top
        self.history.push(now_playing)
        return None

    def history_songs(self):
        return [self.songs[sid] for sid in self.history.to_list() if sid in self.songs]

    def clear_history(self):
        self.history.clear()

    # -------------------------------------------------------------- search
    def search(self, query):
        q = query.lower().strip()
        return [s for s in self.library if q in s.title.lower() or q in s.artist.lower()]

    # --------------------------------------------------------- save / load
    def to_dict(self):
        cur = self.current_song()
        return {
            "version": 2,
            "next_song_id": self.next_song_id,
            "next_playlist_id": self.next_playlist_id,
            "play_token": self.play_token,
            "songs": [s.to_dict() for s in self.library],          # library order
            "library_looped": self.library.looped,
            "playlists": [pl.to_dict() for pl in self.all_playlists()],
            "context_id": self.context.id,
            "current_song_id": cur.id if cur else None,
            "history": self.history.to_list(),                     # top first
            "undo": self.undo_stack.to_list(),                     # top first
        }

    @staticmethod
    def from_dict(data):
        lib = MusicLibrary()
        lib.play_token = data.get("play_token", 0)
        for d in data.get("songs", []):
            song = Song.from_dict(d)
            lib.songs[song.id] = song
            lib.library.append(song)
        lib.next_song_id = data.get("next_song_id", data.get("next_id", 1))
        if lib.songs:
            lib.next_song_id = max(lib.next_song_id, max(lib.songs) + 1)
        lib.library.set_loop(data.get("library_looped", False))

        if "playlists" not in data:          # file from the single-playlist version
            lib._ensure_current()
            return lib

        for d in data["playlists"]:
            pl = Playlist(d["id"], d["name"])
            for sid in d["song_ids"]:
                if sid in lib.songs:
                    pl.append(lib.songs[sid])
            pl.set_loop(d.get("looped", False))
            lib.playlists[pl.id] = pl
        lib.next_playlist_id = data.get("next_playlist_id", 1)

        ctx = lib.get_playlist(data.get("context_id", LIBRARY_ID)) or lib.library
        cur_id = data.get("current_song_id")
        node = ctx.find(cur_id)[0] if cur_id is not None else None
        if node is not None:
            lib.context, lib.current = ctx, node
        lib._ensure_current()

        # stacks are saved top-first, so push them back bottom-first
        for sid in reversed(data.get("history", [])):
            lib.history.push(sid)
        for entry in reversed(data.get("undo", [])):
            if isinstance(entry, dict):
                lib._push_undo(entry)
        return lib
