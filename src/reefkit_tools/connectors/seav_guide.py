"""What an assistant needs to know to drive SeaV well: the instructions the server gives at the start, three guides
(MCP resources) and three ready-made requests (MCP prompts). Nothing here is logic: SeaV itself applies the same rules
(trust levels, confirmations, never inventing), so a client that ignores this text is still held by the application.
Shown only when the SeaV tools are exposed."""

from __future__ import annotations

INSTRUCTIONS = (
    "SeaV (the user's CV maker): the user feeds their career in once (the library); after that one job offer is enough. "
    "To make a CV: read seav_status once (revision, preferences, capabilities), then seav_generate generate with the "
    "offer (seav_generate plan first only if the user wants to see the choices). Never invent an experience, diploma, "
    "skill, date or figure that neither the user nor a document they gave says: what you deduced or are unsure of "
    "stays « à confirmer » and you say so. What comes from the user's own CV or documents is usable at once: do not "
    "ask them to validate it a second time. Follow the user's preferences (seav_status preferences) and their "
    "instructions; a free instruction never overrides a permission, a security rule or a folder restriction. A CV for "
    "an application is a new unique CV: the profile and the reference CVs are never changed to fit an offer (word a "
    "text differently for one CV with seav_document reword). Never send an application. Tell the user honestly what "
    "the CV lacks (missing_skills), what stays à confirmer and, without a print engine, that the layout is not "
    "measured. Spare calls: seav_search index (compact rows, stable ids) instead of listing everything, "
    "compact=true, since_revision to read only what changed, one seav_generate call instead of many small ones. "
    "More: the resources seav://guide/*."
)

RESOURCES: dict[str, tuple[str, str]] = {
    "seav://guide/generate-cv": (
        "Make the best CV for a job offer",
        """# Make the best CV for a job offer

1. `seav_status` (action get): note `revision`, `capabilities` (pdf_render false = the layout cannot be measured)
   and `preferences` (strategy, pages, target fill, theme, validation mode, free instruction). Follow them.
2. If the library looks empty, ask the user for their CV and import it (resource `seav://guide/confidence`).
3. `seav_generate` action `generate` with `offer` (the text of the offer only, not the user's request) and `job_title`
   (the job's title, read it in the offer: without it the CV has no title and the status asks for one). Optional: `theme`
   (the user's own wins), `strategy`, `max_pages`, `target_fill`, `formats`. It plans, creates a NEW unique CV, selects,
   sets the hook, measures the print and fills or reduces the page, in one call.
   - `seav_generate` action `plan` shows the same choices without writing (`explain: true` says why).
4. Read the answer: `status` (ready | ready_unmeasured | needs_attention), `layout` {pages, fill, font_pt,
   measurement_status}, `issues`, `missing_skills`, `to_confirm_shown`, `recommendations`.
   - `ready_unmeasured`: the CV exists but the page was not measured (no print engine): say so, never say it fits.
   - `needs_attention`: read `issues`; fix with `seav_document` diagnose / improve (apply=false first).
5. Tell the user: what the CV highlights, which skills the offer asks that the library does not have
   (`missing_skills`; adjacent skills are named as transferable, never presented as owned), what stays à confirmer.
6. When the user agrees: `seav_validate` action final, then `seav_export` pdf. Never send the application yourself.

The profile and the reference CVs stay as they are: only the new unique CV is made for the offer.
""",
    ),
    "seav://guide/confidence": (
        "Trust levels, validation modes, imports and confirmations",
        """# Trust levels and confirmations

Every library item has a trust: `utilisateur` (the user said or confirmed it), `cv_fourni` (their own CV), `document`
(a document they gave), `dit_a_l_ia` (said to you), `reformulation` (a rewording of a known fact), `deduit`,
`incertain`. The validation mode (`seav_status` preferences, `autonomy.validation`) says which are usable at once:
- `automatic` (default): utilisateur, cv_fourni, document, dit_a_l_ia, reformulation.
- `assisted`: utilisateur, cv_fourni, dit_a_l_ia. `strict`: nothing, the user confirms everything.
What you deduced, what you are unsure of and what the engine doubts (an experience without a period) always waits.

- Import the user's own CV with `seav_import` (preview, then apply): the answer gives `usable_now`, `to_review`,
  `conflicts` and a `lot`. Put in `uncertain` what you doubt. Never add what the document does not say.
  A value that contradicts the library is kept beside it: `seav_items` resolve (`keep` existing | imported).
- To confirm many at once: `seav_items` confirm with a group (`source`, `lot`, `origin`, `kinds`, `trust`): without
  `confirm: true` it shows the group; the answer's `lot` is undone with `seav_items` undo.
- Items left à confirmer by older imports: `seav_search` review, then `seav_items` reassess with the user's original
  documents (`sources`): only what they say word for word becomes usable. Without documents nothing is verified.
- Items the user gave you to add: `seav_items` add with `user_confirmed: true`, else they wait.
""",
    ),
    "seav://guide/saving-calls": (
        "Spare calls and tokens",
        """# Spare calls and tokens

- One `seav_generate` call replaces select/create/set/optimize rounds. Prefer it to hand-made composition.
- Read the library with `seav_search` action `index` (rows `[id, label, flags]`, `depth: 1` adds children); keep the
  `revision` and ask again with `since_revision` to receive only `added | removed | changed` (or `unchanged`).
- Every action takes `compact: true`: ids and short labels only; ask without it for the full text of one item.
- Fetch details by id (`seav_search` get with `ids` and `fields`) rather than listing a whole kind.
- `seav_document` diagnose with `detail: ids` and `only_issues` for several CVs at once; `improve` with `apply: false`
  first (a report on a copy).
- Several writes of one CV go in one `seav_document` compose call (all or nothing).
""",
    ),
}

