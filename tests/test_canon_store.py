import json

import pytest

from aftermath.canon import Canon, CanonError, rebuild


@pytest.fixture
def canon(tmp_path):
    c = Canon.create(tmp_path / "canon.db", tmp_path / "canon.jsonl")
    c.add_character("marta", "Marta", "characters/marta.md")
    c.add_character("ion", "Ion", "characters/ion.md")
    c.add_character("rosa", "Rosa", "characters/rosa.md", arrival_day=30)
    yield c
    c.close()


# ------------------------------------------------------------------- characters


def test_duplicate_character_is_refused(canon):
    with pytest.raises(CanonError):
        canon.add_character("marta", "Marta bis", "characters/marta.md")


def test_characters_are_listed_by_arrival(canon):
    assert [c.id for c in canon.characters()] == ["ion", "marta", "rosa"]
    canon.set_character_status("ion", "retired")
    assert [c.id for c in canon.characters("active")] == ["marta", "rosa"]


# -------------------------------------------------------------------- knowledge


def test_what_knows_filters_by_date_and_by_character(canon):
    lighthouse = canon.add_fact("The lighthouse went dark.", day=10, origin="simulation")
    letter = canon.add_fact("Ion burned the letter.", day=20, origin="episode", source="001")
    canon.grant_knowledge("marta", lighthouse.id, since_day=10, how="saw it")
    canon.grant_knowledge("marta", letter.id, since_day=35, how="was told by Rosa")
    canon.grant_knowledge("ion", letter.id, since_day=20, how="did it")

    assert canon.what_knows("marta", 5) == []
    assert [f.id for f in canon.what_knows("marta", 10)] == [lighthouse.id]
    assert [f.id for f in canon.what_knows("marta", 34)] == [lighthouse.id]
    assert [f.id for f in canon.what_knows("marta", 40)] == [lighthouse.id, letter.id]
    assert canon.what_knows("marta", 40)[1].how == "was told by Rosa"
    assert [f.id for f in canon.what_knows("ion", 40)] == [letter.id]


def test_nobody_knows_a_fact_before_it_happens(canon):
    fact = canon.add_fact("The ferry stops running.", day=12, origin="author")
    with pytest.raises(CanonError):
        canon.grant_knowledge("marta", fact.id, since_day=11, how="rumour")


def test_earliest_knowledge_wins(canon):
    fact = canon.add_fact("The mayor resigned.", day=3, origin="simulation")
    canon.grant_knowledge("marta", fact.id, since_day=9, how="newspaper")
    canon.grant_knowledge("marta", fact.id, since_day=4, how="overheard it")
    canon.grant_knowledge("marta", fact.id, since_day=7, how="radio")
    [known] = canon.what_knows("marta", 10)
    assert (known.since_day, known.how) == (4, "overheard it")


def test_voided_facts_are_forgotten_but_kept(canon):
    fact = canon.add_fact("The well is poisoned.", day=1, origin="simulation")
    canon.grant_knowledge("ion", fact.id, since_day=1, how="lived it")
    canon.void_fact(fact.id, voided_by="A-001")
    assert canon.what_knows("ion", 50) == []
    assert canon.facts() == []
    [kept] = canon.facts(include_voided=True)
    assert (kept.status, kept.voided_by) == ("voided", "A-001")


def test_who_knows(canon):
    fact = canon.add_fact("Someone is living in the chapel.", day=2, origin="simulation")
    canon.grant_knowledge("rosa", fact.id, since_day=31, how="found the blankets")
    canon.grant_knowledge("ion", fact.id, since_day=2, how="lives there")
    assert [k.character for k in canon.who_knows(fact.id)] == ["ion", "rosa"]
    assert [k.character for k in canon.who_knows(fact.id, day=10)] == ["ion"]


def test_fact_ids_are_sequential(canon):
    ids = [canon.add_fact(f"fact {i}", day=i, origin="author").id for i in range(3)]
    assert ids == ["F0001", "F0002", "F0003"]


# ---------------------------------------------------------------- relationships


def test_a_change_closes_the_old_relationship(canon):
    canon.relate("marta", "ion", "siblings", day=0, tension="low", past="grew up apart")
    canon.relate("ion", "marta", "siblings", day=25, tension="open feud")
    history = canon.relationship_history("marta", "ion")
    assert [(r.from_day, r.to_day, r.tension) for r in history] == [
        (0, 25, "low"),
        (25, None, "open feud"),
    ]
    assert canon.relationships(day=10)[0].tension == "low"
    assert canon.relationships(day=25)[0].tension == "open feud"
    assert canon.relationships()[0].tension == "open feud"


def test_same_day_change_replaces_instead_of_stacking(canon):
    canon.relate("marta", "ion", "friends", day=5)
    canon.relate("marta", "ion", "rivals", day=5)
    assert [r.type for r in canon.relationship_history("marta", "ion")] == ["rivals"]


