// Homebox panel for Home Assistant. Lists come from the homebox_ha/subscribe
// feed; one item's details and the device list are fetched when opened.
// No external imports; scanner.js is fetched when first needed.

const TABS = [
  ["overview", "Overview", "mdi:view-dashboard"],
  ["items", "Items", "mdi:package-variant-closed"],
  ["places", "Places", "mdi:map-marker"],
  ["upkeep", "Upkeep", "mdi:wrench-clock"],
  ["devices", "Devices", "mdi:devices"],
];
const PAGE = 60;
// How this screen behaves; kept in the browser, so a wall tablet can differ
const PREFS_KEY = "homebox.prefs";
// What the overview can show, top to bottom
const OVERVIEW = [
  ["search", "Search box"], ["items", "Items"], ["value", "Total value"], ["insured", "Insured value"],
  ["locations", "Locations"], ["sankey", "Chart of items by location"], ["maintenance", "Maintenance due"], ["warranties", "Warranties ending"],
  ["due", "List of maintenance due now"], ["expiring", "List of warranties ending soon"], ["recent", "Recently changed"],
];
const PRICE_PLACES = [["lists", "Item lists"], ["places", "Room and tub totals"], ["details", "Item details"]];
const PREFS = {
  mode: "find", start: "overview", idle: 5, prices: "manage",
  priceIn: PRICE_PLACES.map(([key]) => key), overview: OVERVIEW.map(([key]) => key),
  known: OVERVIEW.map(([key]) => key),
};
const IDLE_CHOICES = [[1, "1 minute"], [5, "5 minutes"], [15, "15 minutes"], [30, "30 minutes"], [0, "Never"]];
const PICKS = 30; // most results shown when choosing an item to link
const STATE_KEY = "homeboxPanel"; // our part of history.state

const KINDS = [["receipt", "Receipt"], ["manual", "Manual"], ["warranty", "Warranty"], ["photo", "Photo"], ["attachment", "Other"]];

const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
  );
const day = (iso) => {
  if (!iso) return "";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
};
const realDate = (value) => (value && value.slice(0, 4) > "1900" ? value.slice(0, 10) : "");
const today = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};

const STYLE = `
:host { display:block; height:100%; overflow:auto; background:var(--primary-background-color);
  color:var(--primary-text-color); font-family:var(--ha-font-family-body, Roboto, sans-serif); }
* { box-sizing:border-box; }
[hidden] { display:none !important; }
header { position:sticky; top:0; z-index:2; background:var(--app-header-background-color, var(--primary-color));
  color:var(--app-header-text-color, #fff); }
.bar { display:flex; align-items:center; gap:8px; min-height:56px; padding:0 12px; }
.bar h1 { font-size:20px; font-weight:500; margin:0; flex:1; min-width:0; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.icon { display:inline-flex; align-items:center; justify-content:center; background:none; border:0; color:inherit;
  cursor:pointer; min-width:40px; min-height:40px; border-radius:20px; }
select, input, textarea { font:inherit; color:var(--primary-text-color); background:var(--card-background-color);
  border:1px solid var(--divider-color); border-radius:8px; padding:8px 10px; min-height:40px; max-width:100%; }
nav { display:flex; overflow-x:auto; scrollbar-width:none; }
nav button { flex:1 0 auto; background:none; border:0; border-bottom:3px solid transparent; color:inherit; opacity:.75;
  padding:10px 14px; min-height:44px; font:inherit; cursor:pointer; display:flex; gap:6px; align-items:center; justify-content:center; }
nav button[aria-selected="true"] { opacity:1; border-bottom-color:currentColor; }
main { padding:12px; max-width:1000px; margin:0 auto; padding-bottom:calc(32px + env(safe-area-inset-bottom)); }
h2 { font-size:16px; font-weight:500; margin:20px 4px 8px; }
.tiles { display:grid; gap:8px; grid-template-columns:repeat(auto-fill, minmax(150px, 1fr)); }
.card { background:var(--card-background-color); border-radius:var(--ha-card-border-radius, 12px);
  border:1px solid var(--divider-color); padding:14px; min-width:0; }
button.card { font:inherit; color:inherit; text-align:left; cursor:pointer; }
.label, .sub { color:var(--secondary-text-color); font-size:13px; }
.big { font-size:22px; margin-top:4px; overflow-wrap:anywhere; }
.list { padding:0; overflow:hidden; }
.row { display:flex; align-items:center; border-top:1px solid var(--divider-color); }
.row:first-child { border-top:0; }
.item { display:flex; gap:12px; align-items:center; flex:1; min-width:0; min-height:56px; padding:8px 14px;
  font:inherit; color:inherit; background:none; border:0; text-align:left; }
button.item { cursor:pointer; }
button.item:hover { background:var(--secondary-background-color); }
.grow { flex:1; min-width:0; overflow-wrap:anywhere; }
.amount { white-space:nowrap; font-variant-numeric:tabular-nums; }
.thumb { width:40px; height:40px; border-radius:8px; object-fit:cover; background:var(--secondary-background-color); flex:none; }
.toolbar { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:12px; }
.toolbar input[type=search] { flex:1; min-width:160px; }
.act { font:inherit; cursor:pointer; min-height:40px; padding:6px 16px; border-radius:20px; white-space:nowrap;
  border:1px solid var(--divider-color); background:none; color:var(--primary-color); }
.act.solid { background:var(--primary-color); color:var(--text-primary-color, #fff); border-color:transparent; }
.act:disabled { opacity:.45; cursor:default; }
.row > .act { margin-right:8px; }
.actions { display:flex; gap:8px; flex-wrap:wrap; justify-content:flex-end; padding:0 8px 8px; }
.sankey { padding:10px; overflow-x:auto; }
.sankey svg { display:block; }
.sankey path { fill:var(--primary-color); opacity:.28; }
.sankey rect { fill:var(--primary-color); }
.sankey text { fill:var(--primary-text-color); font-size:12px; paint-order:stroke; stroke:var(--card-background-color); stroke-width:3px; stroke-linejoin:round; }
.sankey tspan { fill:var(--secondary-text-color); }
.sankey [data-action] { cursor:pointer; }
.sankey [data-action]:focus-visible text { text-decoration:underline; }
.empty { color:var(--secondary-text-color); text-align:center; padding:24px; }
.banner { border-left:4px solid var(--error-color, #db4437); margin-bottom:8px; overflow-wrap:anywhere; }
dialog { border:0; border-radius:16px; padding:20px; width:min(520px, calc(100vw - 24px)); max-height:85vh;
  overflow-y:auto; background:var(--card-background-color); color:var(--primary-text-color); }
dialog::backdrop { background:rgba(0,0,0,.5); }
dialog h3 { margin:0 0 10px; font-size:18px; overflow-wrap:anywhere; }
dialog label { display:block; margin:10px 0; font-size:13px; color:var(--secondary-text-color); }
dialog label > input:not([type=checkbox]), dialog label > select, dialog label > textarea {
  display:block; width:100%; margin-top:4px; font-size:15px; }
dialog label.check { display:flex; gap:10px; align-items:center; min-height:40px; font-size:15px; color:var(--primary-text-color); }
dialog label.check input { width:20px; min-height:20px; }
.two { display:grid; grid-template-columns:1fr 1fr; gap:0 10px; }
.fields { display:grid; grid-template-columns:1fr 1fr; gap:6px; margin:6px 0; }
a.act { display:inline-flex; align-items:center; text-decoration:none; color:var(--primary-color); border:1px solid var(--divider-color); margin-right:8px; }
.danger { color:var(--error-color, #db4437); margin-right:auto; }
video.camera { display:block; width:100%; max-height:45vh; background:#000; border-radius:8px; object-fit:cover; }
.scan-row { display:flex; gap:8px; align-items:flex-end; }
.scan-row label { flex:1; min-width:0; }
.scan-row .act { margin-bottom:10px; }
.qr { display:block; width:220px; max-width:100%; margin:0 auto; background:#fff; }
.dialog-list { border:1px solid var(--divider-color); border-radius:8px; margin:6px 0; }
.dialog-list .item { min-height:44px; padding:6px 10px; }
.modes { display:inline-flex; border:1px solid currentColor; border-radius:20px; overflow:hidden; flex:none; }
.modes button { background:none; border:0; color:inherit; font:inherit; cursor:pointer; min-height:36px; padding:4px 12px; }
.modes button[aria-pressed="true"] { background:var(--card-background-color); color:var(--primary-text-color); }
.pick { border-left:4px solid transparent; width:100%; }
.pick[aria-pressed="true"] { border-left-color:var(--primary-color); background:var(--secondary-background-color); }
.pick:disabled { opacity:.55; cursor:default; }
.picks { max-height:40vh; overflow-y:auto; }
.link-search { width:100%; }
.settings label { display:block; margin:10px 0; font-size:13px; color:var(--secondary-text-color); }
.settings label > input:not([type=checkbox]), .settings label > select { display:block; width:100%; margin-top:4px; font-size:15px; }
.settings label.check { display:flex; gap:10px; align-items:center; min-height:40px; font-size:15px; color:var(--primary-text-color); }
.settings label.check input { width:20px; min-height:20px; }
.view .photos { margin:-4px 0 14px; scroll-snap-type:x mandatory; }
.view .photos img { height:auto; max-height:220px; max-width:100%; margin:0 auto; flex:none; border-radius:12px; scroll-snap-align:center; }
.view h3 { font-size:22px; margin:0; text-align:center; }
.view h4 { margin:20px 0 6px; font-size:13px; font-weight:500; color:var(--secondary-text-color); }
.where { text-align:center; color:var(--secondary-text-color); margin-top:2px; }
.chips { display:flex; flex-wrap:wrap; justify-content:center; gap:6px; margin-top:10px; }
.chips span { font-size:12px; padding:3px 10px; border-radius:12px; background:var(--secondary-background-color); }
.links { display:flex; flex-wrap:wrap; gap:8px; margin-top:16px; }
.links .act { flex:1 1 auto; justify-content:center; margin:0; padding:6px 8px; font-size:14px; }
.about { margin:16px 0 0; line-height:1.45; white-space:pre-wrap; overflow-wrap:anywhere; }
.details { display:grid; grid-template-columns:1fr 1fr; gap:1px; margin:16px 0 0; overflow:hidden;
  background:var(--divider-color); border:1px solid var(--divider-color); border-radius:12px; }
.details div { background:var(--card-background-color); padding:9px 12px; min-width:0; }
.details .wide, .details div:last-child:nth-child(odd) { grid-column:1 / -1; }
.details dt { color:var(--secondary-text-color); font-size:12px; }
.details dd { margin:2px 0 0; white-space:pre-wrap; overflow-wrap:anywhere; }
.view .buttons { position:sticky; bottom:-20px; margin:20px -20px -20px; padding:12px 20px;
  background:var(--card-background-color); border-top:1px solid var(--divider-color); }
.view .buttons .act { flex:1; }
.photos { display:flex; gap:8px; overflow-x:auto; }
.photos img { height:110px; border-radius:8px; }
.buttons { display:flex; flex-wrap:wrap; gap:8px; justify-content:flex-end; margin-top:16px; }
.toast { position:fixed; left:12px; right:12px; bottom:calc(12px + env(safe-area-inset-bottom)); margin:auto;
  max-width:520px; background:var(--primary-text-color); color:var(--primary-background-color);
  border-radius:8px; padding:12px 16px; z-index:3; }
@media (max-width: 700px) {
  nav { position:fixed; left:0; right:0; bottom:0; z-index:2; padding-bottom:env(safe-area-inset-bottom);
    background:var(--app-header-background-color, var(--primary-color)); }
  .bar { gap:4px; padding:0 6px; }
  .modes button { padding:4px 9px; }
  .bar .extra { display:none; } /* also on the settings page */
  nav button { flex:1 1 0; flex-direction:column; gap:2px; padding:6px 2px; font-size:12px; min-height:56px;
    border-bottom:0; border-top:3px solid transparent; }
  nav button[aria-selected="true"] { border-top-color:currentColor; }
  main { padding-bottom:calc(88px + env(safe-area-inset-bottom)); }
  .two { grid-template-columns:1fr; }
  .device { flex-wrap:wrap; }
  .device .item { flex-basis:100%; }
  .device .act { margin:0 0 8px 14px; }
  .toast { bottom:calc(72px + env(safe-area-inset-bottom)); }
}
`;

class HomeboxPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._instances = null;
    this._selected = localStorage.getItem("homebox.entry");
    try {
      const saved = JSON.parse(localStorage.getItem(PREFS_KEY));
      this._prefs = { ...PREFS, ...saved };
      if (saved?.overview && !saved.known?.includes("sankey")) this._prefs.overview = [...saved.overview, "sankey"];
    } catch {
      this._prefs = { ...PREFS };
    }
    this._mode = this._prefs.mode;
    this._view = { tab: this._prefs.start };
    this._settings = null;
    this._depth = 0;
    this._filter = { search: "", location: "", tag: "" };
    this._limit = PAGE;
    this._devices = null;
    this._showIgnored = false;
    this._photos = new Map(); // url -> object URL promise
    this._active = Date.now();
    this._dirty = false;
    this._onPop = () => this._popped();
    this._onActivity = () => this._touch();
    this._onVisible = () => document.visibilityState === "visible" && this._checkIdle();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._menu) this._menu.hass = hass;
    if (hass.connection !== this._connection) this._subscribe();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  connectedCallback() {
    this._build();
    this._subscribe();
    this._path = location.pathname.split("/")[1];
    window.addEventListener("popstate", this._onPop);
    document.addEventListener("visibilitychange", this._onVisible);
    this._timer = setInterval(() => this._checkIdle(), 10000);
  }

  disconnectedCallback() {
    this._stopCamera();
    if (this._external?.__homeboxScan) this._external.__homeboxScan.on = null;
    this._unsub?.();
    this._unsub = this._connection = null;
    clearInterval(this._timer);
    clearTimeout(this._toastTimer);
    window.removeEventListener("popstate", this._onPop);
    document.removeEventListener("visibilitychange", this._onVisible);
    this._dialog?.open && this._dialog.close();
  }

  // ------------------------------------------------------------------ data

  async _subscribe() {
    if (!this._hass || !this.isConnected || this._connection === this._hass.connection) return;
    this._unsub?.();
    const connection = (this._connection = this._hass.connection);
    try {
      const unsub = await connection.subscribeMessage(
        (message) => {
          this._instances = message.instances;
          this._render();
        },
        { type: "homebox_ha/subscribe" }
      );
      if (this._connection === connection) this._unsub = unsub;
      else unsub();
    } catch (err) {
      this._connection = null;
      this._toast(`Couldn't load Homebox: ${err?.message || err}`);
    }
  }

  // Find mode is read-only apart from ticking off maintenance (can_edit)
  get _data() {
    const all = this._instances || [];
    const found = all.find((i) => i.entry_id === this._selected) || all[0];
    return found && { ...found, can_edit: found.allow_edits, allow_edits: found.allow_edits && this._mode === "manage" };
  }

  _setMode(mode) {
    if (mode === this._mode || this._unsaved()) return;
    this._mode = mode;
    if (this._dialog.open) this._dialog.close();
    if (mode === "find" && this._view.tab === "devices") return this._go({ tab: "overview" });
    this._render();
  }

  async _loadSettings() {
    try {
      this._settings = await this._call("settings");
    } catch (err) {
      this._toast(err?.message || String(err));
    }
    this._render();
  }

  _call(type, extra = {}) {
    return this._hass.callWS({ type: `homebox_ha/${type}`, entry_id: this._data.entry_id, ...extra });
  }

  // Run a command, saying what went wrong if it fails
  async _do(type, extra, done) {
    try {
      const result = await this._call(type, extra);
      if (done) this._toast(done);
      if (this._view.tab === "devices") await this._loadDevices();
      return result ?? true;
    } catch (err) {
      this._toast(err?.message || String(err));
      return false;
    }
  }

  async _loadDevices() {
    try {
      this._devices = await this._call("devices");
    } catch (err) {
      this._toast(err?.message || String(err));
    }
    this._render();
  }

  _money(value) {
    const currency = this._data.currency;
    try {
      return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(value);
    } catch {
      return `${value.toFixed(2)} ${currency}`;
    }
  }

  // Whether prices show in this view, and in this part of it
  _priced(where) {
    const { prices, priceIn } = this._prefs;
    if (prices === "never" || (prices === "manage" && this._mode !== "manage")) return false;
    return !where || priceIn.includes(where);
  }

  // Home Assistant's own page for a device; only admins can open it
  _openDevice(id) {
    if (!id || !this._hass.user?.is_admin || (this._hass.devices && !this._hass.devices[id])) return "";
    return `<button type="button" class="act" data-action="open-device" data-id="${esc(id)}">Open device</button>`;
  }

  // The item's own page in Homebox
  _openInHomebox(id) {
    const { url } = this._data;
    if (!id || !/^https?:/i.test(url)) return "";
    return `<a class="act" href="${esc(url)}/item/${esc(id)}" target="_blank" rel="noreferrer">Open in Homebox</a>`;
  }

  _locationName(id) {
    return this._data.locations.find((l) => l.id === id)?.path || "No location";
  }

  _photo(itemId, attachmentId) {
    return this._photo_url(`/api/homebox_ha/${this._data.entry_id}/file/${itemId}/${attachmentId}`);
  }

  _photo_url(url) {
    if (!this._photos.has(url)) {
      this._photos.set(
        url,
        this._hass.fetchWithAuth(url).then(async (r) => (r.ok ? URL.createObjectURL(await r.blob()) : ""))
      );
    }
    return this._photos.get(url);
  }

  _fillPhotos(root) {
    root.querySelectorAll("img[data-photo]").forEach(async (img) => {
      const [item, attachment] = img.dataset.photo.split("/");
      const src = await this._photo(item, attachment);
      if (src) img.src = src;
    });
  }

  // ------------------------------------------------------------ navigation

  _go(view, push = true) {
    if (push) {
      this._depth += 1;
      history.pushState({ ...history.state, [STATE_KEY]: { view, depth: this._depth } }, "");
    }
    this._view = view;
    this._limit = PAGE;
    this.scrollTop = 0;
    this._settingsDirty = false;
    if (view.tab === "overview") this._filter = { search: "", location: "", tag: "" };
    this._main?.replaceChildren(); // never reuse the last page's form or search box
    if (view.tab === "devices") this._loadDevices();
    if (view.tab === "settings") {
      this._settings = null;
      if (this._hass?.user?.is_admin && this._data) this._loadSettings();
    }
    this._render();
  }

  _back() {
    if (this._depth > 0) history.back();
    else this._go({ tab: this._prefs.start }, false);
  }

  _popped() {
    if (location.pathname.split("/")[1] !== this._path) return;
    if (this._dialog.open) this._dialog.close();
    const state = history.state?.[STATE_KEY];
    this._depth = state?.depth || 0;
    this._go(state?.view || { tab: this._prefs.start }, false);
  }

  _touch() {
    this._active = Date.now();
  }

  // Idle panels return to their start page and mode, but never over unsaved input
  _checkIdle() {
    const { idle, start, mode } = this._prefs;
    if (!idle || Date.now() - this._active < idle * 60000 || this._dirty || this._settingsDirty) return;
    if (this._dialog.open) this._dialog.close();
    const moved = this._mode !== mode || this._view.tab !== start || Object.values(this._filter).some(Boolean);
    if (!moved) return;
    this._mode = mode;
    this._filter = { search: "", location: "", tag: "" };
    this._go({ tab: start });
  }

  // ------------------------------------------------------------- rendering

  _build() {
    if (this._main) return;
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>
      <header><div class="bar">
        <ha-menu-button></ha-menu-button>
        <button class="icon" data-action="back" aria-label="Back" hidden><ha-icon icon="mdi:arrow-left"></ha-icon></button>
        <h1>Homebox</h1>
        <select aria-label="Collection" hidden></select>
        <span class="modes" role="group" aria-label="View" hidden><button data-action="mode" data-mode="find">Find</button><button data-action="mode" data-mode="manage">Manage</button></span>
        <button class="icon" data-action="scan" aria-label="Scan a code"><ha-icon icon="mdi:barcode-scan"></ha-icon></button>
        <button class="icon extra" data-action="refresh" aria-label="Refresh"><ha-icon icon="mdi:refresh"></ha-icon></button>
        <a class="icon open extra" target="_blank" rel="noreferrer" aria-label="Open Homebox"><ha-icon icon="mdi:open-in-new"></ha-icon></a>
        <button class="icon" data-action="settings" aria-label="Settings"><ha-icon icon="mdi:cog"></ha-icon></button>
      </div><nav role="tablist">${TABS.map(
        ([id, label, icon]) =>
          `<button role="tab" data-action="tab" data-tab="${id}"><ha-icon icon="${icon}"></ha-icon><span>${label}</span></button>`
      ).join("")}</nav></header>
      <main></main><dialog></dialog><div class="toast" role="status" hidden></div>`;
    const $ = (s) => this.shadowRoot.querySelector(s);
    this._main = $("main");
    this._dialog = $("dialog");
    this._toastEl = $(".toast");
    this._menu = $("ha-menu-button");
    this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;

    this.shadowRoot.addEventListener("pointerdown", this._onActivity, true);
    this.shadowRoot.addEventListener("keydown", this._onActivity, true);
    this.addEventListener("scroll", this._onActivity);
    this.shadowRoot.addEventListener("click", (e) => {
      const el = e.target.closest("[data-action]");
      if (el) this._action(el.dataset.action, el.dataset);
    });
    $("header select").addEventListener("change", (e) => {
      this._selected = e.target.value;
      localStorage.setItem("homebox.entry", this._selected);
      this._devices = null;
      this._go({ tab: this._prefs.start }, false);
    });
    this._main.addEventListener("input", (e) => {
      const key = e.target.dataset.filter;
      if (!key) return;
      this._filter[key] = e.target.value;
      this._limit = PAGE;
      this._renderResults();
    });
    // Settings: this screen's apply at once, Homebox's wait for Save
    this._main.addEventListener("change", (e) => {
      const key = e.target.dataset.pref;
      if (key) {
        this._prefs[key] =
          e.target.type === "checkbox" ? [...this._main.querySelectorAll(`[data-pref="${key}"]:checked`)].map((el) => el.value)
          : key === "idle" ? Number(e.target.value) : e.target.value;
        localStorage.setItem(PREFS_KEY, JSON.stringify(this._prefs));
        this._toast("Saved for this screen");
      }
    });
    // The chart's labels aren't real buttons, so Enter and space are handled here
    this._main.addEventListener("keydown", (e) => {
      const node = e.target.closest("g[data-action]");
      if (!node || !["Enter", " "].includes(e.key)) return;
      e.preventDefault();
      this._action(node.dataset.action, node.dataset);
    });
    this._main.addEventListener("input", (e) => e.target.closest("form.settings") && (this._settingsDirty = true));
    this._main.addEventListener("submit", (e) => {
      e.preventDefault();
      if (e.target.matches("form.settings")) this._saveSettings(e.target);
    });
    // Picking a file uploads it straight away, so it leaves nothing unsaved
    this._dialog.addEventListener("input", (e) => !e.target.matches('input[type="file"], .kind, .scan-code, .link-search') && (this._dirty = true));
    this._dialog.addEventListener("close", () => {
      if (this._dialog.open) return; // already showing something else
      this._dirty = false;
      this._stopCamera();
    });
  }

  _render() {
    if (!this._main) return;
    const $ = (s) => this.shadowRoot.querySelector(s);
    const data = this._data;
    const { tab } = this._view;
    $('[data-action="back"]').hidden = tab === this._prefs.start;
    this.shadowRoot.querySelectorAll("nav button").forEach((b) => {
      b.setAttribute("aria-selected", b.dataset.tab === tab);
      b.hidden = b.dataset.tab === "devices" && !data?.allow_edits;
    });
    $(".modes").hidden = !data?.can_edit;
    this.shadowRoot.querySelectorAll(".modes button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.mode === this._mode));
    const select = $("header select");
    select.hidden = (this._instances || []).length < 2;
    select.innerHTML = (this._instances || [])
      .map((i) => `<option value="${esc(i.entry_id)}" ${i.entry_id === data?.entry_id ? "selected" : ""}>${esc(i.title)}</option>`)
      .join("");
    if (!data) {
      this._main.innerHTML = `<div class="empty">${this._instances ? "No Homebox is loaded." : "Loading…"}</div>`;
      return;
    }
    $("h1").textContent = data.title;
    $("a.open").href = /^https?:/i.test(data.url) ? data.url : "#";
    // Don't pull the search box out from under someone typing in it, or
    // throw away a half-filled settings form
    if (this.shadowRoot.activeElement?.dataset?.filter === "search") return this._renderResults();
    if (tab === "settings" && this._settingsDirty) return;
    const error = data.error ? `<div class="card banner">${esc(data.error)}</div>` : "";
    this._main.innerHTML = error + this[`_tab_${tab}`](data);
    if (this._main.querySelector(".results")) this._renderResults();
    if (tab !== "items") this._fillPhotos(this._main);
  }

  _itemRow(item, extra = "") {
    const thumb = item.thumbnail
      ? `<img class="thumb" alt="" data-photo="${esc(item.id)}/${esc(item.thumbnail)}">`
      : `<span class="thumb"></span>`;
    return `<div class="row"><button class="item" data-action="item" data-id="${esc(item.id)}">${thumb}
      <span class="grow">${esc(item.name)}<div class="sub">${esc(extra || this._locationName(item.location_id))}</div></span>
      <span class="amount">${item.price && this._priced("lists") ? this._money(item.price * item.quantity) : ""}</span></button></div>`;
  }

  _list(rows, empty) {
    return rows.length ? `<div class="card list">${rows.join("")}</div>` : `<div class="card empty">${empty}</div>`;
  }

  _tab_overview(data) {
    const shown = new Set(this._prefs.overview);
    const value = (items) => items.reduce((sum, i) => sum + i.price * i.quantity, 0);
    // A card with nothing to count is left out
    const tile = (key, label, count, tab, big = count) =>
      shown.has(key) && count
        ? `<button class="card" data-action="tab" data-tab="${tab}"><div class="label">${label}</div><div class="big">${big}</div></button>`
        : "";
    const money = (key, label, total) => (this._priced() ? tile(key, label, total, "items", this._money(total)) : "");
    const section = (key, title, rows) => (shown.has(key) && rows.length ? `<h2>${title}</h2>${this._list(rows, "")}` : "");
    const byId = new Map(data.items.map((i) => [i.id, i]));
    const recent = [...data.items].sort((a, b) => String(b.updated).localeCompare(a.updated)).slice(0, 8);
    const due = data.maintenance.filter((m) => data.due.includes(m.id));
    const tiles = [
      tile("items", "Items", data.items.length, "items"),
      money("value", "Total value", value(data.items)),
      money("insured", "Insured value", value(data.items.filter((i) => i.insured))),
      tile("locations", "Locations", data.locations.length, "places"),
      tile("maintenance", "Maintenance due", due.length, "upkeep"),
      tile("warranties", "Warranties ending", data.expiring.length, "upkeep"),
    ].join("");
    const search = shown.has("search")
      ? `<div class="toolbar"><input type="search" data-filter="search" aria-label="Find an item" placeholder="Find an item: name, room, model, IP…" value="${esc(this._filter.search)}"></div><div class="results"></div>`
      : "";
    const rest = [
      tiles && `<div class="tiles">${tiles}</div>`,
      shown.has("sankey") ? this._sankey(data) : "",
      section("due", "Due now", due.map((m) => this._maintenanceRow(data, m))),
      section("expiring", "Warranties ending soon", data.expiring.map((id) => byId.get(id)).map((i) => this._itemRow(i, `Ends ${day(i.warranty)}`))),
      section("recent", "Recently changed", recent.map((i) => this._itemRow(i))),
    ].join("");
    return `${search}<div class="rest">${rest || (search ? "" : `<div class="empty">Nothing to show. Choose what goes here in Settings.</div>`)}</div>`;
  }

  // Items flowing into rooms, then into the tubs and bins inside them. A tree,
  // so each branch gets its own band of the chart and nothing ever crosses
  _sankey(data) {
    const places = new Map(data.locations.map((l) => [l.id, { id: l.id, name: l.name, parent: l.parent, own: 0, count: 0, children: [] }]));
    const top = { name: "All", count: 0, children: [] };
    const loose = { name: "No location", count: 0, children: [] };
    for (const item of data.items) {
      const place = places.get(item.location_id);
      if (place) place.own++;
      else loose.count++;
    }
    for (const place of places.values()) {
      (places.get(place.parent) || top).children.push(place);
      for (let up = place; up; up = places.get(up.parent)) up.count += place.own;
    }
    if (loose.count) top.children.push(loose);
    top.count = data.items.length;
    if (!top.count || !places.size) return "";

    const scale = Math.min(12, Math.max(0.5, 300 / top.count)); // pixels per item
    const gap = 6;
    const nodes = [];
    const links = [];
    let columns = 1;
    // Returns the height the node and everything inside it takes up
    const place = (node, depth, y) => {
      node.depth = depth;
      node.y = y;
      node.height = Math.max(1, node.count * scale);
      columns = Math.max(columns, depth + 1);
      nodes.push(node);
      let used = 0;
      let out = 0; // how far down the node's own bar the next flow leaves
      for (const child of node.children.filter((c) => c.count).sort((a, b) => b.count - a.count || a.name.localeCompare(b.name))) {
        used += place(child, depth + 1, y + used) + gap;
        links.push([node, child, out]);
        out += child.count * scale;
      }
      return Math.max(node.height, 16, used - gap);
    };
    const height = place(top, 0, 0);

    const bar = 10;
    const first = 60; // the single "All" bar needs little room
    const room = (this._main.clientWidth || 360) - 46;
    const width = Math.max(125, Math.floor((room - first) / (columns - 1)));
    const x = (depth) => (depth ? first + (depth - 1) * width : 0);
    const letters = Math.floor((width - bar - 26) / 6);
    const flows = links.map(([from, to, offset]) => {
      const [a, b] = [x(from.depth) + bar, x(to.depth)];
      const [m, y, t, h] = [(a + b) / 2, from.y + offset, to.y, to.count * scale];
      return `<path d="M${a},${y}C${m},${y} ${m},${t} ${b},${t}V${t + h}C${m},${t + h} ${m},${y + h} ${a},${y + h}Z"/>`;
    });
    const marks = nodes.map((n) => {
      const name = n.name.length > letters && n.depth ? `${n.name.slice(0, letters - 1)}…` : n.name;
      const go = n.id ? ` data-action="place" data-id="${esc(n.id)}" tabindex="0" role="button"` : "";
      const middle = n.y + Math.max(n.height, 14) / 2 + 4;
      return `<g${go}><title>${esc(n.name)}: ${n.count} ${n.count === 1 ? "item" : "items"}</title>
        <rect x="${x(n.depth)}" y="${n.y}" width="${bar}" height="${n.height}" rx="2"/>
        <text x="${x(n.depth) + bar + 4}" y="${middle}">${esc(name)} <tspan>${n.count}</tspan></text></g>`;
    });
    const total = x(columns - 1) + width;
    return `<h2>Items by location</h2><div class="card sankey"><svg width="${total}" height="${height + 4}" viewBox="0 -2 ${total} ${height + 4}" role="group" aria-label="Items by location">${flows.join("")}${marks.join("")}</svg></div>`;
  }

  _options(list, selected, any, label = "name") {
    return (
      (any === null ? "" : `<option value="">${any}</option>`) +
      list.map((o) => `<option value="${esc(o.id)}" ${o.id === selected ? "selected" : ""}>${esc(o[label])}</option>`).join("")
    );
  }

  _tab_items(data) {
    return `<div class="toolbar">
      <input type="search" data-filter="search" placeholder="Search name, maker, model, serial" value="${esc(this._filter.search)}">
      <select data-filter="location" aria-label="Location">${this._options(data.locations, this._filter.location, "All locations", "path")}</select>
      <select data-filter="tag" aria-label="Tag">${this._options(data.tags, this._filter.tag, "All tags")}</select>
      ${data.allow_edits ? `<button class="act solid" data-action="add">Add item</button><button class="act" data-action="tags">Tags</button>` : ""}
    </div><div class="results"></div>`;
  }

  // Items in a location include those in the places inside it
  _within(data, id) {
    const ids = new Set([id]);
    data.locations.forEach((l) => ids.has(l.parent) && ids.add(l.id)); // parents come first
    return ids;
  }

  _renderResults() {
    const data = this._data;
    const box = this._main.querySelector(".results");
    if (!box) return;
    const { search, location: place, tag } = this._filter;
    const words = search.toLowerCase().split(/\s+/).filter(Boolean);
    // Overview only lists results once something is typed
    const rest = this._main.querySelector(".rest");
    if (rest) {
      rest.hidden = words.length > 0;
      if (!words.length) return box.replaceChildren();
    }
    const places = place && this._within(data, place);
    const tags = new Map(data.tags.map((t) => [t.id, t.name]));
    const items = data.items
      .filter((i) => !places || places.has(i.location_id))
      .filter((i) => !tag || i.tag_ids.includes(tag))
      .filter((i) => {
        const text = [i.name, i.manufacturer, i.model, i.serial, this._locationName(i.location_id),
          ...i.tag_ids.map((t) => tags.get(t)), ...(i.codes || [])].join(" ").toLowerCase();
        return words.every((w) => text.includes(w));
      })
      .sort((a, b) => a.name.localeCompare(b.name));
    box.innerHTML =
      this._list(items.slice(0, this._limit).map((i) => this._itemRow(i)), "No items match.") +
      (items.length > this._limit ? `<p class="empty"><button class="act" data-action="more">Show more</button></p>` : "");
    this._fillPhotos(box);
  }

  _tab_places(data) {
    const rows = data.locations.map((l) => {
      const ids = this._within(data, l.id);
      const items = data.items.filter((i) => ids.has(i.location_id));
      const total = items.reduce((sum, i) => sum + i.price * i.quantity, 0);
      const indent = l.path.split(" / ").length - 1;
      return `<div class="row"><button class="item" data-action="place" data-id="${esc(l.id)}">
        <span class="grow" style="padding-left:${indent * 18}px">${esc(l.name)}<div class="sub">${items.length} item${items.length === 1 ? "" : "s"}</div></span>
        <span class="amount">${total && this._priced("places") ? this._money(total) : ""}</span></button>
        ${data.allow_edits ? `<button class="act" data-action="edit-place" data-id="${esc(l.id)}">Edit</button>` : ""}</div>`;
    });
    const bar = `<div class="toolbar">${data.allow_edits ? `<button class="act solid" data-action="add-place">Add room or tub</button>` : ""}
      ${data.locations.length ? `<button class="act" data-action="labels">QR labels</button>` : ""}</div>`;
    return bar + this._list(rows, "No locations yet.");
  }

  _maintenanceRow(data, m) {
    const when = m.completed ? `Done ${day(m.completed)}` : `Due ${day(m.scheduled)}`;
    const done = !m.completed && data.can_edit ? `<button type="button" class="act" data-action="complete" data-id="${esc(m.id)}">Done</button>` : "";
    return `<div class="row"><button type="button" class="item" data-action="item" data-id="${esc(m.item_id)}">
      <span class="grow">${esc(m.name)}<div class="sub">${esc(m.item)} · ${when}</div></span></button>${done}
      ${data.allow_edits ? `<button type="button" class="act" data-action="edit-maintenance" data-id="${esc(m.id)}">Edit</button>` : ""}</div>`;
  }

  _tab_upkeep(data) {
    const open = data.maintenance.filter((m) => !m.completed).sort((a, b) => String(a.scheduled).localeCompare(b.scheduled));
    const done = data.maintenance.filter((m) => m.completed).sort((a, b) => b.completed.localeCompare(a.completed));
    const warranties = data.items
      .filter((i) => i.warranty && !i.lifetime && i.warranty >= today())
      .sort((a, b) => a.warranty.localeCompare(b.warranty));
    const section = (title, rows) => (rows.length ? `<h2>${title}</h2>${this._list(rows, "")}` : "");
    return (
      section("Scheduled", open.map((m) => this._maintenanceRow(data, m))) +
        section("Warranties", warranties.map((i) => this._itemRow(i, `Ends ${day(i.warranty)}`))) +
        section("Done", done.slice(0, 20).map((m) => this._maintenanceRow(data, m))) ||
      `<div class="empty">Nothing scheduled. Open an item in Manage to schedule maintenance.</div>`
    );
  }

  _tab_devices(data) {
    return this._devices ? this._devicesHtml(data, this._devices) : `<div class="empty">Loading…</div>`;
  }

  _devicesHtml(data, devices) {
    const byId = new Map(data.items.map((i) => [i.id, i]));
    const row = (d) => {
      const about = [d.area || "No area", d.manufacturer, d.model].filter(Boolean).join(" · ");
      const item = d.item_id && { id: d.item_id, name: d.item_name };
      let buttons = "";
      if (data.allow_edits) {
        if (item) buttons = `<button class="act" data-action="unlink" data-item="${esc(item.id)}">Unlink</button>`;
        else if (d.ignored) buttons = `<button class="act" data-action="ignore" data-id="${esc(d.id)}" data-ignored="">Restore</button>`;
        else
          buttons = `<button class="act" data-action="link" data-id="${esc(d.id)}">Link</button>
            <button class="act" data-action="import" data-id="${esc(d.id)}">Add as item</button>
            <button class="act" data-action="ignore" data-id="${esc(d.id)}" data-ignored="1">Ignore</button>`;
      }
      const note = item ? `Linked to ${item.name}` : d.matches.length ? `Looks like ${byId.get(d.matches[0])?.name}` : "";
      buttons = this._openDevice(d.id) + this._openInHomebox(item?.id) + buttons;
      return `<div class="row device"><div class="item"><span class="grow">${esc(d.name)}<div class="sub">${esc(about)}</div>
        ${note ? `<div class="sub">${esc(note)}</div>` : ""}</span></div>${buttons}</div>`;
    };
    const all = devices.devices;
    const unlinked = all.filter((d) => !d.item_id && !d.ignored);
    const linked = all.filter((d) => d.item_id);
    const ignored = all.filter((d) => !d.item_id && d.ignored);
    const areas = devices.missing_areas;
    return `${areas.length && data.allow_edits ? `<div class="card">Home Assistant areas with no Homebox location: ${esc(areas.join(", "))}
        <div class="actions"><button class="act" data-action="areas">Choose areas to create</button></div></div>` : ""}
      ${unlinked.length ? `<h2>Not in Homebox (${unlinked.length})</h2>${this._list(unlinked.map(row), "")}` : ""}
      ${linked.length ? `<h2>Linked (${linked.length})</h2>${this._list(linked.map(row), "")}` : ""}
      ${ignored.length ? `<p class="empty"><button class="act" data-action="ignored">${this._showIgnored ? "Hide" : "Show"} ${ignored.length} ignored</button></p>` : ""}
      ${this._showIgnored && ignored.length ? this._list(ignored.map(row), "") : ""}`;
  }

  // -------------------------------------------------------------- settings

  _tab_settings() {
    const p = this._prefs;
    const select = (name, label, choices) =>
      `<label>${label}<select data-pref="${name}">${choices.map(([v, text]) => `<option value="${v}" ${String(p[name]) === String(v) ? "selected" : ""}>${text}</option>`).join("")}</select></label>`;
    const boxes = (name, choices) =>
      choices.map(([key, text]) => `<label class="check"><input type="checkbox" data-pref="${name}" value="${key}" ${p[name].includes(key) ? "checked" : ""}>${text}</label>`).join("");
    const screen = `<h2>This screen</h2><div class="card settings">
      ${select("mode", "Opens in", [["find", "Find"], ["manage", "Manage"]])}
      ${select("start", "Start page", [["overview", "Overview"], ["items", "Items"]])}
      ${select("idle", "Go back to the start after", IDLE_CHOICES)}
      <p class="buttons"><button type="button" class="act" data-action="refresh">Refresh now</button>
      <a class="act" href="${esc(this.shadowRoot.querySelector("a.open").href)}" target="_blank" rel="noreferrer">Open Homebox</a></p></div>
      <h2>Prices</h2><div class="card settings">
        ${select("prices", "Show prices in", [["manage", "Manage only"], ["always", "Find and Manage"], ["never", "Neither"]])}
        <div class="sub">Where they appear</div>${boxes("priceIn", PRICE_PLACES)}</div>
      <h2>Overview page</h2><div class="card settings">
        <p class="sub">Cards with nothing to count stay hidden. The value cards follow the price setting above.</p>
        ${boxes("overview", OVERVIEW)}</div>`;
    if (!this._hass.user?.is_admin) return screen;
    const s = this._settings;
    if (!s) return `${screen}<div class="empty">Loading…</div>`;
    const check = (name, label) =>
      `<label class="check"><input type="checkbox" name="${name}" ${s[name] ? "checked" : ""}>${label}</label>`;
    const chosen = new Set(s.device_attributes);
    return `${screen}<form class="settings">
      <h2>Homebox</h2><div class="card">
        <label>Minutes between refreshes<input name="scan_interval" type="number" min="1" max="1440" required value="${esc(s.scan_interval)}"></label>
        <label>Warn this many days before a warranty ends<input name="warranty_days" type="number" min="1" max="730" required value="${esc(s.warranty_days)}"></label>
        <label>Address for links and QR labels<input name="link_url" type="url" placeholder="Blank uses the server address" value="${esc(s.link_url)}"></label>
        ${check("allow_edits", "Allow changes to Homebox")}
        ${check("follow_devices", "Update linked items when a device is renamed or moved")}
        ${check("admin_only", "Only admins can open the panel")}
      </div>
      <h2>Shown on device pages</h2><div class="card">
        <p class="sub">Each attribute ticked here appears on the page of every linked device that has it.</p>
        ${s.attributes.map((a) => `<label class="check"><input type="checkbox" name="attribute" value="${esc(a)}" ${chosen.has(a) ? "checked" : ""}>${esc(a)}</label>`).join("")}
      </div>
      <p><button class="act solid">Save</button></p></form>`;
  }

  async _saveSettings(form) {
    const values = new FormData(form);
    const settings = {
      scan_interval: Number(values.get("scan_interval")),
      warranty_days: Number(values.get("warranty_days")),
      link_url: values.get("link_url").trim(),
      allow_edits: values.has("allow_edits"),
      follow_devices: values.has("follow_devices"),
      admin_only: values.has("admin_only"),
      device_attributes: values.getAll("attribute"),
    };
    if (!(await this._do("save_settings", { settings }, "Saved"))) return;
    this._settingsDirty = false;
    this._loadSettings();
  }

  // --------------------------------------------------------------- dialogs

  _open(title, body, submit, label = "Save", view = "") {
    const d = this._dialog;
    this._stopCamera();
    d.className = view ? "view" : "";
    d.innerHTML = `<form>${view ? "" : `<h3>${esc(title)}</h3>`}${body}<div class="buttons">
      <button type="button" class="act" data-action="close">${submit ? "Cancel" : "Close"}</button>
      ${submit ? `<button class="act solid">${label}</button>` : ""}${view}</div></form>`;
    d.querySelector("form").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!submit) return;
      const button = e.target.querySelector(".solid");
      button.disabled = true;
      const result = await submit(new FormData(e.target), e.target);
      if (result === "keep") return void (button.disabled = false);
      if (result) d.close();
      else button.disabled = false;
    });
    this._dirty = false;
    if (!d.open) d.showModal();
  }

  // Items open read-only, so a stray tap can't change anything
  async _viewItem(id) {
    const data = this._data;
    let item;
    try {
      item = await this._call("item", { item_id: id });
    } catch (err) {
      return this._toast(err?.message || String(err));
    }
    const fields = (item.fields || []).filter((f) => f.name !== "Home Assistant");
    const details = [
      ["Quantity", item.quantity === 1 ? "" : item.quantity],
      ["Price each", item.purchasePrice && this._priced("details") ? this._money(item.purchasePrice) : ""],
      ["Bought on", realDate(item.purchaseDate) && day(realDate(item.purchaseDate))],
      ["Bought from", item.purchaseFrom],
      ["Manufacturer", item.manufacturer],
      ["Model number", item.modelNumber],
      ["Serial number", item.serialNumber],
      ["Warranty", item.lifetimeWarranty ? "Lifetime" : realDate(item.warrantyExpires) && `Ends ${day(realDate(item.warrantyExpires))}`],
      ["Insured", item.insured ? "Yes" : ""],
      ...fields.filter((f) => f.type !== "time").map((f) =>
        [f.name, f.type === "boolean" ? (f.booleanValue ? "Yes" : "No") : f.type === "number" ? f.numberValue : f.textValue]),
    ].filter(([, value]) => value !== "" && value !== null && value !== undefined && value !== false);
    const photos = item.photos.length
      ? `<div class="photos">${item.photos.map((p) => `<img alt="Photo" data-photo="${esc(item.id)}/${esc(p)}">`).join("")}</div>`
      : "";
    const where = [item.location && this._locationName(item.location.id), item.entityType?.name].filter(Boolean).join(" · ");
    const tags = (item.tags || []).map((t) => `<span>${esc(t.name)}</span>`).join("");
    const readOnly = { ...data, allow_edits: false, can_edit: false };
    // Photos are already shown above, so there is nothing to download
    const files = (item.attachments || []).filter((a) => a.type !== "photo");
    this._open(
      item.name,
      `${photos}<h3>${esc(item.name)}</h3>${where ? `<div class="where">${esc(where)}</div>` : ""}
      ${tags ? `<div class="chips">${tags}</div>` : ""}
      <div class="links">${this._openDevice(item.device_id)}${this._openInHomebox(item.id)}
        <button type="button" class="act" data-action="qr" data-id="${esc(item.id)}">QR label</button></div>
      ${item.description ? `<p class="about">${esc(item.description)}</p>` : ""}
      ${details.length ? `<dl class="details">${details.map(([label, value]) =>
        `<div${String(value).length > 22 ? ' class="wide"' : ""}><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>` : ""}
      ${item.notes ? `<h4>Notes</h4><p class="about" style="margin:0">${esc(item.notes)}</p>` : ""}
      ${files.length ? this._documents(readOnly, { ...item, attachments: files }) : ""}${this._itemMaintenance(readOnly, item)}`,
      null,
      "",
      data.allow_edits ? `<button type="button" class="act solid" data-action="edit-item" data-id="${esc(item.id)}">Edit</button>` : " "
    );
    this._fillPhotos(this._dialog);
    this._item = item;
  }

  // A barcode given to a new item is kept in a custom field
  async _editItem(id, barcode) {
    const data = this._data;
    let item = null;
    if (id) {
      try {
        item = await this._call("item", { item_id: id });
      } catch (err) {
        return this._toast(err?.message || String(err));
      }
    }
    const v = item || { quantity: 1, purchasePrice: 0, tags: [] };
    const off = data.allow_edits ? "" : "disabled";
    const input = (name, label, type = "text", value = v[name]) =>
      `<label>${label}<input name="${name}" type="${type}" ${type === "number" ? 'step="any" min="0"' : ""} value="${esc(value)}" ${off}></label>`;
    const check = (name, label) =>
      `<label class="check"><input type="checkbox" name="${name}" ${v[name] ? "checked" : ""} ${off}>${label}</label>`;
    const tags = new Set((v.tags || []).map((t) => t.id));
    const location = v.location?.id || (this._filter.location && !id ? this._filter.location : "");
    const fields = (v.fields || []).filter((f) => f.name !== "Home Assistant");
    this._fields = fields;
    const photos = item?.photos.length
      ? `<div class="photos">${item.photos.map((p) => `<img alt="Photo" data-photo="${esc(item.id)}/${esc(p)}">`).join("")}</div>`
      : "";
    const fieldInput = (f, i) =>
      f.type === "boolean" ? `<label class="check"><input type="checkbox" data-field="${i}" ${f.booleanValue ? "checked" : ""} ${off}>${esc(f.name)}</label>`
      : f.type === "time" ? `<div class="sub">${esc(f.name)}</div>`
      : `<label>${esc(f.name)}<input data-field="${i}" type="${f.type === "number" ? "number" : "text"}" value="${esc(f.type === "number" ? f.numberValue : f.textValue)}" ${off}></label>`;
    const custom = `<div class="two">${fields.map(fieldInput).join("")}</div><div class="new-fields"></div>
      ${data.allow_edits ? `<button type="button" class="act" data-action="add-field">Add a field</button>` : ""}`;
    const extras = item ? this._documents(data, item) + this._itemMaintenance(data, item) : "";
    const actions = item
      ? `<div class="actions">
          ${data.allow_edits ? `<button type="button" class="act danger" data-action="delete-item" data-id="${esc(item.id)}">Delete item</button>` : ""}
          ${this._openDevice(item.device_id)}
          ${this._openInHomebox(item.id)}
          <button type="button" class="act" data-action="qr" data-id="${esc(item.id)}">QR label</button>
          ${data.allow_edits ? `<button type="button" class="act" data-action="schedule" data-id="${esc(item.id)}">Schedule maintenance</button>` : ""}</div>`
      : "";
    this._open(
      id ? v.name : "New item",
      `${photos}${input("name", "Name")}
      <div class="two">
        <label>Location<select name="locationId" ${off}>${this._options(data.locations, location, v.location ? null : "None", "path")}</select></label>
        <label>Type<select name="entityTypeId" ${off}>${this._options(data.types, v.entityType?.id || data.types.find((t) => t.name === "Item")?.id, null)}</select></label>
        ${input("quantity", "Quantity", "number")}${input("purchasePrice", "Price each", "number")}
        ${input("purchaseDate", "Bought on", "date", realDate(v.purchaseDate))}${input("purchaseFrom", "Bought from")}
        ${input("manufacturer", "Manufacturer")}${input("modelNumber", "Model number")}
        ${input("serialNumber", "Serial number")}${input("warrantyExpires", "Warranty ends", "date", realDate(v.warrantyExpires))}
      </div>
      ${check("lifetimeWarranty", "Lifetime warranty")}${check("insured", "Insured")}
      ${data.tags.length ? `<div class="label">Tags</div><div class="two">${data.tags.map((t) => `<label class="check"><input type="checkbox" name="tag" value="${esc(t.id)}" ${tags.has(t.id) ? "checked" : ""} ${off}>${esc(t.name)}</label>`).join("")}</div>` : ""}
      <label>Description<textarea name="description" rows="2" ${off}>${esc(v.description)}</textarea></label>
      <label>Notes<textarea name="notes" rows="3" ${off}>${esc(v.notes)}</textarea></label>
      ${custom}${extras}${actions}`,
      data.allow_edits &&
        (async (form, element) => {
          // Send only what was changed, so an edit made elsewhere survives
          const changed = (el) =>
            el.type === "checkbox" ? el.checked !== el.defaultChecked
            : el.tagName === "SELECT" ? !el.selectedOptions[0]?.defaultSelected
            : el.value !== el.defaultValue;
          const changes = {};
          for (const el of element.elements) {
            if (!el.name || el.name === "tag" || (id && !changed(el))) continue;
            if (el.type === "checkbox") changes[el.name] = el.checked;
            else if (el.type === "number") changes[el.name] = Number(el.value || 0);
            else changes[el.name] = el.value.trim();
          }
          const boxes = [...element.querySelectorAll('[name="tag"]')];
          if (!id || boxes.some(changed)) changes.tagIds = form.getAll("tag");
          if (!changes.locationId) delete changes.locationId;
          const edited = [...element.querySelectorAll("[data-field]")];
          const added = [...element.querySelectorAll(".new-field")]
            .map((row) => ({ type: "text", name: row.children[0].value.trim(), textValue: row.children[1].value.trim() }))
            .filter((f) => f.name);
          if (added.length || edited.some(changed)) {
            const values = this._fields.map((f) => ({ ...f }));
            edited.forEach((el) => {
              const f = values[el.dataset.field];
              if (f.type === "boolean") f.booleanValue = el.checked;
              else if (f.type === "number") f.numberValue = Math.round(Number(el.value || 0));
              else f.textValue = el.value.trim();
            });
            changes.fields = [...values, ...added].map(({ id: fid, type, name, textValue, numberValue, booleanValue }) => ({
              ...(fid && { id: fid }), type, name, textValue: textValue || "", numberValue: numberValue || 0, booleanValue: !!booleanValue,
            }));
          }
          if (!id && !changes.name) return this._toast("Give the item a name") && false;
          if (changes.name === "") return this._toast("The name can't be empty") && false;
          if (id && !Object.keys(changes).length) return true;
          return id ? this._do("save_item", { item_id: id, changes }, "Saved") : this._do("create_item", { changes }, "Added");
        })
    );
    this._fillPhotos(this._dialog);
    this._item = item;
    if (barcode) {
      this._action("add-field", {});
      const [name, value] = this._dialog.querySelector(".new-field").children;
      name.value = "Barcode";
      value.value = barcode;
    }
    this._dialog.querySelector('input[type="file"]')?.addEventListener("change", (e) => this._upload(e.target));
  }

  _documents(data, item) {
    const rows = (item.attachments || []).map((a) => {
      const link = /^https?:\/\//i.test(a.path || "");
      const open = link
        ? `<a class="act" href="${esc(a.path)}" target="_blank" rel="noreferrer">Open</a>`
        : `<button type="button" class="act" data-action="download" data-id="${esc(a.id)}">Download</button>`;
      return `<div class="row"><span class="item"><span class="grow">${esc(a.title || "File")}<div class="sub">${esc(KINDS.find(([k]) => k === a.type)?.[1] || a.type)}${a.primary ? " · main photo" : ""}</div></span></span>
        ${open}${data.allow_edits ? `<button type="button" class="act" data-action="edit-file" data-id="${esc(a.id)}">Edit</button>` : ""}</div>`;
    });
    const add = data.allow_edits
      ? `<div class="two"><label>Add a file as<select class="kind">${KINDS.map(([k, label]) => `<option value="${k}">${label}</option>`).join("")}</select></label>
          <label>File<input type="file" data-item="${esc(item.id)}"></label></div>
         <button type="button" class="act" data-action="add-link" data-id="${esc(item.id)}">Add a web link</button>`
      : "";
    return `<h4>${data.allow_edits ? "Documents and photos" : "Documents"}</h4>${rows.length ? `<div class="dialog-list">${rows.join("")}</div>` : ""}${add}`;
  }

  _itemMaintenance(data, item) {
    const rows = data.maintenance.filter((m) => m.item_id === item.id).map((m) => this._maintenanceRow(data, m));
    return rows.length ? `<h4>Maintenance</h4><div class="dialog-list">${rows.join("")}</div>` : "";
  }

  // Going elsewhere from a dialog would throw away what was typed
  _unsaved() {
    if (!this._dirty || !this._dialog.open) return false;
    this._toast("Save or cancel your changes first");
    return true;
  }

  _confirm(title, text, run) {
    this._open(title, `<p>${esc(text)}</p>`, run, "Delete");
  }

  async _download(attachmentId) {
    const path = `/api/homebox_ha/${this._data.entry_id}/file/${this._item.id}/${attachmentId}`;
    try {
      // A signed address also works where the app hands downloads to the system
      const signed = await this._hass.callWS({ type: "auth/sign_path", path, expires: 60 });
      this._save(signed.path, "");
    } catch (err) {
      this._toast(err?.message || String(err));
    }
  }

  _save(href, name) {
    const a = document.createElement("a");
    a.href = href;
    a.download = name;
    this.shadowRoot.appendChild(a);
    a.click();
    a.remove();
  }

  _fileDialog(attachmentId) {
    const item = this._item;
    const a = item.attachments.find((x) => x.id === attachmentId);
    const back = async (ok) => {
      if (!ok) return false;
      await this._editItem(item.id);
      return "keep";
    };
    this._open(
      "Edit file",
      `<label>Title<input name="title" value="${esc(a.title || "File")}" required></label>
       <label>Kind<select name="kind">${KINDS.map(([k, label]) => `<option value="${k}" ${k === a.type ? "selected" : ""}>${label}</option>`).join("")}</select></label>
       <label class="check"><input type="checkbox" name="primary" ${a.primary ? "checked" : ""}>Main photo</label>
       <button type="button" class="act danger" data-action="delete-file" data-id="${esc(a.id)}">Delete file</button>`,
      async (form) =>
        back(await this._do("save_attachment", { item_id: item.id, attachment_id: a.id, title: form.get("title"), kind: form.get("kind"), primary: form.has("primary") }, "Saved"))
    );
  }

  _placeDialog(id) {
    const data = this._data;
    const place = data.locations.find((l) => l.id === id);
    const inside = place ? this._within(data, place.id) : new Set();
    const parents = data.locations.filter((l) => !inside.has(l.id));
    const types = data.location_types;
    const type = place?.type_id || types.find((t) => t.name === "Location")?.id;
    this._open(
      place ? `Edit ${place.name}` : "Add room or tub",
      `<label>Name<input name="name" value="${esc(place?.name)}" required></label>
       <label>Type<select name="type">${this._options(types, type, null)}</select></label>
       <label>Inside<select name="parent">${this._options(parents, place?.parent, "Nothing (top level)", "path")}</select></label>
       ${place ? `<div class="actions"><button type="button" class="act danger" data-action="delete-place" data-id="${esc(place.id)}">Delete</button>
         <button type="button" class="act" data-action="qr" data-id="${esc(place.id)}">QR label</button></div>` : ""}`,
      (form) =>
        this._do("save_location", { ...(place && { location_id: place.id }), name: form.get("name").trim(), parent_id: form.get("parent"), type_id: form.get("type") }, "Saved")
    );
  }

  _maintenanceDialog(id) {
    const m = this._data.maintenance.find((x) => x.id === id);
    this._open(
      "Edit maintenance",
      `<label>Task<input name="name" value="${esc(m.name)}" required></label>
       <label>Due<input name="scheduled" type="date" value="${esc(m.scheduled)}"></label>
       <label>Done<input name="completed" type="date" value="${esc(m.completed)}"></label>
       <label>Cost<input name="cost" type="number" step="any" min="0" value="${esc(m.cost)}"></label>
       <label>Notes<textarea name="description" rows="2">${esc(m.description)}</textarea></label>
       <button type="button" class="act danger" data-action="delete-maintenance" data-id="${esc(m.id)}">Delete entry</button>`,
      (form) =>
        this._do("save_maintenance", { maintenance_id: m.id, name: form.get("name"), description: form.get("description"), scheduled: form.get("scheduled"), completed: form.get("completed"), cost: Number(form.get("cost") || 0) }, "Saved")
    );
  }

  _tagsDialog() {
    const rows = this._data.tags
      .slice()
      .sort((a, b) => a.name.localeCompare(b.name))
      .map((t) => `<div class="row"><span class="item"><span class="grow">${esc(t.name)}</span></span><button type="button" class="act" data-action="edit-tag" data-id="${esc(t.id)}">Edit</button></div>`);
    this._open("Tags", `<div class="dialog-list">${rows.join("")}</div><button type="button" class="act" data-action="edit-tag">Add a tag</button>`);
  }

  _tagDialog(id) {
    const tag = this._data.tags.find((t) => t.id === id);
    this._open(
      tag ? "Edit tag" : "Add a tag",
      `<label>Name<input name="name" value="${esc(tag?.name)}" required></label>
       <label>Colour<input name="color" type="color" value="${esc(tag?.color || "#1b8fa3")}"></label>
       ${tag ? `<button type="button" class="act danger" data-action="delete-tag" data-id="${esc(tag.id)}">Delete tag</button>` : ""}`,
      async (form) => {
        const ok = await this._do("save_tag", { ...(tag && { tag_id: tag.id }), name: form.get("name").trim(), color: form.get("color") }, "Saved");
        if (!ok) return false;
        this._tagsDialog();
        return "keep";
      }
    );
  }

  // --------------------------------------------------------------- scanning

  // The Companion app has its own scanner, which also works over plain http.
  // Its answers arrive as commands, which Home Assistant's frontend handles
  // itself, so we listen alongside that handler and leave it in charge.
  _nativeScanner() {
    const external = this._hass?.auth?.external;
    if (!external?.config?.hasBarCodeScanner) return null;
    if (!external.__homeboxScan) {
      const previous = external._commandHandler;
      if (!previous) return null;
      const hook = (external.__homeboxScan = { on: null });
      external.addCommandHandler((message) => {
        const handled = previous(message);
        if (String(message.command).startsWith("bar_code/")) hook.on?.(message);
        return handled;
      });
    }
    return external;
  }

  _scan() {
    if (this._unsaved()) return;
    const external = this._nativeScanner();
    if (!external) return this._scanDialog();
    this._external = external;
    external.__homeboxScan.on = ({ command, payload }) => {
      if (command !== "bar_code/scan_result" && command !== "bar_code/aborted") return;
      external.__homeboxScan.on = null;
      external.fireMessage({ type: "bar_code/close" });
      if (command === "bar_code/scan_result") this._lookup(payload.rawValue);
      else if (payload.reason === "alternative_options") this._scanDialog(false);
    };
    if (this._dialog.open) this._dialog.close();
    external.fireMessage({
      type: "bar_code/scan",
      payload: {
        title: "Scan a code",
        description: "A Homebox label or a product barcode",
        alternative_option_label: "Type it or use a photo",
      },
    });
  }

  _scanDialog(live = true) {
    // Browsers only hand out the camera to https pages (and localhost)
    const camera = live && window.isSecureContext && !!navigator.mediaDevices?.getUserMedia;
    this._open(
      "Scan a code",
      `${camera ? `<video class="camera" muted autoplay playsinline></video>` : ""}
       <p class="sub scan-status" role="status">${camera ? "Point the camera at a QR code or barcode." : live ? "Live scanning needs https. Take a photo of the code, or type it." : "Take a photo of the code, or type it."}</p>
       <label>Photo of the code<input class="scan-photo" type="file" accept="image/*" capture="environment"></label>
       <div class="scan-row"><label>Or type it<input class="scan-code" name="code" autocomplete="off" autocapitalize="off" spellcheck="false"></label>
         <button class="act solid">Find</button></div>`,
      null
    );
    const dialog = this._dialog;
    dialog.querySelector("form").addEventListener("submit", () => {
      const code = dialog.querySelector(".scan-code").value.trim();
      if (code) this._lookup(code);
    });
    dialog.querySelector(".scan-photo").addEventListener("change", (e) => this._readPhoto(e.target));
    if (camera) this._startCamera();
  }

  _scanStatus(text) {
    const status = this._dialog.querySelector(".scan-status");
    if (status) status.textContent = text;
  }

  _decoder() {
    const version = new URL(import.meta.url).search;
    return import(`./scanner.js${version}`).then((m) => m.decoder());
  }

  async _startCamera() {
    const video = this._dialog.querySelector("video.camera");
    const run = this._cameraRun;
    const stopped = () => run !== this._cameraRun;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 } },
      });
      if (stopped()) return stream.getTracks().forEach((t) => t.stop());
      this._stream = stream;
      video.srcObject = stream;
      await video.play();
      const reader = await this._decoder();
      let turn = false;
      let last = null;
      while (!stopped()) {
        await new Promise((resolve) => setTimeout(resolve, 150));
        if (stopped() || !video.videoWidth) continue;
        const found = reader.frame(video, (turn = !turn));
        if (!found) continue;
        // Some barcodes carry no check digit, so want to see those twice
        if (found.weak && found.text !== last) {
          last = found.text;
          continue;
        }
        this._stopCamera();
        return this._lookup(found.text);
      }
    } catch {
      if (stopped()) return;
      this._stopCamera();
      video.hidden = true;
      this._scanStatus("Couldn't use the camera. Take a photo of the code, or type it.");
    }
  }

  _stopCamera() {
    this._cameraRun = (this._cameraRun || 0) + 1;
    this._stream?.getTracks().forEach((t) => t.stop());
    this._stream = null;
  }

  async _readPhoto(input) {
    const file = input.files[0];
    if (!file) return;
    this._scanStatus("Reading the photo…");
    const url = URL.createObjectURL(file);
    let text = null;
    try {
      const image = new Image();
      image.src = url;
      await image.decode();
      text = await (await this._decoder()).photo(image);
    } catch (err) {
      console.warn("Couldn't read the photo", err);
    } finally {
      URL.revokeObjectURL(url);
    }
    input.value = ""; // so the same picture can be chosen again
    // Closed or replaced while we were reading
    if (!input.isConnected || !this._dialog.open) return;
    if (text) return this._lookup(text);
    this._scanStatus("No code found. Try closer, flatter and in good light, or type it.");
  }

  async _lookup(code) {
    let result;
    try {
      result = await this._call("scan", { code });
    } catch (err) {
      return this._toast(err?.message || String(err));
    }
    this._stopCamera();
    const { matches } = result;
    if (matches.length === 1) return this._showMatch(matches[0]);
    if (matches.length) {
      const items = [...this._data.items, ...this._data.archived];
      const rows = matches.map((m) => {
        const item = items.find((i) => i.id === m.id);
        return `<div class="row"><button type="button" class="item" data-action="scan-open" data-id="${esc(m.id)}">
          <span class="grow">${esc(item?.name || "Item")}<div class="sub">${esc(item ? this._locationName(item.location_id) : "")}</div></span></button></div>`;
      });
      return this._open(`${matches.length} items match`, `<div class="dialog-list">${rows.join("")}</div>`);
    }
    const add = !result.label && this._data.allow_edits;
    this._open(
      "Nothing found",
      result.label
        ? `<p>This label is for something that isn't in Homebox any more, or is in another Homebox.</p>`
        : `<p class="grow">Nothing in ${esc(this._data.title)} matches <strong>${esc(result.code)}</strong>.</p>`,
      add &&
        (async () => {
          await this._editItem(undefined, result.code);
          return "keep";
        }),
      "Add a new item"
    );
  }

  _showMatch({ kind, id, entry_id }) {
    if (entry_id !== this._data.entry_id) {
      this._selected = entry_id;
      this._devices = null;
      this._render();
    }
    if (kind === "item") return this._viewItem(id);
    if (this._dialog.open) this._dialog.close();
    this._filter = { search: "", location: id, tag: "" };
    return this._go({ tab: "items" });
  }

  // --------------------------------------------------------------- QR labels

  _labelInfo(id) {
    const data = this._data;
    const place = data.locations.find((l) => l.id === id);
    if (place) return { id, name: place.name, under: place.path };
    const item = data.items.find((i) => i.id === id) || (this._item?.id === id && this._item);
    return { id, name: item?.name || "Item", under: item?.location_id ? this._locationName(item.location_id) : item?.location?.name || "" };
  }

  _qrUrl(id) {
    return `/api/homebox_ha/${this._data.entry_id}/qr/${id}`;
  }

  _qrDialog(id) {
    const info = this._labelInfo(id);
    this._open(
      info.name,
      `<img class="qr" alt="QR code"><p class="sub">${esc(info.under)}</p>`,
      async () => {
        await this._labelSheet([info]);
        return "keep";
      },
      "Download label"
    );
    const img = this._dialog.querySelector(".qr");
    this._photo_url(this._qrUrl(id)).then((src) => src && (img.src = src));
  }

  _sheetDialog() {
    this._open(
      "QR labels",
      `<p class="sub">Choose what to print. You get one picture with all the labels on it.</p>
       ${this._data.locations.map((l) => `<label class="check"><input type="checkbox" name="place" value="${esc(l.id)}">${esc(l.path)}</label>`).join("")}`,
      async (form) => {
        const ids = form.getAll("place");
        if (!ids.length) return this._toast("Choose at least one") && false;
        if (ids.length > 60) return this._toast("Choose 60 or fewer at a time") && false;
        await this._labelSheet(ids.map((i) => this._labelInfo(i)));
        return true;
      },
      "Download"
    );
  }

  async _labelSheet(labels) {
    const [w, h] = [400, 480];
    const canvas = document.createElement("canvas");
    canvas.width = w * Math.min(labels.length, 3);
    canvas.height = h * Math.ceil(labels.length / 3);
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.textAlign = "center";
    for (const [n, label] of labels.entries()) {
      const src = await this._photo_url(this._qrUrl(label.id));
      if (!src) return this._toast("Couldn't make a QR code");
      const img = new Image();
      img.src = src;
      await img.decode();
      const x = (n % 3) * w;
      const y = Math.floor(n / 3) * h;
      ctx.drawImage(img, x + 40, y + 20, 320, 320);
      ctx.fillStyle = "#000";
      ctx.font = "bold 34px sans-serif";
      ctx.fillText(label.name, x + w / 2, y + 392, w - 30);
      ctx.font = "20px sans-serif";
      if (label.under !== label.name) ctx.fillText(label.under, x + w / 2, y + 430, w - 30);
      ctx.strokeStyle = "#bbb";
      ctx.strokeRect(x, y, w, h);
    }
    this._save(canvas.toDataURL("image/png"), "homebox-labels.png");
  }

  async _upload(input) {
    const file = input.files[0];
    if (!file) return;
    const body = new FormData();
    body.append("kind", this._dialog.querySelector(".kind").value);
    body.append("file", file);
    const response = await this._hass.fetchWithAuth(
      `/api/homebox_ha/${this._data.entry_id}/upload/${input.dataset.item}`,
      { method: "POST", body }
    );
    input.value = "";
    if (!response.ok) return this._toast((await response.json().catch(() => ({}))).message || "Upload failed (25 MB limit)");
    this._toast("File added");
    if (!this._dirty) this._editItem(input.dataset.item);
  }

  _action(action, set) {
    const data = this._data;
    if (action === "tab") return this._go({ tab: set.tab });
    if (action === "back") return this._back();
    if (action === "close") return this._dialog.close();
    if (action === "mode") return this._setMode(set.mode);
    if (action === "settings") return this._view.tab === "settings" || this._unsaved() ? undefined : this._go({ tab: "settings" });
    if (!data) return;
    if (action === "open-device") {
      if (this._unsaved()) return;
      if (this._dialog.open) this._dialog.close();
      history.pushState(null, "", `/config/devices/device/${encodeURIComponent(set.id)}`);
      return window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    }
    if (action === "scan") return this._scan();
    if (action === "scan-open") return this._showMatch({ kind: "item", id: set.id, entry_id: data.entry_id });
    if (action === "refresh") return this._do("refresh", {}, "Refreshed");
    // The editor lists maintenance, whose rows open the item: keep what was typed
    if (action === "item") return this._unsaved() ? undefined : this._viewItem(set.id);
    if (action === "edit-item") return this._editItem(set.id);
    if (action === "add") return this._editItem();
    if (action === "more") {
      this._limit += PAGE;
      return this._renderResults();
    }
    if (action === "place") {
      this._filter = { search: "", location: set.id, tag: "" };
      return this._go({ tab: "items" });
    }
    if (action === "complete")
      return this._open("Mark as done", `<label>Cost<input name="cost" type="number" step="any" min="0" value="0"></label>`,
        (form) => this._do("complete_maintenance", { maintenance_id: set.id, cost: Number(form.get("cost") || 0) }, "Done"), "Mark done");
    if (action === "schedule")
      return this._open("Schedule maintenance",
        `<label>Task<input name="name" required></label><label>Date<input name="date" type="date" value="${today()}" required></label>
         <label>Notes<textarea name="description" rows="2"></textarea></label>`,
        (form) => this._do("add_maintenance", { item_id: set.id, name: form.get("name"), date: form.get("date"), description: form.get("description") }, "Scheduled"));
    if (action === "unlink") return this._do("link", { item_id: set.item, device_id: null }, "Unlinked");
    if (action === "ignore") return this._do("ignore", { device_id: set.id, ignored: !!set.ignored });
    if (action === "ignored") {
      this._showIgnored = !this._showIgnored;
      return this._render();
    }
    if (action === "add-field") {
      this._dirty = true;
      return this._dialog.querySelector(".new-fields").insertAdjacentHTML("beforeend",
        `<div class="fields new-field"><input placeholder="Field name" aria-label="Field name"><input placeholder="Value" aria-label="Value"></div>`);
    }
    if (action === "download") return this._download(set.id);
    if (["qr", "edit-file", "add-link", "delete-item", "edit-maintenance"].includes(action) && this._unsaved()) return;
    if (action === "qr") return this._qrDialog(set.id);
    if (action === "labels") return this._sheetDialog();
    if (action === "add-place") return this._placeDialog();
    if (action === "edit-place") return this._placeDialog(set.id);
    if (action === "edit-maintenance") return this._maintenanceDialog(set.id);
    if (action === "tags") return this._tagsDialog();
    if (action === "edit-tag") return this._tagDialog(set.id);
    if (action === "edit-file") return this._fileDialog(set.id);
    if (action === "add-link") {
      const item = this._item;
      return this._open("Add a web link",
        `<label>Title<input name="title" required></label><label>Address<input name="url" type="url" placeholder="https://" required></label>
         <label>Kind<select name="kind">${KINDS.map(([k, label]) => `<option value="${k}" ${k === "manual" ? "selected" : ""}>${label}</option>`).join("")}</select></label>`,
        async (form) => {
          if (!(await this._do("add_link", { item_id: item.id, title: form.get("title"), url: form.get("url"), kind: form.get("kind") }, "Added"))) return false;
          await this._editItem(item.id);
          return "keep";
        }, "Add");
    }
    if (action === "delete-item")
      return this._confirm("Delete this item?", "Its photos, documents and maintenance history go with it. This can't be undone.",
        () => this._do("delete_item", { item_id: set.id }, "Deleted"));
    if (action === "delete-place")
      return this._confirm("Delete this place?", "Only an empty room or tub can be deleted. This can't be undone.",
        () => this._do("delete_location", { location_id: set.id }, "Deleted"));
    if (action === "delete-maintenance")
      return this._confirm("Delete this entry?", "This can't be undone.",
        () => this._do("delete_maintenance", { maintenance_id: set.id }, "Deleted"));
    if (action === "delete-tag")
      return this._confirm("Delete this tag?", "It is removed from every item that has it. The items stay.",
        () => this._do("delete_tag", { tag_id: set.id }, "Deleted"));
    if (action === "delete-file") {
      const item = this._item;
      return this._confirm("Delete this file?", "This can't be undone.",
        () => this._do("delete_attachment", { item_id: item.id, attachment_id: set.id }, "Deleted"));
    }
    if (action === "pick") {
      this._picked = set.id;
      this._dialog.querySelectorAll(".pick").forEach((b) => b.setAttribute("aria-pressed", b.dataset.id === set.id));
      return;
    }
    if (action === "link") return this._linkDialog(set.id);
    if (action === "import") return this._importDialog(set.id);
    if (action === "areas")
      return this._open("Create locations",
        this._devices.missing_areas.map((a) => `<label class="check"><input type="checkbox" name="area" value="${esc(a)}">${esc(a)}</label>`).join(""),
        (form) => (form.getAll("area").length ? this._do("create_locations", { names: form.getAll("area") }, "Created") : true), "Create");
  }

  _linkDialog(deviceId) {
    const device = this._devices.devices.find((d) => d.id === deviceId);
    this._picked = device.matches[0] || "";
    this._open(
      `Link ${device.name}`,
      `<input type="search" class="link-search" aria-label="Search items" placeholder="Name, maker, model or room" autocomplete="off">
       <div class="dialog-list picks"></div>
       <p class="sub">Blank maker, model and serial fields are filled from the device. Nothing already there is changed.</p>`,
      async () => {
        if (!this._picked) return this._toast("Choose an item") && false;
        return this._do("link", { item_id: this._picked, device_id: deviceId }, "Linked");
      },
      "Link"
    );
    const search = this._dialog.querySelector(".link-search");
    search.addEventListener("input", () => this._renderPicks(device, search.value));
    // Enter searches; it must not link whatever happens to be chosen
    search.addEventListener("keydown", (e) => e.key === "Enter" && e.preventDefault());
    this._renderPicks(device, "");
  }

  _renderPicks(device, query) {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const rank = (i) => (device.matches.includes(i.id) ? device.matches.indexOf(i.id) : device.matches.length);
    const found = this._data.items
      .filter((i) => {
        const text = `${i.name} ${i.manufacturer} ${i.model} ${i.serial} ${this._locationName(i.location_id)}`.toLowerCase();
        return words.every((w) => text.includes(w));
      })
      .sort((a, b) => !!a.device_id - !!b.device_id || rank(a) - rank(b) || a.name.localeCompare(b.name));
    // What can't be seen can't be linked
    if (!found.slice(0, PICKS).some((i) => i.id === this._picked)) this._picked = "";
    const rows = found.slice(0, PICKS).map((i) => {
      const about = [this._locationName(i.location_id), i.manufacturer, i.model].filter(Boolean).join(" · ");
      const note = i.device_id ? "Linked to another device" : device.matches.includes(i.id) ? "Likely match" : "";
      return `<div class="row"><button type="button" class="item pick" data-action="pick" data-id="${esc(i.id)}" aria-pressed="${i.id === this._picked}" ${i.device_id ? "disabled" : ""}>
        <span class="grow">${esc(i.name)}<div class="sub">${esc(about)}${note ? ` · ${note}` : ""}</div></span></button></div>`;
    });
    if (found.length > PICKS) rows.push(`<div class="empty">${found.length - PICKS} more. Keep typing to narrow it down.</div>`);
    this._dialog.querySelector(".picks").innerHTML = rows.join("") || `<div class="empty">No items match.</div>`;
  }

  _importDialog(deviceId) {
    const device = this._devices.devices.find((d) => d.id === deviceId);
    const match = this._data.locations.find((l) => l.name.toLowerCase() === device.area.toLowerCase());
    const auto = device.area ? `<option value="">${esc(device.area)}${match ? "" : " (new location)"}</option>` : "";
    this._open(
      `Add ${device.name}`,
      `<label>Location<select name="location" ${device.area ? "" : "required"}>${auto || `<option value="">Choose a location</option>`}
        ${this._options(this._data.locations, null, null, "path")}</select></label>`,
      (form) => this._do("import", { device_id: deviceId, ...(form.get("location") && { location_id: form.get("location") }) }, "Added"),
      "Add"
    );
  }

  _toast(message) {
    const toast = this._toastEl;
    if (!toast) return true;
    // A modal dialog sits above the page, so the message has to live inside it
    (this._dialog.open ? this._dialog : this.shadowRoot).appendChild(toast);
    toast.textContent = message;
    toast.hidden = false;
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => (toast.hidden = true), 4000);
    return true;
  }
}


customElements.define("homebox-ha-panel", HomeboxPanel);
