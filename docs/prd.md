# Product requirements: literary mode

Version 1.0 · 26 November 2026 · Fran Barbero and Claude

## Summary

Aftermath Studio turns a premise into a writers' room. From a few lines, the tool helps build a universe with its bible and cast, simulates how that universe evolves week by week, and produces one short story of about three minutes per week about one of its characters.

The problem it solves is continuity. Writing standalone stories is easy. Sustaining a series of dozens of episodes, with characters who cross paths, remember what happened to them and only know what they have seen, is hard. Today that lives in the author's head or in scattered notes.

The format reference is *Welcome to Night Vale*: a place with its own rules, a recurring cast, episodes that stand alone but reward people who follow along. Unlike Night Vale there is no fixed host; each universe chooses its narrative format.

## Working principles

Aftermath Studio is a four-handed tool: the author and Claude design the universe and the series in conversation, Claude operates the tool, and a cheaper model does the heavy lifting. These principles override any user story.

1. **Real co-authorship.** The author does not design the universe and have Claude write it up. Both design it. The author brings ideas, feelings and direction; Claude shapes them, proposes its own ideas and corrects.
2. **Explicit disagreement.** If Claude believes an idea breaks the world, weakens the series or could be done better, it says so with arguments and an alternative. The goal is the best possible series, not agreement.
3. **Claude also has a final word.** Claude can block anything that contradicts a locked rule or published canon; it is unblocked only by an explicit amendment. Matters of taste without agreement are settled by writing both versions and comparing them, or by convening the editorial council.
4. **Disagreements are written down.** Each one is stored with both positions, their arguments and how it was resolved, so Claude's judgement persists across sessions.
5. **Claude operates, the interface is for reading.** All work happens in conversation with Claude over MCP. The interface is for consulting and reading typeset documents, not Markdown, and it tells Claude what the author is looking at.
6. **Each model does its job.** The agent model runs characters, referee and continuity checks. Claude orchestrates, decides with the author and writes the final prose of every episode.
7. **Two phases.** Phase 1 designs the universe until the **Universe v1.0** milestone freezes its core. Phase 2 makes episodes: the canon grows every week, and the bible only changes through amendments both authors approve.
8. **Shared, visible authorship.** Series made this way are credited to both the author and Claude, and the audience knows how they are made.

## Goals

The v1 goal is that one author can release one episode a week with full continuity, spending less than two hours per episode in the tool.

**Goals**

- Build a usable universe (bible, cast, relationships) from a premise of a few lines.
- Simulate the world over time so episodes come from events, not isolated ideas.
- Write episodes of 400 to 450 words in the universe's voice, reviewed before publishing.
- Keep continuity: nothing published contradicts itself, and every character only knows what they lived or were told.
- Produce every episode: audio with the universe's voices and video with programmatic graphics.
- Serve as a public showcase of the engine.

**Non-goals for v1**

- Novels or long-form text.
- Several authors working on one universe at the same time.
- Final editing, music and upload of the video; these stay manual.
- The strategic foresight mode the project started with. It may return later on the same engine.

**Success metrics** (proposed)

| Metric | v1 target |
| --- | --- |
| Episodes ready before the first one is published | 8 |
| Canon contradictions found after publishing | 0 |
| Author time per episode in the tool | under 2 h |
| Model cost per episode, including its share of simulation | under US$1 |
| Episodes the author approves on the first draft | more than half |

## Concepts

| Concept | What it is |
| --- | --- |
| Universe | The premise and everything that hangs from it |
| Bible | World rules that do not change: physics, places, tone, limits |
| Core | The part of the bible every agent always receives (about 3,000 words at most) |
| Cast | Characters with traits, incentives, secrets and voice |
| Relationships | Who knows whom and what lies between them |
| Canon | What is already true in the universe, with an in-world date |
| Knowledge | Which part of the canon each character knows, and since when |
| Arc | About four in-world weeks, simulated in rounds |
| Event | A canon fact that can give rise to an episode |
| Episode | A 400 to 450 word story about one character and one event |
| Schedule | The list of episodes with their status and planned week |

