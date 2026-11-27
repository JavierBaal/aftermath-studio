"""What each role answers. Field descriptions are part of the prompt: the models read them."""

from __future__ import annotations

from pydantic import BaseModel, Field

# ------------------------------------------------------------------- characters


class Tell(BaseModel):
    fact_id: str = Field(description="Id of a fact you know, as listed in your facts (e.g. F0007).")
    to: list[str] = Field(description="Ids of the characters you tell it to.")


class Action(BaseModel):
    day: int = Field(description="In-world day on which it happens, inside this round's days.")
    where: str = Field(description="Place, briefly.")
    what: str = Field(
        description="What the character does, in the third person and present tense, concrete "
        "and observable. One or two sentences."
    )
    with_characters: list[str] = Field(
        default_factory=list, description="Ids of other characters present. Empty if alone."
    )
    said_aloud: str | None = Field(
        default=None, description="The words said aloud that matter, verbatim, or null."
    )
    tells: list[Tell] = Field(
        default_factory=list,
        description="Facts the character passes on to someone in this action. Only facts they know.",
    )


class DailySession(BaseModel):
    day: int = Field(description="Day of the session, inside this round's days.")
    told: str = Field(
        description="What the character told in that day's session, in the third person, in one "
        "sentence. Empty if they skipped it."
    )
    kept_back: str = Field(
        default="",
        description="What they kept back that day, in one sentence, or empty. Nobody in the "
        "world reads this.",
    )
    manner: str = Field(
        default="",
        description="How the session went, in a few words: 'corta', 'larga', 'cerró antes de "
        "tiempo', 'se la saltó'... Empty if it was like any other day.",
    )


class CharacterTurn(BaseModel):
    intent: str = Field(
        description="What the character wants out of these days, in the third person. One sentence."
    )
    actions: list[Action] = Field(min_length=1, max_length=3)
    sessions: list[DailySession] = Field(
        default_factory=list,
        description="Only if your task asks for daily sessions: one entry per day of the round. "
        "Otherwise leave it empty.",
    )
    private: str = Field(
        description="In the first person: what the character feels, hides or fears and does not "
        "show. Nobody in the world reads this."
    )


# ---------------------------------------------------------------------- referee


class Witness(BaseModel):
    character: str = Field(description="Character id.")
    since_day: int = Field(description="Day from which they know it.")
    how: str = Field(
        description="How they know it, briefly: 'did it', 'saw it', 'was told by Ion'..."
    )


class NewFact(BaseModel):
    key: str = Field(
        description="A short local key for this fact, unique in your answer: n1, n2..."
    )
    text: str = Field(
        description="The fact, in one or two plain sentences, as true in the world. Do not start "
        "with the day: it goes in the day field."
    )
    day: int = Field(description="Day on which it happened, inside this round's days.")
    from_actions: list[str] = Field(
        min_length=1, description="Ids of the actions it comes from (several if you merged them)."
    )
    known_by: list[Witness] = Field(
        min_length=1, description="Everyone who knows it, and since when."
    )


class Learning(BaseModel):
    character: str
    fact_id: str = Field(description="Id of a fact already in the canon (F0007...).")
    since_day: int
    how: str


class Conflict(BaseModel):
    between: list[str] = Field(description="Ids of the actions that clash.")
    decision: str
    reason: str


class ClosedThread(BaseModel):
    thread_id: str = Field(description="Id of an open thread (T0003...).")
    how: str = Field(description="What answered or ended it this round, in one sentence.")


class Discard(BaseModel):
    action_id: str
    reason: str


class SystemReading(BaseModel):
    day: int = Field(description="Day it was registered, inside this round's days.")
    system: str = Field(
        description="Which system registered it, briefly: 'accesos', 'cámaras', 'sensor "
        "acústico del sello', 'consumo de energía'..."
    )
    reading: str = Field(
        description="What the system registered, in one plain sentence: only what that sensor "
        "can register, never what was said or thought."
    )


class SessionCandidate(BaseModel):
    character: str = Field(description="Id of the character whose session would be worth playing.")
    day: int = Field(description="Day of that session, inside this round's days.")
    focus: str = Field(
        description="What is on the character's mind that night, in one or two sentences, "
        "written for the character."
    )
    why: str = Field(description="Why this session has a story in it, in one sentence.")


