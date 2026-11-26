import pytest
import yaml

from aftermath.canon import CanonError, Document, create_universe, loads, open_universe, vcs


@pytest.fixture
def universe(tmp_path):
    u = create_universe(tmp_path, "salt-harbour", "Salt Harbour", "es", git=vcs.available())
    yield u
    u.close()


def test_create_lays_out_the_folder(universe):
    root = universe.root
    for d in ("bible/places", "characters", "visual-kit", "arcs", "episodes", "sessions"):
        assert (root / d).is_dir()
    for f in ("universe.yaml", "canon.db", "canon.jsonl", "bible/core.md", "bible/voice.md"):
        assert (root / f).is_file()
    config = yaml.safe_load((root / "universe.yaml").read_text(encoding="utf-8"))
    assert config["phase"] == 1
    assert config["story_language"] == "es"
    assert config["settings"]["characters_can_die"] is None


def test_create_refuses_bad_ids_and_existing_folders(tmp_path, universe):
    with pytest.raises(CanonError):
        create_universe(tmp_path, "Salt Harbour", "x", "es", git=False)
    with pytest.raises(CanonError):
        create_universe(tmp_path, "salt-harbour", "again", "es", git=False)


def test_documents_round_trip(universe):
    doc = Document({"id": "marta", "status": "active", "voice_id": None}, "Marta repara redes.\n")
    universe.write_document("characters/marta.md", doc)
    back = universe.read_document("characters/marta.md")
    assert back.meta == doc.meta and back.body == doc.body
    assert "characters/marta.md" in universe.list_documents("characters")


@pytest.mark.parametrize(
    "bad",
    [
        "../outside.md",
        "/etc/passwd.md",
        "canon.jsonl",
        "universe.yaml",
        "bible/../../x.md",
        "bible/notes.txt",
    ],
)
def test_documents_stay_inside_the_universe(universe, bad):
    with pytest.raises(CanonError):
        universe.write_document(bad, Document({}, "x"))


def test_core_word_count(universe):
    universe.write_document("bible/core.md", Document({"title": "Core"}, "uno dos tres\ncuatro\n"))
    assert universe.core_words() == 4


def test_reopen_rebuilds_canon_from_the_dump(universe, tmp_path):
    universe.canon.add_character("marta", "Marta", "characters/marta.md")
    universe.close()
    (universe.root / "canon.db").unlink()
    with open_universe(universe.root) as again:
        assert [c.id for c in again.canon.characters()] == ["marta"]


def test_open_refuses_a_plain_folder(tmp_path):
    (tmp_path / "plain").mkdir()
    with pytest.raises(CanonError):
        open_universe(tmp_path / "plain")


@pytest.mark.skipif(not vcs.available(), reason="git not installed")
def test_git_versions_the_dump_but_not_the_database(universe):
    universe.canon.add_fact("The harbour froze.", day=1, origin="author")
    assert universe.commit("Add first fact") is not None
    assert universe.commit("Nothing changed") is None
    tracked = vcs._git(universe.root, "ls-files").stdout.split()
    assert "canon.jsonl" in tracked
    assert "canon.db" not in tracked


def test_front_matter_parsing():
    assert loads("no front matter\n").meta == {}
    doc = loads("---\nid: x\n---\nbody\n")
    assert (doc.meta, doc.body) == ({"id": "x"}, "body\n")
    assert loads("﻿---\na: 1\n---\n").meta == {"a": 1}
    with pytest.raises(ValueError):
        loads("---\nid: x\nbody without closing\n")
    with pytest.raises(ValueError):
        loads("---\n- a list\n---\n")
    assert Document({}, "plain").dumps() == "plain\n"
