// Google Maps web (maps.google.com) — snippets for an agent that runs JavaScript in the user's logged-in tab.
// Tested Dec 2026 on the Polish and English UI. Google changes the UI without notice: verify selectors first.
// Limits seen with browser-automation tools: ~45 s per call, ~1000 chars per returned string.
// Pattern: start a background loop in the page (window.__gmls), then poll it with short calls.

// 1. OVERVIEW: open "Saved" → "Lists", then scroll the panel to the very bottom and collect every list label.
//    Read ALL names first; open lists one by one only afterwards (the panel re-orders after every open).
window.__gmls = { names: [], done: false };
(async () => {
  const panel = [...document.querySelectorAll('div[role="main"], div[tabindex="-1"]')]
    .find(el => el.scrollHeight > el.clientHeight + 200);
  let last = -1, still = 0;
  while (still < 4) {                       // stop after 4 scrolls with no new labels
    panel.scrollTop = panel.scrollHeight;
    await new Promise(r => setTimeout(r, 1500));
    const labels = [...document.querySelectorAll('button[aria-label]')]
      .map(b => b.getAttribute('aria-label')).filter(Boolean);
    window.__gmls.names = [...new Set(labels)];
    still = window.__gmls.names.length === last ? still + 1 : 0;
    last = window.__gmls.names.length;
  }
  window.__gmls.done = true;
})();
// poll: JSON.stringify({n: window.__gmls.names.length, done: window.__gmls.done})
// export in chunks (strings are capped): window.__gmls.names.slice(0, 40)

// 2. OPEN ONE LIST BY NAME and read it. Use the page's own data, not the overview button text
//    (counts on overview buttons can belong to a neighbouring list while the panel is re-rendering).
function readOpenList() {
  const m = location.href.match(/!2s([^!]+)!3e/);                     // list id
  const desc = document.querySelector('textarea[aria-label="Opis listy"], textarea[aria-label="List description"]');
  const img = [...document.querySelectorAll('img[src*="notoemoji"]')][0];
  const hex = img && (img.src.match(/notoemoji\/[^/]+\/([0-9a-f_]+)\//) || [])[1];
  const icon = hex ? String.fromCodePoint(...hex.split('_').map(h => parseInt(h, 16))) : '';
  return { id: m && m[1], title: document.title, description: desc ? desc.value : null, icon };
}

// 3. BACK TO THE OVERVIEW: click the panel's back button. NEVER history.back() — it reloads the page and
//    kills any running loop. The overview is detected by the "New list" button.
function backToOverview() {
  const b = [...document.querySelectorAll('button[aria-label="Wstecz"], button[aria-label="Back"]')]
    .find(x => x.getBoundingClientRect().top < 60);
  if (b) b.click();
  return !!b;
}
function onOverview() {
  return [...document.querySelectorAll('button')].some(b => /(Nowa lista|New list)$/.test(b.textContent.trim()));
}

// 4. ADD A PLACE TO THE OPEN LIST (merging): use the list's own "Add place" search, not "Save" on a place page
//    ("Save" opened from a list shows only system lists). Batches silently lose items: read the list back and
//    re-add what is missing, one by one.
async function addPlace(query) {
  const input = document.querySelector('input[aria-label="Wyszukaj miejsce do dodania"], input[aria-label="Search for a place to add"]');
  if (!input) return 'no add-place input (click "Add place" first)';
  input.focus();
  document.execCommand('selectAll'); document.execCommand('insertText', false, query);
  await new Promise(r => setTimeout(r, 2500));
  const opt = document.querySelector('[role="option"]');
  if (!opt) return 'no suggestion';
  opt.click();
  return 'clicked: ' + opt.textContent.slice(0, 60);
}

// 5. DELETE THE OPEN LIST (only after its places are written to a file and the user approved):
//    list menu (⋮) → "Usuń listę" / "Delete list" → confirm "Usuń" / "Delete". Click by text, not coordinates.
function clickByText(re) {
  const el = [...document.querySelectorAll('[role="menuitem"], button, div[role="button"]')]
    .find(e => re.test(e.textContent.trim()));
  if (el) el.click();
  return !!el;
}
// step 1: open the list's ⋮ menu (aria-label like "More options" / "Więcej opcji"), wait 1 s
// step 2: clickByText(/^(Usuń listę|Delete list)$/), wait 1 s
// step 3: clickByText(/^(Usuń|Delete)$/), then verify you are back on the overview and the name is gone

// 6. RESUME after a reload: window.__gmls is lost on every reload. Keep progress OUTSIDE the page:
//    the snapshot file (lists.json) is the memory — before reading a list, skip names already in it.
//    Overview labels also include non-list buttons: keep only labels that open a page with a list id (§2).

// 7. EDIT NAME, DESCRIPTION AND ICON OF THE OPEN LIST. Open the list directly:
//    https://www.google.com/maps/@52,20,7z/data=!4m3!11m2!2s<LIST_ID>!3e3
//    Coordinates are for a 1488x812 viewport with the side panel open; check with a screenshot first.
async function editList({ name, description, icon }) {
  const w = ms => new Promise(r => setTimeout(r, ms));
  const log = [];
  if (name) {
    document.elementFromPoint(236, 88)?.click();          // title, clicked by position
    await w(800);
    const i = [...document.querySelectorAll('input')].find(e => e.offsetParent && e.maxLength === 40);
    if (!i) return 'no name input';
    i.focus(); i.select(); document.execCommand('insertText', false, name);
    i.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, bubbles: true }));
    await w(2500); log.push('name');
  }
  if (description) {
    const d = document.querySelector('textarea[aria-label="Opis listy"], textarea[aria-label="List description"]');
    d.focus(); d.select(); document.execCommand('insertText', false, description); d.blur();
    await w(2500); log.push('description');
  }
  if (icon) {                                              // hex code points joined by "_", e.g. "1f4f8"
    document.elementFromPoint(108, 96)?.click();           // list icon
    await w(800);
    [...document.querySelectorAll('div,span')]
      .find(e => !e.children.length && /^(Wybierz ikonę|Choose icon)$/.test(e.textContent.trim()) && e.offsetParent)?.click();
    await w(1200);
    const b = document.querySelector(`button[role=option][data-filename="emoji_u${icon}"]`)
           || document.querySelector(`button[role=option][data-filename="emoji_u${icon}_fe0f"]`);
    if (!b) return log.join(',') + ' | icon not found';
    b.scrollIntoView({ block: 'center' }); b.click(); await w(3000); log.push('icon');
  }
  return log.join(',');                                    // then reload and verify with readOpenList()
}

// 8. PLACES WITH YOUR PHOTOS BUT NO REVIEW: Contributions → Photos lists places newest first
//    (each group header has class "fontTitleSmall"); Contributions → Reviews lists reviewed places.
//    Collect names from both with a scrolling loop like §1 and diff them. The photos page loads
//    roughly 90 places per session; continue in portions for older trips.

// Length check for a proposed name, measured like the input does (UTF-16 units: an emoji counts as 2):
//   name.length <= 40