## Flow

The canon sits in the middle. The simulation feeds it, episodes come out of it, and approved episodes go back into it.

1. **Premise → bible → cast → arc.** Done once per universe in phase 1, then the arcs repeat.
2. **Arc → canon.** Characters act, the referee accepts or rejects what happens, and accepted events become canon.
3. **Canon → candidates → episode → review → production.** Repeated every week in phase 2. Approved episodes write their new facts back into the canon.

## User stories

There are 46 stories in ten epics, split between the two phases and a cross-cutting block. The actor is always the author, acting as showrunner. Priority uses *Must*, *Should* and *Could*.

### Phase 1 · Designing the universe

Phase 1 ends when both authors approve Universe v1.0. It works like composing by feel in Four Hands Studio: the author brings ideas and feelings, Claude gives them form, proposes and disagrees, and the engine tests the result. There is no session limit. Claude flags when the work loops back on settled decisions or polishes details that can wait for phase 2. Before closing v1.0, Claude writes a test episode, never published, to check that the world produces stories.

#### E1 · Co-design

| ID | As showrunner I want to… | Acceptance criteria | Priority | Status |
| --- | --- | --- | --- | --- |
| US-33 | Give Claude loose ideas, feelings or references and get a world draft back, so I do not have to think about format | Accepts unordered and spoken input · the draft separates what I said, what Claude added and open questions · Claude's additions are marked as its own | Must | Accepted |
| US-34 | Have Claude propose its own ideas and disagree with mine, with arguments, so the world ends up better than my first idea | Every disagreement names what breaks or weakens and offers an alternative · Claude never silently accepts an idea that conflicts with a rule · every design session includes at least one original proposal from Claude | Must | Accepted |
| US-35 | Keep a record of disagreements, so Claude's judgement is not lost between sessions | Each entry stores the topic, both positions with arguments and the resolution (agreement, A/B versions, editorial council or author's decision) · Claude reads it at the start of every session | Must | Accepted |
| US-36 | Run a short trial simulation before closing the universe, to see whether its rules produce stories or break | One or two rounds with the provisional cast · Claude summarises which tensions appeared and which rules were strained · nothing from the trial enters the canon | Must | Accepted |
| US-37 | Close Universe v1.0, to move to episodes on a stable base | Checklist: locked rules, initial cast, relationships, narrative format, voices, voice guide and visual kit · test episode written and read · both authors approve · the bible is versioned and frozen | Must | Accepted |
| US-38 | Propose an amendment to the bible during phase 2, so the world can grow without breaking | Shows which episodes and canon facts it affects · requires both authors' agreement · creates a new bible version with the amendment recorded | Must | Accepted |

#### E2 · Universe and bible

| ID | As showrunner I want to… | Acceptance criteria | Priority | Status |
| --- | --- | --- | --- | --- |
| US-01 | Write a premise of a few lines and get a proposed bible, so I do not start from scratch | Proposes world rules, places, tone and limits · every element can be edited or removed · nothing enters the bible until I approve it | Must | Accepted |
| US-02 | Mark which rules are fixed core and which stay open, so the simulation never touches the essentials | Every rule has a lock · no agent or episode may contradict a locked rule · changing a locked rule asks for confirmation and shows which episodes it affects | Must | Accepted |
| US-03 | Import an existing scenario as a universe | — | Could | Dropped |
| US-04 | Attach a voice guide to the universe, so every episode sounds like the same series | A default style guide plus the universe's own notes (register, banned words, tone) · the writer and the reviewer always receive it | Must | Accepted |

Decided: a single place or several locations is chosen per universe. The core of the bible has a maximum of about 3,000 words, to be reviewed after the first tests. It holds the locked rules, the tone, places in summary and one line per character; details live in separate documents fetched by tool.

