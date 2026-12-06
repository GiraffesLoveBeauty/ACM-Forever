export const WIKI_PANEL_MIN = 160;
export const WIKI_PANEL_MAX = 480;
const storageKey = 'acm-wiki-panels-v1';

export function loadWikiPanels() {
  let saved;
  try {
    saved = JSON.parse(localStorage.getItem(storageKey));
  } catch {
    // Appearance preferences are optional when storage is unavailable.
  }
  return Object.fromEntries(
    ['left', 'right'].map((side) => {
      const panel = saved?.[side];
      return [
        side,
        {
          width: Number.isFinite(panel?.width)
            ? Math.round(Math.min(WIKI_PANEL_MAX, Math.max(WIKI_PANEL_MIN, panel.width)))
            : 220,
          collapsed: panel?.collapsed === true,
        },
      ];
    }),
  );
}

export function saveWikiPanels(panels) {
  try {
    localStorage.setItem(storageKey, JSON.stringify(panels));
  } catch {
    // Resizing and toggling still work without persistent storage.
  }
}
