"""Unit tests for the hand-written data structures in backend/dsa.py."""
import random

import pytest

import dsa
from dsa import LIBRARY_ID, MusicLibrary, Playlist, Song, Stack


def make_lib(n=5):
    lib = MusicLibrary()
    for i in range(n):
        lib.add_song("Song %d" % i, "Artist %d" % (i % 2), 100 + i, "f%d.mp3" % i)
    return lib


def ids(playlist):
    return [s.id for s in playlist]


def assert_links_ok(pl):
    """prev pointers, tail and count must agree with the next pointers, and
    the ends must be linked (looped) or None (not looped)."""
    forward, node = [], pl.head
    for _ in range(pl.count):
        forward.append(node.song.id)
        node = node.next
    backward, node = [], pl.tail
    for _ in range(pl.count):
        backward.append(node.song.id)
        node = node.prev
    assert backward[::-1] == forward == ids(pl)
    assert len(set(forward)) == pl.count
    if pl.count:
        if pl.looped:
            assert pl.is_circular()
        else:
            assert pl.head.prev is None and pl.tail.next is None
    else:
        assert pl.head is None and pl.tail is None


# ------------------------------------------------------------------- Stack
class TestStack:
    def test_lifo(self):
        s = Stack()
        for i in range(3):
            s.push(i)
        assert s.peek() == 2
        assert [s.pop(), s.pop(), s.pop()] == [2, 1, 0]
        assert s.is_empty()

    def test_pop_empty_raises(self):
        with pytest.raises(IndexError):
            Stack().pop()
        with pytest.raises(IndexError):
            Stack().peek()

    def test_limit_drops_oldest(self):
        s = Stack(max_size=3)
        dropped = [s.push(i) for i in range(5)]
        assert dropped == [None, None, None, 0, 1]
        assert s.to_list() == [4, 3, 2]
        assert len(s) == 3

    def test_limit_of_one(self):
        s = Stack(max_size=1)
        assert s.push("a") is None
        assert s.push("b") == "a"
        assert s.to_list() == ["b"]


# ---------------------------------------------------------------- Playlist
class TestPlaylist:
    def songs(self, n):
        return [Song(i, "t%d" % i, "a", i, "f") for i in range(1, n + 1)]

    @pytest.mark.parametrize("pos", [-1, 0, 1, 2, 3, 10])
    def test_insert_at(self, pos):
        pl = Playlist(1, "p")
        for s in self.songs(3):
            pl.append(s)
        pl.insert_at(Song(99, "x", "a", 1, "f"), pos)
        expected = [1, 2, 3]
        expected.insert(max(0, min(pos, 3)), 99)
        assert ids(pl) == expected
        assert_links_ok(pl)

    def test_insert_into_empty(self):
        pl = Playlist(1, "p")
        pl.insert_at(Song(1, "x", "a", 1, "f"), 0)
        assert ids(pl) == [1]
        assert_links_ok(pl)

    @pytest.mark.parametrize("victim", [1, 3, 5])
    def test_remove_head_middle_tail(self, victim):
        pl = Playlist(1, "p")
        for s in self.songs(5):
            pl.append(s)
        node, index, neighbour = pl.remove(victim)
        assert node.song.id == victim and index == victim - 1
        assert neighbour is not None
        assert victim not in ids(pl)
        assert_links_ok(pl)

    def test_remove_missing(self):
        pl = Playlist(1, "p")
        assert pl.remove(42) == (None, -1, None)


# -------------------------------------------------------------- merge sort
class TestMergeSort:
    @pytest.mark.parametrize("key", dsa.SORT_KEYS)
    @pytest.mark.parametrize("ascending", [True, False])
    def test_matches_python_sort(self, key, ascending):
        rng = random.Random(7)
        pl = Playlist(1, "p")
        for i in range(60):
            s = Song(i, "t%d" % rng.randint(0, 15), "a%d" % rng.randint(0, 4),
                     rng.randint(60, 300), "f", play_count=rng.randint(0, 5))
            pl.append(s)
        before = list(pl)
        pl.sort(key, ascending)
        value = lambda s: Playlist._sort_value(s, key)
        assert [value(s) for s in pl] == sorted(map(value, before), reverse=not ascending)
        assert_links_ok(pl)

    def test_stable(self):
        pl = Playlist(1, "p")
        for i, title in enumerate(["b", "a", "b", "a"]):
            pl.append(Song(i, title, "x", 1, "f"))
        pl.sort("title")
        assert ids(pl) == [1, 3, 0, 2]          # equal titles keep their order

    def test_unknown_key(self):
        with pytest.raises(ValueError):
            Playlist(1, "p").sort("colour")

    def test_playing_node_survives_sort(self):
        lib = make_lib(5)
        lib.play(LIBRARY_ID, 3)
        lib.sort_playlist(LIBRARY_ID, "duration", ascending=False)
        assert lib.current_song().id == 3
        assert lib.next().id == 2               # follows the new order


