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

// Length check for a proposed name, measured like the input does (UTF-16 units: an emoji counts as 2):
//   name.length <= 40
