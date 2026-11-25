"""Tests for the Flask REST API in backend/app.py (uses a temp data folder)."""
import io
import os

import dsa


def upload(client, name="track.mp3", data=b"\x00" * 2048):
    return client.post("/api/songs", data={"file": (io.BytesIO(data), name)},
                       content_type="multipart/form-data")


def test_upload_and_state(client):
    r = upload(client)
    assert r.status_code == 201
    state = client.get("/api/state").get_json()
    assert [s["title"] for s in state["library"]["songs"]] == ["track"]


def test_upload_rejects_other_types(client):
    assert upload(client, name="notes.txt").status_code == 400


def test_upload_too_large(client, server):
    server.app.config["MAX_CONTENT_LENGTH"] = 1024
    r = upload(client, data=b"\x00" * 4096)
    assert r.status_code == 413
    assert r.get_json()["ok"] is False


def test_play_rejects_bad_ids(client):
    upload(client)
    for body in ({"playlist_id": "abc"}, {"playlist_id": 1.5},
                 {"playlist_id": True}, {"playlist_id": 0, "song_id": "x"}):
        r = client.post("/api/play", json=body)
        assert r.status_code == 400, body


def test_play_accepts_numeric_strings(client):
    upload(client)
    r = client.post("/api/play", json={"playlist_id": "0", "song_id": "1"})
    assert r.status_code == 200 and r.get_json()["ok"]


def test_add_to_playlist_accepts_string_id(client):
    upload(client)
    pid = client.post("/api/playlists", json={"name": "Mix"}).get_json()["playlist_id"]
    r = client.post("/api/playlists/%d/songs" % pid, json={"song_id": "1"})
    assert r.get_json()["ok"]
    r = client.post("/api/playlists/%d/songs" % pid, json={"song_id": "one"})
    assert r.status_code == 400


def test_sort_validation(client):
    assert client.post("/api/playlists/0/sort", json={"key": "colour"}).status_code == 400
    assert client.post("/api/playlists/0/sort", json={"key": "title", "order": "up"}).status_code == 400
    assert client.post("/api/playlists/0/sort", json={"key": "title", "order": "desc"}).status_code == 200


def test_non_object_json_body(client):
    r = client.post("/api/playlists", json=["not", "an", "object"])
    assert r.status_code == 400


def test_orphaned_files_are_deleted(client, server, monkeypatch):
    monkeypatch.setattr(server.lib.undo_stack, "max_size", 1)
    upload(client, name="a.mp3")
    upload(client, name="b.mp3")
    client.delete("/api/songs/1")
    assert os.path.exists(os.path.join(server.MUSIC_DIR, "a.mp3"))   # still undoable
    client.delete("/api/songs/2")                                     # pushes a.mp3's entry out
    assert not os.path.exists(os.path.join(server.MUSIC_DIR, "a.mp3"))
    assert os.path.exists(os.path.join(server.MUSIC_DIR, "b.mp3"))


def test_loop_toggle(client):
    upload(client, name="a.mp3")
    upload(client, name="b.mp3")
    client.post("/api/play", json={"playlist_id": 0, "song_id": 2})
    r = client.post("/api/next").get_json()
    assert r["ok"] is False and "End of" in r["message"]

    r = client.post("/api/playlists/0/loop", json={"on": True}).get_json()
    assert r["ok"] and r["state"]["library"]["looped"] and r["state"]["context"]["looped"]
    r = client.post("/api/next").get_json()
    assert r["ok"] and r["state"]["current"]["id"] == 1

    r = client.post("/api/playlists/0/loop", json={"on": False}).get_json()
    assert r["state"]["library"]["looped"] is False


def test_loop_validation(client):
    assert client.post("/api/playlists/0/loop", json={"on": "yes"}).status_code == 400
    assert client.post("/api/playlists/0/loop", json={}).status_code == 400
    assert client.post("/api/playlists/7/loop", json={"on": True}).status_code == 404


def test_state_is_saved(client, server):
    upload(client)
    client.post("/api/playlists", json={"name": "Saved"})
    assert os.path.exists(server.DATA_FILE)
    with open(server.DATA_FILE, encoding="utf-8") as f:
        saved = dsa.MusicLibrary.from_dict(__import__("json").load(f))
    assert [p.name for p in saved.all_playlists()] == ["Saved"]
