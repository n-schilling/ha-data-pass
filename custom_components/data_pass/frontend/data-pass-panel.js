// Data Pass panel: skeleton of a page in the sidebar, for administrators only.
//
// The page is built as STANDARD.md §7 describes it (reference: BLE Floorplan):
// Home Assistant's frame for pages with tabs (hass-tabs-subpage), with the
// page's areas as tabs in the header, at the bottom on a narrow screen; the
// pages of an area as Home Assistant's tabs (ha-tab-group) below it. A page
// with a single area has no tabs; its header shows the integration's icon and
// name instead. At the end of the header: the stamp, refresh and the button to
// Home Assistant's page of the integration. Explanations sit behind an (i)
// (ha-icon-button with ha-tooltip), errors read one line by their kind,
// numbers follow the number format of the user's profile. Colours, fonts and
// spacing only through Home Assistant's variables.

const DOMAIN = "data_pass";
const PANEL_PATH = "/data-pass";
// Home Assistant's own page of the integration, behind the button at the end of the header
const INTEGRATION_PATH = `/config/integrations/integration/${DOMAIN}`;
// The integration's icon from its own brand folder, served by Home Assistant's
// brands API. An <img> sends no login, so the URL carries the brands access
// token; Home Assistant changes it every 30 minutes and accepts the last two.
const BRAND_PATH = `/api/brands/integration/${DOMAIN}`;
const BRAND_TOKEN_AGE = 20 * 60000;