# ------------------------------------------------------------------ player
class TestPlayer:
    def test_stops_at_ends_without_loop(self):
        lib = make_lib(3)
        lib.play(LIBRARY_ID, 3)
        assert lib.at_end() and lib.next() is None
        assert lib.current_song().id == 3
        lib.play(LIBRARY_ID, 1)
        assert lib.at_start() and lib.previous() is None

    def test_wraps_when_looped(self):
        lib = make_lib(3)
        lib.set_loop(LIBRARY_ID, True)
        lib.play(LIBRARY_ID, 3)
        assert not lib.at_end()
        assert lib.next().id == 1
        assert lib.previous().id == 3

    def test_play_counts_and_history(self):
        lib = make_lib(3)
        lib.play(LIBRARY_ID)
        lib.next()
        assert lib.songs[1].play_count == 1
        assert lib.history.to_list() == [2, 1]

    def test_history_is_limited(self):
        lib = make_lib(3)
        lib.set_loop(LIBRARY_ID, True)
        lib.play(LIBRARY_ID)
        for _ in range(dsa.HISTORY_LIMIT * 3):
            lib.next()
        assert len(lib.history) == dsa.HISTORY_LIMIT

    def test_back_in_history(self):
        lib = make_lib(3)
        lib.play(LIBRARY_ID, 1)
        lib.play(LIBRARY_ID, 3)
        assert lib.back_in_history().id == 1
        assert lib.history.to_list() == [1]

    def test_back_skips_deleted(self):
        lib = make_lib(3)
        lib.play(LIBRARY_ID, 1)
        lib.play(LIBRARY_ID, 2)
        lib.play(LIBRARY_ID, 3)
        lib.delete_song(2)
        assert lib.back_in_history().id == 1


# ------------------------------------------------- loop (circular list)
class TestLoop:
    def looped_list(self, n):
        pl = Playlist(1, "p")
        for i in range(1, n + 1):
            pl.append(Song(i, "t%d" % (n - i), "a", i, "f"))
        pl.set_loop(True)
        return pl

    def test_loop_on_and_off(self):
        pl = self.looped_list(3)
        assert pl.is_circular()
        assert pl.tail.next is pl.head and pl.head.prev is pl.tail
        assert_links_ok(pl)
        pl.set_loop(False)
        assert not pl.is_circular()
        assert_links_ok(pl)

    def test_single_song_ring(self):
        pl = self.looped_list(1)
        assert pl.head.next is pl.head and pl.head.prev is pl.head

    def test_empty_playlist_can_loop(self):
        pl = Playlist(1, "p")
        pl.set_loop(True)
        assert ids(pl) == []
        pl.append(Song(1, "x", "a", 1, "f"))
        assert pl.is_circular()

    def test_iteration_and_find_terminate(self):
        pl = self.looped_list(4)
        assert ids(pl) == [1, 2, 3, 4]
        assert pl.find(99) == (None, -1)
        assert pl.total_duration() == 10

    def test_append_keeps_ring(self):
        pl = self.looped_list(3)
        pl.append(Song(9, "x", "a", 1, "f"))
        assert ids(pl) == [1, 2, 3, 9]
        assert_links_ok(pl)

    @pytest.mark.parametrize("pos", [0, 2, 5])
    def test_insert_keeps_ring(self, pos):
        pl = self.looped_list(3)
        pl.insert_at(Song(9, "x", "a", 1, "f"), pos)
        assert_links_ok(pl)

    @pytest.mark.parametrize("victim", [1, 2, 3])
    def test_remove_keeps_ring(self, victim):
        pl = self.looped_list(3)
        pl.remove(victim)
        assert victim not in ids(pl)
        assert_links_ok(pl)

    def test_remove_last_song(self):
        pl = self.looped_list(1)
        pl.remove(1)
        assert_links_ok(pl)
        assert pl.looped                     # stays in loop mode for new songs

    def test_sort_keeps_ring(self):
        pl = self.looped_list(6)
        pl.sort("title")
        assert ids(pl) == [6, 5, 4, 3, 2, 1]
        assert_links_ok(pl)

    def test_playlist_loops_but_library_does_not(self):
        lib = make_lib(3)
        pl = lib.create_playlist("P")
        lib.add_to_playlist(pl.id, 1)
        lib.add_to_playlist(pl.id, 2)
        lib.set_loop(pl.id, True)
        lib.play(pl.id, 2)
        assert [lib.next().id for _ in range(4)] == [1, 2, 1, 2]
        lib.play(LIBRARY_ID, 3)
        assert lib.next() is None

    def test_delete_playing_song_in_looped_list(self):
        lib = make_lib(3)
        lib.set_loop(LIBRARY_ID, True)
        lib.play(LIBRARY_ID, 3)
        lib.delete_song(3)
        assert lib.current_song().id == 2
        assert lib.next().id == 1
        assert_links_ok(lib.library)
        lib.undo()
        assert_links_ok(lib.library)
        assert ids(lib.library) == [1, 2, 3]

    def test_unknown_playlist(self):
        assert make_lib(1).set_loop(42, True) is None

    def test_loop_survives_save_load_and_undo(self):
        lib = make_lib(3)
        pl = lib.create_playlist("P")
        lib.add_to_playlist(pl.id, 1)
        lib.set_loop(pl.id, True)
        lib.set_loop(LIBRARY_ID, True)
        copy = MusicLibrary.from_dict(lib.to_dict())
        assert copy.library.is_circular() and copy.playlists[pl.id].is_circular()
        copy.delete_playlist(pl.id)
        copy.undo()
        assert copy.playlists[pl.id].is_circular()

    def test_old_save_files_load_unlooped(self):
        data = make_lib(2).to_dict()
        del data["library_looped"]
        assert not MusicLibrary.from_dict(data).library.looped