#### E3 · Cast and relationships

| ID | As showrunner I want to… | Acceptance criteria | Priority | Status |
| --- | --- | --- | --- | --- |
| US-05 | Get a proposed cast from the bible, to populate the world quickly | Each character has a name, occupation, place, desire, fear, a secret and a voice sample · I choose how many · I accept, edit or drop them one by one | Must | Accepted |
| US-06 | Define relationships between characters and see them as a graph, to know where the stories are | Every relationship has a type, a past and a current tension · the graph shows who connects to whom · isolated characters are flagged | Must | Accepted |
| US-07 | Add a character mid-season, to open new storylines | Enters with an arrival date · knows nothing earlier except what I assign · the system suggests who to connect them to | Should | Accepted |
| US-08 | See a living profile for every character, to write without rereading the whole series | Shows episodes they appear in, what they know and since when, how their relationships changed and their open threads | Must | Accepted |

Decided: cast size and whether characters can die or disappear are decided per universe. The tool supports a *retired* status that keeps the profile and its history.

### Phase 2 · Episodes

Phase 2 starts with Universe v1.0 and repeats every week: the world moves on, the authors pick the episode together, Claude writes it, it goes through review and back into the canon.

#### E4 · Simulation by arcs

| ID | As showrunner I want to… | Acceptance criteria | Priority | Status |
| --- | --- | --- | --- | --- |
| US-09 | Run the world in rounds, so it moves on its own and produces events | Each round covers a period I set (one week by default) · every character acts on its incentives and what it knows · the referee accepts or rejects what happens and stores it as canon | Must | Accepted |
| US-10 | Inject an event before a round, to steer the series without writing everything | I write the event in one sentence and choose who learns about it · the next round reacts to it · it is marked as an author event | Must | Accepted |
| US-11 | Read a summary of each round when it ends, to understand what happened and why | What each character did, what the referee accepted or rejected and why · typeset for reading · a simple progress indicator while it runs · a live streaming view is a later improvement, meant for demos | Must | Accepted |
| US-12 | Run two versions of a round and keep one, to choose the better path | Run the round twice from the same point · compare side by side · only the chosen one enters the canon; the other is kept as a branch | Could | Accepted |
| US-13 | Pause and resume, to work in short sessions | State is saved after every step · after a failure it resumes from the last valid step without repeating paid calls | Must | Accepted |

Decided: the world is simulated in arcs of about four in-world weeks. Each arc yields its episodes; once they are in the canon, the next arc is simulated. Each round includes the arc's active characters and anyone affected by an event. The rest stay in the background and get a short off-screen update every few rounds.

#### E5 · Writers' room

| ID | As showrunner I want to… | Acceptance criteria | Priority | Status |
| --- | --- | --- | --- | --- |
| US-14 | Get episode candidates from the canon, to choose the week's story | Each candidate is character + event + a one-line hook · ranked by dramatic strength and by how long since the character last appeared · I can ask for more or propose my own | Must | Accepted |
| US-15 | Write the chosen episode, to have a draft in minutes | Claude writes the final text from the simulation material · 400 to 450 words · uses the universe's voice guide · the character only uses what they know at that date · understandable without earlier episodes | Must | Accepted |
| US-16 | Have every draft read cold by a model that has not seen our conversation, to know how it lands with the audience | The reader gets only the episode and, if needed, the "previously" line · reports whether it is clear, whether it hooks, and where it loses the reader · the author still approves · the editorial council is convened only on demand | Must | Accepted |
| US-17 | See each episode's version history and compare versions, to know what changed and go back | Every change creates a version with its reason · compare two versions side by side with differences marked · restore any version · direct editing in the interface is a later improvement (Could) | Must | Accepted |
| US-18 | Interview a character before writing, to find the story inside them | Talk to the character with their memory and knowledge at that date · the interview is not canon unless I mark an answer as fact | Must | Accepted |

