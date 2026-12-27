---
name: google-maps-list-standardizer-editor
description: Use when someone wants to clean up, rename, unify, translate, deduplicate or merge many saved lists in Google Maps (web), fix list names that are too long, cryptic abbreviations, country-code prefixes, missing descriptions or random emoji, or asks for a naming standard for Google Maps lists. Works by driving the user's own logged-in browser tab.
---

# Google Maps list standardizer & editor

## Overview
Google has no API for saved lists, so every change goes through the web UI, one list at a time.
The core principle is **snapshot first, decide offline, change in small logged batches**.
Nothing is renamed or deleted in Maps until the user has approved a written plan.

## When NOT to use
- Fewer than ~10 lists. Edit them by hand.
- Exporting places only. Use Google Takeout.
- Lists of another account, or any scraping beyond the user's own lists.

## The standard (defaults; all configurable in `config.json`)
| Element | Rule |
|---|---|
| Name | `[Place] [type in language 1] \| [Place] [Type in language 2]`, e.g. `Lizbona atrakcje \| Lisbon To See` |
| Length | **40 characters max** (the input's maxlength). Emoji count as 2. |
| Too long | Keep the type whole and shorten in this order. First drop the spaces around the bar (`Siemiatycze atrakcje\|Siemiatycze To See`), but only when the spaced version is over 40. Then shorten the place on both sides in normal case with a dot (`Siemia.`). Never invent new ALL-CAPS codes. Existing airport codes (WAW, KRK) may stay. |
| Food | One generic type for every food list ("jedzenie \| Food"). It fits restaurants, bars and street food alike. |
| Prefixes | No country codes (`US_`, `CY_`), no `_`, no hashtags, no emoji in the name |
| Icon | The list's emoji icon carries the type: one type = one emoji, kept in a legend |
| Description | ≤ 400 chars, both languages with markers (`PL: … EN: …`), no phone numbers or links |
| Same type | Spelled the same everywhere: every café list is "kawiarnie \| Cafés" |

## Procedure
1. **Snapshot everything.** Open Saved → Lists and scroll the panel to the bottom until no new labels appear. Store all names before opening anything (`scripts/maps_snippets.js` §1).
2. **Read each list by name**, never by position: the panel re-orders after every open. From the open list read the id (URL `!2s…!3e`), title, description and icon (§2). Return with the panel's Back button (§3).
3. **Save the snapshot** as `lists.json` and make a dated copy. This copy is the backup of every old name, description and icon.
4. **Propose** a new name, icon and description per list (`proposed`). Decode abbreviations: look them up, propose the full place, and check whether a list for that place already exists.
5. **Check with code**:
   - `python scripts/gmls.py audit` gives exit code 1 when problems remain;
   - `similar` finds duplicates hidden by typos, abbreviations, codes or language;
   - `export --csv` writes a review sheet.
6. **The user decides** in the `decision` column: yes, no, or their own name. Load it with `decisions`. Ask before touching shared lists.
7. **Execute** `plan` in batches of 20:
   - deletions and merges first, then names, then descriptions, then icons;
   - start with 3 trial lists;
   - log every change with `gmls.py log`;
   - re-read the list after each change.
   Rename, description and icon: edit them in the open list's edit view, save, re-read with §2 and compare.
   Delete: §5, only after the places are saved to a file. After a page reload, resume from `lists.json` (§6).
8. **Every time a list is touched**, check its name, description and icon against the standard.

## Duplicates
- **0 places:** delete.
- **Both have places:** copy all place names of the smaller list to a file, delete it, then add the places to the bigger one. Use the bigger list's own "Add place" search (§4). Read the bigger list back and re-add anything missing one by one: batch adds silently drop items.
- **Same place, different trips or years:** these are not duplicates. Ask.

## Common mistakes
| Mistake | Fix |
|---|---|
| `history.back()` to leave a list | Reloads the page and kills running scripts; use the panel's Back button |
| Indexing lists by position | Order changes after each open; match by name, verify `document.title` |
| Trusting counts on overview buttons | Read counts on the opened list |
| One JS call doing everything | Calls time out (~45 s); run a loop in the page and poll it, export in ≤ 900-char chunks |
| Clicking "New list" to test | It immediately creates an empty list; delete it |
| "Save" on a place opened from a list | Shows only system lists; add from the target list instead |
| Renaming before the full read | You cannot detect duplicates you have not seen |
| Deleting without a file copy | No undo in Maps; write the places to a file first |
| Letting a "general" list be "Places" | Pick one generic type ("To See") and give it one icon |
| Finding the title to edit by its text | Names with `&` or short words match other elements; click the title by position (§7) |
| Emoji not found in the icon picker | Some codes carry a variation suffix: try `emoji_u1f6cf` and `emoji_u1f6cf_fe0f` |
| Trusting the "Private" label right after a rename | It is a display glitch; reload and read the sharing state again |
| Looking for unreviewed places in Google Photos | Many photos have no location and Photos recognises towns, not venues; compare Contributions → Photos with Contributions → Reviews instead (§8) |

## Red flags: stop and ask
- About to delete a list whose places were not written to a file.
- A name or description of a **shared** list changes without explicit approval.
- The UI does not match the selectors. Google changed it, so re-inspect instead of guessing.
