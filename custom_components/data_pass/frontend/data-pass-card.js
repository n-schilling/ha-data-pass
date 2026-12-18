// Data Pass card: the basics of the integration for every user (STANDARD §7, the
// dashboard card). It only reads entities, changes nothing and uses none of the
// administrators' commands. Controls for what every user may operate on these
// entities anyway (media control) and a view with live data no entity holds are
// the two exceptions: STANDARD §7 says how.
//
// Skeleton from the repository template. Fill in: the keys in _data(), the parts
// in _view() with their order of importance, the options in DEFAULTS, the editor
// and both languages. The frame (finding entities, sizes, measuring, the editor's
// shape) stays as it is.
(() => {
  const DOMAIN = "data_pass";
  const TAG = "data-pass-card";
  const EDITOR = `${TAG}-editor`;
  // The card from most to least: what does not fit is left out in this order
  const SIZES = ["large", "medium", "small"];

  const TEXTS = {
    en: {
      name: "Data Pass",
      description: "The state of Data Pass at a glance.",
      title: "Data Pass",
      missing: "Data Pass is not set up.",
      problemOne: "1 sensor unreachable",
      problemMany: "{count} sensors unreachable",
      size: "Size",
      sizeAuto: "By the space the card gets",
      sizeSmall: "Small",
      sizeMedium: "Medium",
      sizeLarge: "Large",
      section: "What to show",
      show_summary: "Overall state",
      show_items: "Items",
      show_details: "Details of each item",
      show_problem: "Unreachable sensors",
    },
    de: {
      name: "Data Pass",
      description: "Der Zustand von Data Pass auf einen Blick.",
      title: "Data Pass",
      missing: "Data Pass ist nicht eingerichtet.",
      problemOne: "1 Sensor nicht erreichbar",
      problemMany: "{count} Sensoren nicht erreichbar",
      size: "Größe",
      sizeAuto: "Nach dem Platz, den die Karte bekommt",
      sizeSmall: "Klein",
      sizeMedium: "Mittel",
      sizeLarge: "Groß",
      section: "Was gezeigt wird",
      show_summary: "Gesamtzustand",
      show_items: "Einträge",
      show_details: "Details je Eintrag",
      show_problem: "Nicht erreichbare Sensoren",
    },
  };

  // What informs is on, what only matters in a problem or to an administrator is off
  const DEFAULTS = {
    size: "auto",
    show_summary: true,
    show_items: true,
    show_details: true,
    show_problem: false,
  };

  // The language of the last card that got its data, for the editor's labels
  let language = "en";
  const texts = (lang) => TEXTS[(lang || "en").split("-")[0]] || TEXTS.en;
  const fill = (text, values = {}) => text.replace(/\{(\w+)\}/g, (_, key) => String(values[key] ?? ""));
  const esc = (value) =>
    String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  const STYLE = `
    :host { display: block; height: 100%; }
    ha-card { height: 100%; box-sizing: border-box; overflow: hidden; padding: 14px 16px; }
    .content.fill { height: 100%; }
    .head { display: flex; align-items: center; gap: 8px; }
    .head ha-icon { color: var(--secondary-text-color); --mdc-icon-size: 20px; }
    .title { flex: 1; font-size: var(--ha-font-size-l); font-weight: var(--ha-font-weight-medium); min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .pill { font-size: var(--ha-font-size-s); padding: 2px 10px; border-radius: 999px; white-space: nowrap;
      background: rgba(var(--rgb-primary-text-color), 0.06); color: var(--secondary-text-color); }
    .row { display: flex; align-items: center; gap: 12px; padding: 8px 0; border-top: 1px solid var(--divider-color); cursor: pointer; }
    .head + .row, .head + .line { margin-top: 10px; }
    .who { flex: 1; min-width: 0; }
    .name { font-size: var(--ha-font-size-m); font-weight: var(--ha-font-weight-medium); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .detail { font-size: var(--ha-font-size-s); color: var(--secondary-text-color); }
    .line { padding-top: 10px; margin-top: 10px; border-top: 1px solid var(--divider-color); font-size: var(--ha-font-size-s); color: var(--secondary-text-color); }
    .line.problem { color: var(--warning-color); }
    .line ha-icon { --mdc-icon-size: 16px; margin-right: 6px; }
    .small { display: flex; align-items: center; gap: 10px; height: 100%; }
    .small ha-icon { color: var(--secondary-text-color); }
    .small .sub { font-size: var(--ha-font-size-s); color: var(--secondary-text-color); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .missing { color: var(--secondary-text-color); font-size: var(--ha-font-size-m); }
  `;

  class Card extends HTMLElement {
    static getStubConfig() {
      return {};
    }

    // Home Assistant's own editor for a form gets the stored configuration alone and
    // shows an option that is not in it as off; this one shows what the card does
    static getConfigElement() {
      return document.createElement(EDITOR);
    }

    // A field for every option, the parts in one expandable group
    static getConfigForm() {
      const t = texts(language);
      const bool = (name) => ({ name, selector: { boolean: {} } });
      return {
        schema: [
          { name: "title", selector: { text: {} } },
          {
            name: "size",
            selector: {
              select: {
                mode: "dropdown",
                options: [["auto", t.sizeAuto], ["small", t.sizeSmall], ["medium", t.sizeMedium], ["large", t.sizeLarge]].map(
                  ([value, label]) => ({ value, label }),
                ),
              },
            },
          },
          {
            type: "expandable",
            name: "parts",
            title: t.section,
            flatten: true,
            schema: ["show_summary", "show_items", "show_details", "show_problem"].map(bool),
          },
        ],
        computeLabel: (field) => texts(language)[field.name] ?? field.name,
      };
    }

    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._config = { ...DEFAULTS };
      this._key = null;
    }

    setConfig(config) {
      this._config = { ...DEFAULTS, ...config };
      this._key = null;
      this._render();
    }

    set hass(hass) {
      this._hass = hass;
      language = hass?.language || language;
      this._render();
    }

    // Home Assistant sets it: "grid" in a sections view, where the card has a fixed height
    set layout(layout) {
      this._layout = layout;
      this._key = null;
      this._render();
    }

    getCardSize() {
      return 3;
    }

    // As high as what it shows, until someone gives it fewer rows
    getGridOptions() {
      return { columns: 6, rows: "auto", min_columns: 3, min_rows: 1 };
    }

    connectedCallback() {
      this._observer = new ResizeObserver(() => {
        this._key = null;
        this._render();
      });
      this._observer.observe(this);
      // A tap on a row opens Home Assistant's own dialog of the entity: reading, no action
      this.shadowRoot.addEventListener("click", (event) => {
        const row = event.target.closest?.("[data-entity]");
        if (!row) return;
        this.dispatchEvent(
          new CustomEvent("hass-more-info", { detail: { entityId: row.dataset.entity }, bubbles: true, composed: true }),
        );
      });
      this._render();
    }

    disconnectedCallback() {
      this._observer?.disconnect();
    }

    get _t() {
      return texts(this._hass?.language);
    }

    // What the entities say, found by the integration's own translation keys so that
    // a renamed entity or another language changes nothing. Fill in the keys.
    _data() {
      const hass = this._hass;
      const own = Object.values(hass.entities || {}).filter((entry) => entry.platform === DOMAIN);
      const states = (key) =>
        own
          .filter((entry) => entry.translation_key === key)
          .map((entry) => hass.states[entry.entity_id])
          .filter(Boolean);
      const summary = states("summary")[0];
      if (!summary) return null;
      const problem = states("unreachable")[0];
      return {
        summary,
        items: states("item"),
        problem: problem?.state === "on" ? (problem.attributes.entities || []).length || 1 : 0,
      };
    }

    _render() {
      if (!this._hass || !this.isConnected) return;
      const data = this._data();
      const fixed = this._layout === "grid";
      const key = JSON.stringify([data, this._config, this._hass.language, fixed, this.clientWidth, this.clientHeight]);
      if (key === this._key) return;
      this._key = key;
      const root = this.shadowRoot;
      let card = root.querySelector("ha-card");
      if (!card) {
        // The frame stays: a new ha-card shows its content only once it has drawn
        // itself, so what is measured right after creating it would be nothing
        root.innerHTML = `<style>${STYLE}</style><ha-card><div class="content"></div></ha-card>`;
        card = root.querySelector("ha-card");
        card.updateComplete?.then(() => {
          this._key = null;
          this._render();
        });
      }
      const content = root.querySelector(".content");
      // Draws the card and says whether its content is higher than the card
      const draw = (html, whole = false) => {
        content.className = `content${whole ? " fill" : ""}`;
        content.innerHTML = html;
        const style = getComputedStyle(card);
        const room = card.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
        return content.scrollHeight > room + 1;
      };
      if (!data) {
        draw(`<div class="missing">${esc(this._t.missing)}</div>`);
        return;
      }
      const wanted = SIZES.includes(this._config.size) ? [this._config.size] : SIZES;
      for (const size of wanted) {
        const overflows = draw(this._view(data, size), size === "small");
        // Only a card with a fixed height can be too small for what it shows
        if (!fixed || !overflows) break;
      }
      // A second line that is cut off gives way to a shorter one. Measured beside the
      // line, to the fraction of a pixel: scrollWidth and clientWidth are whole
      // numbers and call a text that is a hair too wide a fit
      const line = content.querySelector(".sub[data-lines]");
      if (line) {
        const probe = document.createElement("span");
        probe.className = line.className;
        probe.style.cssText = "position: absolute; visibility: hidden; overflow: visible; width: auto; display: inline-block;";
        line.parentElement.appendChild(probe);
        const room = line.getBoundingClientRect().width;
        for (const text of JSON.parse(line.dataset.lines)) {
          line.textContent = text;
          probe.textContent = text;
          if (probe.getBoundingClientRect().width <= room) break;
        }
        probe.remove();
      }
    }

    // The card in one size. Every part asks its option first; a state reads as Home
    // Assistant writes it (formatEntityState), in the user's language and formats.
    _view(data, size) {
      const t = this._t;
      const c = this._config;
      const title = c.title || t.title;
      const state = (entity) => this._hass.formatEntityState?.(entity) ?? entity.state;
      const name = (entity) => entity.attributes.friendly_name || entity.entity_id;
      if (size === "small") {
        // The second line from most to least: the first that fits is shown
        const lines = [[c.show_summary ? state(data.summary) : "", c.show_items ? String(data.items.length) : ""].filter(Boolean).join(", ")];
        if (c.show_summary && c.show_items) lines.push(state(data.summary));
        return `<div class="small"><ha-icon icon="mdi:application"></ha-icon><div class="who"><div class="name">${esc(title)}</div>` +
          `<div class="sub" data-lines="${esc(JSON.stringify(lines))}">${esc(lines[0])}</div></div></div>`;
      }
      const large = size === "large";
      let html = `<div class="head"><ha-icon icon="mdi:application"></ha-icon><div class="title">${esc(title)}</div>` +
        (c.show_summary ? `<span class="pill">${esc(state(data.summary))}</span>` : "") + `</div>`;
      if (c.show_items) {
        for (const item of data.items) {
          html += `<div class="row" data-entity="${esc(item.entity_id)}"><div class="who"><div class="name">${esc(name(item))}</div>` +
            (large && c.show_details ? `<div class="detail">${esc(state(item))}</div>` : "") + `</div></div>`;
        }
      }
      if (large && c.show_problem && data.problem) {
        html += `<div class="line problem"><ha-icon icon="mdi:alert-outline"></ha-icon>` +
          `${esc(data.problem === 1 ? t.problemOne : fill(t.problemMany, { count: data.problem }))}</div>`;
      }
      return html;
    }
  }

  // Home Assistant's form over the card's schema, with the defaults filled in. Only
  // what differs from a default is written to the configuration
  class Editor extends HTMLElement {
    setConfig(config) {
      this._config = { ...config };
      this._render();
    }

    set hass(hass) {
      this._hass = hass;
      language = hass?.language || language;
      this._render();
    }

    _render() {
      if (!this._hass || !this._config) return;
      if (!this._form) {
        this._form = document.createElement("ha-form");
        this._form.addEventListener("value-changed", (event) => {
          event.stopPropagation();
          const value = { ...event.detail.value };
          for (const [name, usual] of Object.entries(DEFAULTS)) if (value[name] === usual) delete value[name];
          if (!value.title) delete value.title;
          this._config = value;
          this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: value }, bubbles: true, composed: true }));
        });
        this.appendChild(this._form);
      }
      if (this._language !== language) {
        this._language = language;
        const form = Card.getConfigForm();
        this._form.schema = form.schema;
        this._form.computeLabel = form.computeLabel;
      }
      this._form.hass = this._hass;
      this._form.data = { ...DEFAULTS, ...this._config };
    }
  }

  if (!customElements.get(TAG)) customElements.define(TAG, Card);
  if (!customElements.get(EDITOR)) customElements.define(EDITOR, Editor);
  window.customCards = window.customCards || [];
  if (!window.customCards.some((card) => card.type === TAG)) {
    window.customCards.push({ type: TAG, name: TEXTS.en.name, description: TEXTS.en.description, preview: true });
  }
})();
