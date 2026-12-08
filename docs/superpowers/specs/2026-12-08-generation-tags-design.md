# Generation pseudo-tags design

**Intent:** filter games by console generation, and see it on the public and local site pages, without anyone tagging games.

**Design:** every game in a system whose `systems.json` entry has `generation` N (1-9) acts as if it carried the tag `gen-N`, "Generation N", with the keycap emoji for N. Nothing is written to `tags.json`. Systems with no `generation` (arcade, computers, engines, fantasy consoles, ports) get none (user's choice, no era guessing).

- `tags.py` adds read-only views: `generation_tags()`, `view_tags()` (stored tags plus generation tags), `view_tags_of(key)`. `games_with`, `defs_of` and `emoji_of` include them, so the list tag column, the tag filter and Surprise's `surprise_tags` see them.
- Writers and editors (`all_tags`, `tags_of`, tag editor, `t`, `T`, suggest, exo tags, kids) stay stored-only, so generation tags can't be edited, deleted, merged or written. A stored tag with the same id loses to the virtual one.
- The tag filter (`tagui.TagFilter`) and both site pages (`collections_page`, `games_page`) use the views. "No tags at all" still means no stored tag. Pages list only generation tags a shown game carries.

**Non-goals:** generations for systems without one; storing the tags; editing them.

**Approaches considered:** virtual tags in `tags.py` (chosen: every filter and page gets them); a separate generation filter (new UI in every list and page); writing real tags to `tags.json` (stale, machine-merge churn).