PROMPTS: dict[str, tuple[str, str, tuple[tuple[str, str, bool], ...], str]] = {
    "seav_generate_cv": (
        "Make a CV for a job offer",
        "Generate the best honest CV for a job offer from what SeaV already knows about the user.",
        (
            ("offer", "The text of the job offer", True),
            ("theme", "The theme to use (default: the user's preferred one)", False),
        ),
        "Here is a job offer. Make me the best possible CV for it with the information SeaV already has about me"
        "{theme_part}. Follow the resource seav://guide/generate-cv: read seav_status (preferences and capabilities), "
        "make the CV with one seav_generate call, then tell me what it highlights, which skills of the offer I do not "
        "have (missing_skills), what stays to confirm and, if the page could not be measured, that it was not. Never "
        "invent anything and never send an application.\n\nOffer:\n{offer}",
    ),
    "seav_import_my_cv": (
        "Import my CV into SeaV",
        "Read the user's own CV and put it in the library with the right trust, without a second validation.",
        (("source", "The CV: its text, or a file inside an allowed folder", True),),
        "Import my CV into SeaV (resource seav://guide/confidence). Read it, give seav_import preview then apply the "
        "data exactly as the document says it, put in `uncertain` what you doubt, and add nothing the document does "
        "not say. Then tell me in one sentence how many pieces of information were imported, how many are usable "
        "at once and how many need me to check (and why).\n\nCV or file:\n{source}",
    ),
    "seav_review_pending": (
        "Settle what still waits for confirmation",
        "Re-read what older imports left to confirm and ask the user only about what really needs them.",
        (),
        "Look at what still waits for my confirmation in SeaV (seav_search review). If I have the original documents, "
        "ask me for them and use seav_items reassess; confirm a whole group only with my agreement, say what you "
        "confirmed and how to undo it, and ask me only about the items that no source supports.",
    ),
}


def prompt_text(name: str, arguments: dict[str, str] | None) -> str:
    """The message of a prompt, its arguments filled in; a missing required argument is an error."""
    given = arguments or {}
    _title, _description, declared, template = PROMPTS[name]
    missing = [arg for arg, _doc, required in declared if required and not given.get(arg)]
    if missing:
        raise ValueError(f"{name} needs {', '.join(missing)}")
    values = {arg: given.get(arg, "") for arg, _doc, _required in declared}
    values["theme_part"] = f" (theme: {values['theme']})" if values.get("theme") else ""
    return template.format(**values)