Decided: who narrates is set by each universe's narrative format (see E10). Claude writes the final text.

#### E6 · Continuity and canon

| ID | As showrunner I want to… | Acceptance criteria | Priority | Status |
| --- | --- | --- | --- | --- |
| US-19 | Run a continuity check on every episode before approving it, so the series never contradicts itself | Detects conflicts with the bible and the canon · detects when a character knows something they should not · every warning cites the conflicting fact or episode | Must | Accepted |
| US-20 | Have an approved episode's content enter the canon, so the other characters inherit it | Extracts the new facts and shows them before saving · updates who knows what · the next simulation round takes them into account | Must | Accepted |
| US-21 | See a list of open threads, so no mystery is forgotten | Collects questions, promises and seeds planted in episodes · shows how long they have been open · I can close or abandon them | Must | Accepted |
| US-22 | Ask the canon in plain language, to settle quick doubts | Answers "who knows that…?" or "when did… happen?" citing the fact or episode · if it is not in the canon, it says so instead of inventing | Must | Accepted |

Decided: what to do with a continuity error that is already published (fix the canon or turn it into a mystery of the universe) is decided per universe in phase 1.

#### E7 · Production and schedule

| ID | As showrunner I want to… | Acceptance criteria | Priority | Status |
| --- | --- | --- | --- | --- |
| US-23 | A plain text ready for narration | Merged into US-44 | — | Dropped |
| US-24 | Have Claude generate the episode video with programmatic graphics, to get the final piece without an external generator | Starts from a neutral visual script: each shot with its duration, what is seen and which line it accompanies · illustrative, non-realistic scenes built from the universe's visual kit · synced to the final audio · an optional adapter translates the script for other generators | Must | Accepted |
| US-25 | Design the universe's visual style and kit in phase 1, so every episode is recognisably the same series | Output style chosen per universe (programmatic graphics by default) · palette, typography and motion · reusable components for places, objects and characters · sample scenes approved by both · part of Universe v1.0 | Must | Accepted |
| US-26 | See a weekly schedule, to know what comes out each week and what is missing | List of episodes with status: idea, written, approved, produced, published · planned publishing week · warning when fewer than four episodes are in reserve | Should | Accepted |
| US-27 | Generate the publishing sheet, to upload without rewriting | Title, description, shared authorship credits and a one-line "previously" if the episode depends on another · links to related episodes | Must | Accepted |

Decided: outside the tool in v1 remain final editing, music and upload.

### Cross-cutting

These serve both phases: the engine Claude works on and the way author and Claude share the desk.

#### E8 · Engine, models and cost

| ID | As showrunner I want to… | Acceptance criteria | Priority | Status |
| --- | --- | --- | --- | --- |
| US-28 | Choose the model for each role, to spend little where it is enough and more where it shows | Roles: characters, referee, continuity and cold reader · any OpenAI-compatible provider (DeepSeek, OpenRouter, Ollama, LM Studio) · keys are read on my machine and never shown | Must | Accepted |
| US-29 | Know the real cost of every round and episode and have a safety cap, so a loop cannot burn money | Cost computed from each call's usage (cache-hit, cache-miss and output tokens) and the current rate, peak or off-peak · account balance checked before and after to reconcile · includes ElevenLabs · shown in round and episode summaries · a per-operation cap stops and warns | Must | Accepted |
| US-30 | Enable web search for agents | Dropped for v1: when something real needs research, Claude does it in conversation and records it in the bible for every agent | Should | Dropped |
| US-31 | Have Claude operate the whole tool over MCP, to always work in conversation | Claude can run rounds, ask for candidates, write and review episodes and query the canon · same result as from the interface | Must | Accepted |
| US-32 | Replay an already simulated arc without spending, for risk-free demos | Reads the event log and replays at the chosen speed · makes no model calls | Could | Accepted |

