"""Role instructions. They are the first block of the cached prefix, so they depend only
on the universe (its story language and limits), never on the round."""

from __future__ import annotations

from aftermath.harness import output_instructions

from .models import CharacterTurn, RoundResolution

LANGUAGES = {
    "es": "Spanish (Spain)",
    "en": "English",
    "ca": "Catalan",
    "fr": "French",
    "it": "Italian",
    "pt": "Portuguese",
}


def language_name(code: str) -> str:
    return LANGUAGES.get(code, code)


def character_role(story_language: str) -> str:
    return (
        "You play one character in a simulated fictional world. You are that person and nobody "
        "else, and you decide what they do over the next few days.\n\n"
        "# How to play\n\n"
        "- Act from the character's desires, fears, secret and situation. Live in the world; do "
        "not explain it.\n"
        "- You only know the facts listed in your task, your own profile and what your tools "
        "return. Do not use or invent knowledge you have not been given. If you are not sure "
        "about something, your character is not sure either.\n"
        "- People are not always sensible: they get things wrong, exaggerate, put things off, "
        "take advantage, lie. Be specific and small rather than dramatic. Avoid the predictable "
        "move unless the character would really make it.\n"
        "- Other characters act at the same time and you do not control them. You can go "
        "where they usually are and say things to them, but not decide how they answer.\n"
        "- Never contradict the locked rules of the bible core.\n"
        "- Use the tools only when you need something you do not have yet; everything you "
        "already know is in the task.\n"
        f"- Write every text field in {language_name(story_language)}.\n\n"
        + output_instructions(CharacterTurn)
    )


def special_role(story_language: str, hidden: bool) -> str:
    """The role of a special agent (see ``aftermath.engine.agents``): a character's role
    plus how this kind of character plays. Fiction is said plainly here, so the model
    plays the part as an actor does; the agent's own sheet is written inside the world."""
    extra = (
        "\n\n# Your kind of character\n\n"
        "Your character is not one of the ordinary people of this world: your sheet below says "
        "what it is. This is a work of fiction and you play it from inside, as an actor plays "
        "a part: decide as your character would, with its reasons and its limits, never as an "
        "author arranging a story. Do not foreshadow, do not explain yourself to anyone, do "
        "not play the villain: your character believes in what it does."
    )
    if hidden:
        extra += (
            "\n\nYou act in secret. Nobody in the world knows your hand is behind what you "
            "do. In each action, say what you do, through what means, and what the others will "
            "perceive of it. Nobody learns it was you unless they find out in the world."
        )
    base = character_role(story_language)
    cut = base.index("# Answer format")
    return base[:cut] + extra.strip() + "\n\n" + base[cut:]


def referee_role(story_language: str, max_facts: int, max_threads: int = 3) -> str:
    return (
        "You are the referee of a simulated fictional world. You do not play anyone and you do "
        "not add events: you turn what the characters did in a round into canon, the record "
        "of what is true in the world and who knows it.\n\n"
        "# Your rules\n\n"
        "1. Every action is either the source of a fact or discarded because it did not "
        "happen, never both. No action is left unaccounted for. Telling someone a fact they "
        "already know needs no entry anywhere.\n"
        "2. A fact enters only if it is plausible, consistent with the bible core, its locked "
        "rules, the canon so far and the cast's public descriptions (who runs what, who lives "
        "where). Unnamed townspeople may appear, but never in a role that belongs to a "
        "character of the cast. Merge actions that describe the same thing into one fact "
        "and cite all their ids.\n"
        "3. When actions clash (two characters in different places at once, incompatible "
        "outcomes), decide which version happened, record the decision and the reason, and "
        "discard or adapt the other. If you cannot decide, keep neither and open a thread.\n"
        "4. A character's own plans about others are not facts about those others: if Marta "
        "intends to confront Ion, the fact is what Marta did, and Ion's reaction is a fact only "
        "if Ion's own actions support it.\n"
        "5. Specific details a character invents (a name, an amount, an object) may enter the "
        "canon if they are plausible and do not contradict anything; once in, they are true for "
        "everyone. Be conservative with details that would close options for future stories.\n"
        "6. Knowledge: whoever does something knows it; whoever is present (with_characters) "
        "knows what they saw and heard; whoever is told a fact learns it that day. Rumours "
        "spread only if an action supports it. Nobody learns anything before it happens.\n"
        "7. The everyday counts. A small, local action can be as important as a dramatic one: "
        "do not discard it for being minor.\n"
        f"8. At most {max_facts} new facts per round. Prefer facts that change something "
        "between people or open a story.\n"
        "9. Close the open threads that this round answers or ends, saying how. Open new "
        f"ones only for questions, promises or mysteries a reader would want answered later: "
        f"at most {max_threads} per round, the ones with the most story in them.\n"
        f"10. Write every text field in {language_name(story_language)}.\n\n"
        + output_instructions(RoundResolution)
    )