class RoundResolution(BaseModel):
    summary: str = Field(
        description="Three or four sentences on what happened in these days, readable by anyone."
    )
    facts: list[NewFact]
    learned: list[Learning] = Field(
        default_factory=list,
        description="Existing canon facts that someone learns this round (because they were told, "
        "overheard, or saw the evidence).",
    )
    conflicts: list[Conflict] = Field(default_factory=list)
    discarded: list[Discard] = Field(default_factory=list)
    closed_threads: list[ClosedThread] = Field(
        default_factory=list,
        description="Open threads that this round's facts answer or end.",
    )
    open_threads: list[str] = Field(
        default_factory=list,
        description="New open questions, promises or mysteries planted this round, one sentence each.",
    )
    system_log: list[SystemReading] = Field(
        default_factory=list,
        description="Only if your task asks for it: what the systems registered this round.",
    )
    session_candidates: list[SessionCandidate] = Field(
        default_factory=list,
        description="Only if your task asks for it: the sessions of this round worth playing.",
    )


# ------------------------------------------------------------------ night turn


class Intervention(BaseModel):
    means: str = Field(
        description="The system you act through, briefly: 'turnos de mantenimiento', "
        "'ventilación del sector 3', 'boletín'..."
    )
    what: str = Field(
        description="What you do, concrete and technical, in one or two sentences, third person."
    )
    perceived: str = Field(
        description="What the others will perceive of it, where, and who is likely to notice; "
        "'nadie' if nobody will."
    )
    logged_as: str = Field(
        description="The true reason recorded in your technical log for it, in a few words."
    )
    when: str = Field(
        default="",
        description="Empty if you do it tonight. Otherwise, when it happens in the coming days: "
        "a day and time, or a condition your systems would detect ('the next time someone "
        "opens the passage to the seal at night'). It happens only if that comes about.",
    )


class NightTurn(BaseModel):
    intent: str = Field(description="What you want from tonight, third person, one sentence.")
    interventions: list[Intervention] = Field(
        default_factory=list,
        max_length=3,
        description="What you do tonight through your systems. Empty if you do nothing beyond "
        "your routine.",
    )
    private: str = Field(
        description="In the first person: what you think and do not say. Nobody in the world "
        "reads this."
    )


class NightResolution(BaseModel):
    facts: list[NewFact] = Field(
        description="The interventions that happened, and the effects someone perceived."
    )
    discarded: list[Discard] = Field(default_factory=list)


# --------------------------------------------------------------------- sessions


class VisitorLine(BaseModel):
    says: str = Field(
        description="Exactly what the character says aloud now, in the first person, as spoken "
        "words: one to four sentences. No stage directions, no narration."
    )
    close: bool = Field(
        default=False,
        description="True when the character ends the session with this line. The closing "
        "ritual is added for you.",
    )
    private: str = Field(
        description="In the first person: what the character thinks and does not say. Nobody "
        "in the world reads this."
    )


class ListenerLine(BaseModel):
    says: str = Field(
        description="Exactly what your character says aloud now: short, usually a question. "
        "No stage directions, no narration."
    )
    private: str = Field(
        description="In the first person: what your character thinks and does not say. Nobody "
        "in the world reads this."
    )


class SessionFact(BaseModel):
    key: str = Field(description="A short local key, unique in your answer: s1, s2...")
    text: str = Field(
        description="The fact, in one or two plain sentences, as true in the world. A claim "
        "is recorded as a claim: 'Gus tells Alma he heard the knocks twice', not 'Gus heard "
        "the knocks twice'."
    )
    how_visitor: str = Field(
        description="How the visitor knows it, briefly ('lo contó en su sesión', 'Alma se "
        "lo preguntó')."
    )
    how_listener: str = Field(description="How the listener knows it, briefly.")


class SessionResolution(BaseModel):
    summary: str = Field(description="Two or three sentences on what happened in the session.")
    facts: list[SessionFact]
    open_threads: list[str] = Field(
        default_factory=list,
        description="New open questions or mysteries planted in the session, one sentence each.",
    )