def test_relationships_cannot_go_back_in_time(canon):
    canon.relate("marta", "ion", "friends", day=10)
    with pytest.raises(CanonError):
        canon.relate("marta", "ion", "rivals", day=4)


def test_end_relationship(canon):
    canon.relate("marta", "rosa", "neighbours", day=30)
    canon.end_relationship("rosa", "marta", day=60)
    assert canon.relationships() == []
    assert canon.relationships(day=45)[0].type == "neighbours"
    assert canon.relationships(character="marta", day=60) == []


def test_relationship_with_unknown_character(canon):
    with pytest.raises(CanonError):
        canon.relate("marta", "nobody", "friends", day=0)


# ----------------------------------------------------- threads and disagreements


def test_threads_open_and_close(canon):
    t = canon.open_thread("Who rings the bell at night?", day=3, opened_in="episode 002")
    assert [x.id for x in canon.threads()] == [t.id]
    canon.close_thread(t.id, day=40, closed_in="episode 009")
    assert canon.threads() == []
    with pytest.raises(CanonError):
        canon.close_thread(t.id, day=41)
    abandoned = canon.open_thread("The missing dog", day=5)
    canon.close_thread(abandoned.id, day=6, abandoned=True)
    assert [x.status for x in canon.threads(status=None)] == ["closed", "abandoned"]


def test_disagreements(canon):
    d = canon.record_disagreement(
        "Should Rosa die?", "Yes, at the end of the arc", "No, it closes too many threads"
    )
    assert [x.id for x in canon.disagreements(open_only=True)] == [d.id]
    resolved = canon.resolve_disagreement(d.id, "Rosa leaves town instead", "agreement")
    assert resolved.resolved_how == "agreement"
    assert canon.disagreements(open_only=True) == []


# ------------------------------------------------------------ events and costs


def test_events_and_cost(canon):
    canon.log_event(
        "agent_call",
        "marta",
        {"round": "A1-R1"},
        model="m",
        cache_hit_tokens=3000,
        cache_miss_tokens=200,
        output_tokens=400,
        cost_usd=0.0012,
    )
    mark = canon.log_event("agent_call", "ion", cost_usd=0.002)
    canon.log_event("note", data={"text": "ñandú"})
    assert canon.total_cost() == pytest.approx(0.0032)
    assert canon.total_cost(since_id=mark) == 0
    assert canon.events("agent_call")[0]["data"] == {"round": "A1-R1"}
    assert canon.events(since_id=mark)[0]["data"]["text"] == "ñandú"


# ---------------------------------------------------- transactions and the dump


def test_failed_transaction_leaves_no_trace(canon):
    with pytest.raises(RuntimeError), canon.transaction():
        canon.add_fact("half-approved fact", day=1, origin="episode")
        raise RuntimeError("approval interrupted")
    assert canon.facts() == []


def test_dump_is_written_after_each_change_and_rebuilds_the_db(canon, tmp_path):
    fact = canon.add_fact("The bakery opens at night now.", day=7, origin="simulation")
    canon.grant_knowledge("marta", fact.id, since_day=8, how="smelled it")
    canon.relate("marta", "rosa", "neighbours", day=30)
    canon.log_event("note", data={"x": 1})
    lines = (tmp_path / "canon.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0]) == {"schema_version": 1}
    assert any(json.loads(line).get("row", {}).get("text") == fact.text for line in lines)

    rebuilt_path = tmp_path / "rebuilt.db"
    rebuild(tmp_path / "canon.jsonl", rebuilt_path)
    with Canon.open(rebuilt_path) as rebuilt:
        assert rebuilt.what_knows("marta", 10) == canon.what_knows("marta", 10)
        assert rebuilt.relationships() == canon.relationships()
        assert rebuilt.total_cost() == canon.total_cost()
        # New ids continue where the old database left off.
        assert rebuilt.add_fact("next", day=9, origin="author").id == "F0002"


def test_open_rebuilds_a_missing_database(canon, tmp_path):
    canon.add_fact("The tide did not come back.", day=1, origin="author")
    canon.close()
    (tmp_path / "canon.db").unlink()
    with Canon.open(tmp_path / "canon.db", tmp_path / "canon.jsonl") as reopened:
        assert [f.text for f in reopened.facts()] == ["The tide did not come back."]


def test_rebuild_rejects_unknown_columns(tmp_path):
    dump = tmp_path / "bad.jsonl"
    dump.write_text('{"schema_version": 1}\n{"table": "facts", "row": {"id": "F1", "evil": 1}}\n')
    with pytest.raises(CanonError):
        rebuild(dump, tmp_path / "x.db")
    assert not (tmp_path / "x.db").exists()