# -------------------------------------------------------------------- undo
class TestUndo:
    def test_undo_delete_song_restores_positions(self):
        lib = make_lib(5)
        pl = lib.create_playlist("P")
        for sid in (4, 2, 5):
            lib.add_to_playlist(pl.id, sid)
        lib.delete_song(2)
        assert 2 not in lib.songs and ids(pl) == [4, 5]
        lib.undo()
        assert ids(lib.library) == [1, 2, 3, 4, 5]
        assert ids(pl) == [4, 2, 5]
        assert_links_ok(pl)

    def test_undo_delete_playlist_keeps_order(self):
        lib = make_lib(3)
        a, b, c = (lib.create_playlist(n) for n in "ABC")
        lib.add_to_playlist(b.id, 3)
        lib.delete_playlist(b.id)
        lib.undo()
        assert [p.name for p in lib.all_playlists()] == ["A", "B", "C"]
        assert ids(lib.playlists[b.id]) == [3]

    def test_undo_remove_from_playlist(self):
        lib = make_lib(3)
        pl = lib.create_playlist("P")
        for sid in (1, 2, 3):
            lib.add_to_playlist(pl.id, sid)
        lib.remove_from_playlist(pl.id, 2)
        lib.undo()
        assert ids(pl) == [1, 2, 3]

    def test_chained_undo(self):
        lib = make_lib(5)
        pl = lib.create_playlist("P")
        lib.add_to_playlist(pl.id, 3)
        lib.add_to_playlist(pl.id, 5)
        lib.play(pl.id, 3)
        lib.delete_song(3)
        assert lib.current_song().id == 5       # player moved to the neighbour
        lib.delete_playlist(pl.id)
        lib.undo()
        lib.undo()
        assert ids(lib.playlists[pl.id]) == [3, 5]

    def test_nothing_to_undo(self):
        assert MusicLibrary().undo() is None

    def test_undo_is_limited_and_reports_orphans(self):
        lib = make_lib(dsa.UNDO_LIMIT + 2)
        for sid in range(1, dsa.UNDO_LIMIT + 3):
            lib.delete_song(sid)
        assert len(lib.undo_stack) == dsa.UNDO_LIMIT
        assert lib.take_orphan_files() == ["f0.mp3", "f1.mp3"]
        assert lib.take_orphan_files() == []


# --------------------------------------------------------------- save/load
def test_round_trip():
    lib = make_lib(4)
    pl = lib.create_playlist("P")
    lib.add_to_playlist(pl.id, 2)
    lib.add_to_playlist(pl.id, 4)
    lib.play(pl.id, 4)
    lib.next()
    lib.delete_song(1)
    copy = MusicLibrary.from_dict(lib.to_dict())
    assert copy.to_dict() == lib.to_dict()
    assert copy.context.id == pl.id
    assert copy.undo()                           # undo still works after a reload
    assert 1 in copy.songs