Decided: the interface is a local web page served by the tool and opened in a browser, including the browser built into the Claude desktop app; it can be packaged as an app later. This repository is built around the literary mode.

#### E9 · Four-handed work

| ID | As showrunner I want to… | Acceptance criteria | Priority | Status |
| --- | --- | --- | --- | --- |
| US-39 | Have Claude know what I have open in the interface, to talk about it without explaining | Claude can read the current view, document and selection · "this character" or "this rule" resolve without ambiguity | Must | Accepted |
| US-40 | Have Claude point on screen at what it proposes to change, to see the change in place | Claude opens the document and highlights the passage · can leave annotations that disappear when resolved · proposed changes show as suggestions until accepted | Must | Accepted |
| US-41 | Read the bible, profiles and episodes typeset, to consult them comfortably while we talk | Reading typography, no Markdown symbols · index and links between documents (a character links to their profile) · Markdown remains underneath for the models | Must | Accepted |
| US-42 | Resume a session knowing where we left off, because Claude does not remember between conversations | On start, Claude reads a summary of the last session: decisions, open disagreements and pending items · on close, it updates it · I can see it in the interface too | Must | Accepted |

Decided: the shared-attention tools from Four Hands Studio are adapted to documents and keep their names: `get_user_context` (view, document and selection), `point_to` (open and highlight), `annotate` (margin notes) and `begin_intervention` / `end_intervention` (Claude marks that it is editing).

#### E10 · Voices with ElevenLabs

Voices span both phases: they are designed with the cast in phase 1 and used in every episode in phase 2. Design happens in conversation through the ElevenLabs MCP connector; production goes through its API from the engine, so the audio lands in the episode folder.

| ID | As showrunner I want to… | Acceptance criteria | Priority | Status |
| --- | --- | --- | --- | --- |
| US-43 | Design each character's voice and the narrator's from their profile, so they sound as we imagine them | Claude writes the voice description from the profile · ElevenLabs returns several samples and we choose one · the chosen voice is stored in the profile with its ID and a sample | Must | Accepted |
| US-44 | Generate the episode's final audio with the assigned voices, so I do not do it by hand every week | The text is marked by speaker (narrator and characters) with delivery directions · generated in chunks and stitched into one file · the audio is stored in the episode folder · also exports a plain-text script with numbers and symbols spelled out, in case it is narrated by hand | Must | Accepted |
| US-45 | Regenerate a single line or chunk of audio, to fix it without redoing the episode | Select the chunk · regenerate it with the same voice and settings · re-stitch the final file | Must | Accepted |
| US-46 | See the ElevenLabs credit cost per episode, to manage the plan | Estimate before generating · actual usage after · warning if the plan will not cover the month | Must | Accepted |

Decided: the narrative format (a single narrator, the character themselves, or a narrator with voiced dialogue) is chosen per universe in phase 1 and is part of Universe v1.0. The tool supports all three, with per-episode exceptions when both authors agree. Whether voices are reused across universes is decided when the second universe is designed.

## Non-functional requirements

- **Native on Windows.** Runs on the author's machine without WSL or Linux-only dependencies.
- **Provider-agnostic.** Base URL, key and model per role; nothing tied to one vendor.
- **Event log.** Every step is recorded, for auditing, resuming and replay (US-13, US-32).
- **Validated outputs.** Every response is validated against its schema; on failure, one retry, then it is flagged and the work continues.
- **Privacy.** Keys live on the author's machine and never leave it. Tests against external models use fictional content only.
- **Cache-friendly context.** Every call starts with a fixed prefix (bible core and character profile) to benefit from the provider's context cache; variable content goes last and the rest of the canon is fetched by tool. Large batches prefer off-peak hours.

## Out of scope for v1

- Final editing, music and upload of the video.
- Several authors working on one universe at the same time.
- Long formats: novels, TV scripts.
- Selling the tool to other writers. It first has to work for one series.