if (!customElements.get("data-pass-panel")) {
  const MDI = {
    refresh: "M17.65,6.35C16.2,4.9 14.21,4 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20C15.73,20 18.84,17.45 19.73,14H17.65C16.83,16.33 14.61,18 12,18A6,6 0 0,1 6,12A6,6 0 0,1 12,6C13.66,6 15.14,6.69 16.22,7.78L13,11H20V4L17.65,6.35Z",
    // mdi:cog-outline
    integration: "M12,8A4,4 0 0,1 16,12A4,4 0 0,1 12,16A4,4 0 0,1 8,12A4,4 0 0,1 12,8M12,10A2,2 0 0,0 10,12A2,2 0 0,0 12,14A2,2 0 0,0 14,12A2,2 0 0,0 12,10M10,22C9.75,22 9.54,21.82 9.5,21.58L9.13,18.93C8.5,18.68 7.96,18.34 7.44,17.94L4.95,18.95C4.73,19.03 4.46,18.95 4.34,18.73L2.34,15.27C2.21,15.05 2.27,14.78 2.46,14.63L4.57,12.97L4.5,12L4.57,11L2.46,9.37C2.27,9.22 2.21,8.95 2.34,8.73L4.34,5.27C4.46,5.05 4.73,4.96 4.95,5.05L7.44,6.05C7.96,5.66 8.5,5.32 9.13,5.07L9.5,2.42C9.54,2.18 9.75,2 10,2H14C14.25,2 14.46,2.18 14.5,2.42L14.87,5.07C15.5,5.32 16.04,5.66 16.56,6.05L19.05,5.05C19.27,4.96 19.54,5.05 19.66,5.27L21.66,8.73C21.79,8.95 21.73,9.22 21.54,9.37L19.43,11L19.5,12L19.43,13L21.54,14.63C21.73,14.78 21.79,15.05 21.66,15.27L19.66,18.73C19.54,18.95 19.27,19.04 19.05,18.95L16.56,17.95C16.04,18.34 15.5,18.68 14.87,18.93L14.5,21.58C14.46,21.82 14.25,22 14,22H10M11.25,4L10.88,6.61C9.68,6.86 8.62,7.5 7.85,8.39L5.44,7.35L4.69,8.65L6.8,10.2C6.4,11.37 6.4,12.64 6.8,13.8L4.68,15.36L5.43,16.66L7.86,15.62C8.63,16.5 9.68,17.14 10.87,17.38L11.24,20H12.76L13.13,17.39C14.32,17.14 15.37,16.5 16.14,15.62L18.57,16.66L19.32,15.36L17.2,13.81C17.6,12.64 17.6,11.37 17.2,10.2L19.31,8.65L18.56,7.35L16.15,8.39C15.38,7.5 14.32,6.86 13.12,6.62L12.75,4H11.25Z",
    // mdi:information-outline, the (i)
    info: "M11,9H13V7H11M12,20C7.59,20 4,16.41 4,12C4,7.59 7.59,4 12,4C16.41,4 20,7.59 20,12C20,16.41 16.41,20 12,20M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2M11,17H13V11H11V17Z",
    // mdi:view-dashboard-outline, the icon of the one area of the skeleton
    overview: "M19,5V7H15V5H19M9,5V11H5V5H9M19,13V19H15V13H19M9,17V19H5V17H9M21,3H13V9H21V3M11,3H3V13H11V3M21,11H13V21H21V11M11,15H3V21H11V15Z",
  };

  // The areas of the page and their pages: area, icon, text, pages (page, text).
  // At most five areas (the bottom bar on a phone has room for five). With one
  // area there are no tabs; with one page in an area no tabs below the header.
  const AREAS = [
    ["overview", "overview", "tabOverview", [["overview", "tabOverview"]]],
  ];
  const areaOf = (page) => AREAS.find((a) => a[3].some(([p]) => p === page)) || AREAS[0];

  const TEXTS = {
    en: {
      title: "Data Pass", tabOverview: "Overview", refresh: "Refresh", integration: "Integration in Home Assistant",
      info: "Explanation", asOf: "As of {t}", about: "Data Pass {version}", aboutCommit: "Data Pass {version} · commit {commit}",
      errDetail: "Message", e_not_loaded: "Data Pass is not set up.", e_not_found: "This is gone meanwhile. Refresh and try again.",
      e_invalid_format: "The input does not fit.", e_unauthorized: "This needs an administrator.",
      e_other: "That did not work. Please try again.",
    },
    de: {
      title: "Data Pass", tabOverview: "Übersicht", refresh: "Aktualisieren", integration: "Integration in Home Assistant",
      info: "Erklärung", asOf: "Stand {t}", about: "Data Pass {version}", aboutCommit: "Data Pass {version} · Commit {commit}",
      errDetail: "Meldung", e_not_loaded: "Data Pass ist nicht eingerichtet.", e_not_found: "Das gibt es inzwischen nicht mehr. Aktualisieren und erneut versuchen.",
      e_invalid_format: "Die Eingabe passt nicht.", e_unauthorized: "Dafür braucht es einen Administrator.",
      e_other: "Das hat nicht geklappt. Bitte erneut versuchen.",
    },
  };

  const esc = (text) =>
    String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  // Numbers as Home Assistant writes them: the number format of the user's profile
  const numberLocale = (hass) => {
    const format = hass?.locale?.number_format;
    if (format === "system") return undefined;
    return { comma_decimal: "en-US", decimal_comma: "de", space_comma: "fr", none: "en-US" }[format] ||
      hass?.locale?.language || hass?.language || "en";
  };
  // A number for reading, with d decimals
  const formatNumber = (hass, v, d = 1) => (Number.isFinite(v)
    ? v.toLocaleString(numberLocale(hass), { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: hass?.locale?.number_format !== "none" })
    : "–");
  // A number in a text field, and back: typing takes a point or a comma
  const fieldNumber = (hass, v) => (Number.isFinite(v) ? v.toLocaleString(numberLocale(hass), { useGrouping: false, maximumFractionDigits: 3 }) : "");
  const numOrNull = (v) => {
    const n = parseFloat(String(v).replace(",", "."));
    return Number.isFinite(n) ? n : null;
  };

  const STYLE = `
    /* The panel's own container has no height of its own: the page takes the window */
    :host { display: block; height: 100vh; height: 100dvh; background: var(--primary-background-color);
      color: var(--primary-text-color); font-family: var(--ha-font-family-body, Roboto, Noto, sans-serif);
      font-size: var(--ha-font-size-m, 14px); line-height: 1.5; -webkit-font-smoothing: antialiased; }
    * { box-sizing: border-box; }
    hass-tabs-subpage { height: 100%; }
    .head { display: flex; align-items: center; gap: 12px; min-width: 0; }
    .brand { flex: none; width: 24px; height: 24px; object-fit: contain; }
    .name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .actions { display: flex; align-items: center; }
    .stamp { color: var(--secondary-text-color); font-size: var(--ha-font-size-m, 14px); white-space: nowrap; margin-inline-end: 4px; font-variant-numeric: tabular-nums; }
    @media (max-width: 600px) { .stamp { display: none; } }
    #refresh.spin { animation: spin 1s linear infinite; }
    @keyframes spin { to { transform: rotate(360deg); } }
    .page { display: flex; flex-direction: column; min-height: 100%; }
    .subtabs { flex: none; padding: 0 16px; }
    .sheet { width: 100%; max-width: 860px; margin: 0 auto; padding: 16px; display: flex; flex-direction: column; gap: 16px; }
    .narrow .sheet { padding: 8px; gap: 8px; }
    /* The title of a card as Home Assistant draws it, with room for the (i) at its end */
    .card-header { display: flex; align-items: center; gap: 4px; margin: 0; padding: 12px 8px 12px 16px; min-height: 48px;
      color: var(--ha-card-header-color, var(--primary-text-color)); font-size: var(--ha-card-header-font-size, var(--ha-font-size-2xl, 24px));
      font-weight: var(--ha-font-weight-normal, 400); line-height: var(--ha-line-height-condensed, 1.2); }
    .card-header ha-icon-button.help { margin-inline-start: auto; }
    .card-content { padding: 0 16px 16px; }
    ha-icon-button.help { --mdc-icon-size: 18px; --ha-icon-button-size: 32px; color: var(--secondary-text-color); flex: none; }
    ha-tooltip { --max-width: min(360px, 90vw); }
    .alertact { display: flex; align-items: center; gap: 4px; }
    /* Name and version at the bottom, centred */
    .about { text-align: center; color: var(--secondary-text-color); font-size: var(--ha-font-size-s, 12px); padding: 8px 0 24px; }
  `;

  class Panel extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._tab = AREAS[0][3][0][0];
      this._about = null;
      this._loadedAt = null;
      this._pending = 0;
      this._note = null;
      this._frameKey = null;
      this._hid = 0;
      this._bindOnce();
    }

    set hass(hass) {
      const first = !this._hass;
      this._hass = hass;
      for (const el of this.shadowRoot.querySelectorAll("hass-tabs-subpage, ha-form")) el.hass = hass;
      if (first) this._load();
      this._render();
    }

    set narrow(narrow) {
      this._narrow = narrow;
      this._render();
    }

    // The address: /<area>/<page>, an item ?key=…; an area alone goes to its first page
    set route(route) {
      const parts = (route?.path || "").split("/").filter(Boolean);
      const area = AREAS.find((a) => a[0] === parts[0]);
      const page = area?.[3].find(([p]) => p === parts[1])?.[0];
      if (!page) {
        const to = area || AREAS[0];
        this._go(`${to[0]}/${to[3][0][0]}`, true);
        return;
      }
      this._href = window.location.pathname + window.location.search;
      this._route = { prefix: PANEL_PATH, path: `/${area[0]}/${page}` };
      this._tab = page;
      this._key = new URLSearchParams(window.location.search).get("key");
      this._render();
    }

    connectedCallback() {
      // Home Assistant passes a new route only when the path changes: an address
      // that changes only its query is read here
      this._onLocation = () => {
        const { pathname, search } = window.location;
        if (!pathname.startsWith(`${PANEL_PATH}/`) || pathname + search === this._href) return;
        this.route = { prefix: PANEL_PATH, path: pathname.slice(PANEL_PATH.length) };
      };
      window.addEventListener("location-changed", this._onLocation);
      window.addEventListener("popstate", this._onLocation);
    }

    disconnectedCallback() {
      window.removeEventListener("location-changed", this._onLocation);
      window.removeEventListener("popstate", this._onLocation);
    }

    get _lang() {
      return this._hass?.language || "en";
    }

    get _texts() {
      return TEXTS[this._lang.split("-")[0]] || TEXTS.en;
    }

    _t(key, values = {}) {
      const text = this._texts[key] ?? TEXTS.en[key];
      return text.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? "");
    }

    // In-app navigation like Home Assistant's own links, no page reload
    _go(path, replace = false) {
      const url = path.startsWith("/") ? path : `${PANEL_PATH}/${path}`;
      if (replace) window.history.replaceState(null, "", url);
      else window.history.pushState(null, "", url);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace } }));
    }

    // Fetches the page's data over the WebSocket; refresh calls it again
    async _load() {
      if (!this._hass) return;
      this._pending += 1;
      this._busy();
      try {
        // The version comes from manifest.json at run time (async_get_integration),
        // the commit only on a test installation (scripts/deploy.sh writes BUILD)
        this._about = await this._hass.callWS({ type: `${DOMAIN}/about` });
        this._loadedAt = Date.now();
        this._note = null;
      } catch (err) {
        this._note = this._error(err);
      } finally {
        this._pending -= 1;
        this._busy();
      }
      this._render();
    }

    // ---- Building blocks ----

    // The (i): Home Assistant's icon button with its tooltip; a tap or Enter shows it, as hovering does
    _help(text) {
      if (!text) return "";
      const id = `help${++this._hid}`;
      return `<ha-icon-button class="help" id="${id}" path="${MDI.info}" label="${esc(this._t("info"))}"></ha-icon-button>` +
        `<ha-tooltip for="${id}" placement="top" trigger="hover click">${esc(text)}</ha-tooltip>`;
    }

    // A card, its title with an (i) when it has something to explain
    _card(title, body, help = "") {
      const head = title ? `<h1 class="card-header">${esc(title)}${this._help(help)}</h1>` : "";
      return `<ha-card>${head}<div class="card-content">${body}</div></ha-card>`;
    }

    // One line of state, the why behind its (i)
    _alert(kind, text, help = "") {
      const end = help ? `<span slot="action" class="alertact">${this._help(help)}</span>` : "";
      return `<ha-alert alert-type="${kind}">${esc(text)}${end}</ha-alert>`;
    }

    // An error of a call: one line by its kind, what Home Assistant said behind the (i)
    _error(err) {
      const text = (err?.code && this._texts[`e_${err.code}`]) || this._t("e_other");
      const said = err?.message || "";
      return { text, detail: said && said !== text ? `${this._t("errDetail")}: ${said}` : "" };
    }

    // The refresh button spins while a request is on its way
    _busy() {
      this.shadowRoot.getElementById("refresh")?.classList.toggle("spin", this._pending > 0);
    }

    // One listener each on the shadow root: the content under it is redrawn
    _bindOnce() {
      const root = this.shadowRoot;
      root.addEventListener("click", (e) => {
        const act = e.target.closest?.("[data-act]")?.dataset.act;
        if (act === "refresh") this._load();
        if (act === "integration") this._go(INTEGRATION_PATH);
      });
      // Home Assistant's tabs of the pages of an area
      root.addEventListener("wa-tab-show", (e) => {
        const page = e.detail?.name;
        if (e.target?.id === "subtabs" && page && page !== this._tab) this._go(`${areaOf(page)[0]}/${page}`);
      });
      // A token that ran out while the page stood open: fetch a new one, once per frame
      root.addEventListener("error", (e) => {
        if (e.target.id !== "brand" || e.target.dataset.retried) return;
        e.target.dataset.retried = "1";
        this._brandAt = 0;
        this._paintBrand();
      }, true);
    }

    // ---- Drawing ----

    _render() {
      if (!this._hass) return;
      const key = [this._tab, !!this._narrow, this._lang].join("|");
      if (key !== this._frameKey) {
        this._frameKey = key;
        this._frame();
      }
      this._hid = 0;
      this.shadowRoot.getElementById("sheet").innerHTML = (this._note ? this._alert("error", this._note.text, this._note.detail) : "") +
        this._content();
      const about = this._about;
      this.shadowRoot.getElementById("about").textContent = about
        ? this._t(about.commit ? "aboutCommit" : "about", { version: about.version, commit: about.commit })
        : "";
      // When the page last got its data
      this.shadowRoot.getElementById("stamp").textContent = this._loadedAt
        ? this._t("asOf", { t: new Date(this._loadedAt).toLocaleTimeString(this._lang, { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }) })
        : "";
      this._busy();
      this._paintBrand();
    }

    // The parts that stay while the page is open: Home Assistant's frame with the
    // areas as tabs (or icon and name with a single area), the pages of the area,
    // the sheet and the version line
    _frame() {
      const area = areaOf(this._tab);
      const many = AREAS.length > 1;
      const pages = area[3].length > 1
        ? `<ha-tab-group id="subtabs" class="subtabs">${area[3].map(([page, label]) =>
          `<ha-tab-group-tab slot="nav" panel="${page}"${page === this._tab ? " active" : ""}>${esc(this._t(label))}</ha-tab-group-tab>`).join("")}</ha-tab-group>`
        : "";
      this.shadowRoot.innerHTML = `
        <style>${STYLE}</style>
        <hass-tabs-subpage id="frame" main-page>
          ${many ? "" : `<div slot="header" class="head"><img class="brand" id="brand" alt="" width="24" height="24"><span class="name">${esc(this._t("title"))}</span></div>`}
          <div slot="toolbar-icon" class="actions"><span class="stamp" id="stamp"></span>
            <ha-icon-button id="refresh" data-act="refresh" label="${esc(this._t("refresh"))}" path="${MDI.refresh}"></ha-icon-button>
            <ha-icon-button id="integration" data-act="integration" label="${esc(this._t("integration"))}" path="${MDI.integration}"></ha-icon-button></div>
          <div class="page${this._narrow ? " narrow" : ""}">${pages}<div class="sheet" id="sheet"></div><div class="about" id="about"></div></div>
        </hass-tabs-subpage>`;
      const frame = this.shadowRoot.getElementById("frame");
      frame.hass = this._hass;
      frame.tabs = many ? AREAS.map(([id, ic, label]) => ({ path: `${PANEL_PATH}/${id}`, name: this._t(label), iconPath: MDI[ic] })) : [];
      frame.route = this._route || { prefix: PANEL_PATH, path: `/${area[0]}/${this._tab}` };
    }

    // The icon left of the name (single area); the dark variant falls back to the light one
    async _paintBrand() {
      if (!this._hass || !this.shadowRoot.getElementById("brand")) return;
      if (!this._brandToken || Date.now() - this._brandAt > BRAND_TOKEN_AGE) {
        if (!this._brandRequest) {
          this._brandRequest = this._hass.callWS({ type: "brands/access_token" })
            .then((r) => { this._brandToken = r.token; this._brandAt = Date.now(); })
            .catch(() => {})
            .finally(() => { this._brandRequest = null; });
        }
        await this._brandRequest;
      }
      const img = this.shadowRoot.getElementById("brand");
      if (!img || !this._brandToken) return;
      const name = `${BRAND_PATH}/${this._hass.themes?.darkMode ? "dark_" : ""}icon`;
      const query = `?token=${encodeURIComponent(this._brandToken)}&placeholder=no`;
      const src = `${name}.png${query}`;
      if (img.getAttribute("src") === src) return;
      img.srcset = `${name}@2x.png${query} 2x`;
      img.src = src;
    }

    // The content of the page in this._tab; numbers through formatNumber and
    // fieldNumber/numOrNull, explanations through _help, states through _alert
    _content() {
      return this._card(this._t("tabOverview"), "", "");
    }
  }

  // The number helpers, for the integration's own code
  Panel.numbers = { formatNumber, fieldNumber, numOrNull };

  customElements.define("data-pass-panel", Panel);
}
