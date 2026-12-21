// Data Pass card: how much mobile data is left, for every user. It
// only reads entities, changes nothing and uses none of the administrators'
// commands.
//
// Written for a resident: one line says what is left of how much, one when new
// data comes. The calendar month and the speed need explaining and are off by
// default.
(() => {
  const DOMAIN = "data_pass";
  const TAG = "data-pass-card";
  const EDITOR = `${TAG}-editor`;
  // The card from most to least: what does not fit is left out in this order
  const SIZES = ["large", "medium", "small"];

  const TEXTS = {
    en: {
      name: "Mobile data",
      description: "How much mobile data is left and when new data comes.",
      title: "Mobile data",
      missing: "Data Pass is not set up.",
      left: "{left} of {total} left",
      leftShort: "{left} left",
      empty: "Used up: mobile internet is slow until {date}",
      emptyShort: "Used up",
      low: "Almost used up",
      unknown: "No current figures right now",
      renews: "New data in {days} days, on {date}",
      renewsOne: "New data tomorrow, on {date}",
      renewsToday: "New data today",
      daysShort: "{days} days left",
      forecastShort: "At {rate} a day it lasts until {date}",
      forecastToday: "At {rate} a day it runs out today",
      forecastEnough: "Enough at {rate} a day; about {projected} of {total} by the end",
      budget: "{text}; {budget} a day would last",
      throttled: "Throttled",
      updated: "Page updated: {time}",
      chartVolume: "Volume {volume}",
      chartUsed: "Used {volume}",
      chartExpected: "Expected by the end {volume}",
      passLeft: "{name}: {left} left",
      passUnlimited: "{name}: unlimited",
      month: "Used this month: {used}",
      speed: "Speed: {speed}",
      size: "Size",
      sizeAuto: "By the space the card gets",
      sizeSmall: "Small",
      sizeMedium: "Medium",
      sizeLarge: "Large",
      section: "What to show",
      show_bar: "Bar of what is left",
      show_period: "When new data comes",
      show_forecast: "Forecast",
      show_budget: "Budget per day",
      show_chart: "Chart",
      show_passes: "Booked passes",
      show_month: "Used this month",
      show_speed: "Speed",
      show_updated: "When the page counted",
    },
    de: {
      name: "Mobile Daten",
      description: "Wie viel mobiles Datenvolumen übrig ist und wann neues kommt.",
      title: "Mobile Daten",
      missing: "Data Pass ist nicht eingerichtet.",
      left: "{left} von {total} übrig",
      leftShort: "{left} übrig",
      empty: "Aufgebraucht: Mobiles Internet ist bis {date} langsam",
      emptyShort: "Aufgebraucht",
      low: "Fast aufgebraucht",
      unknown: "Gerade kein aktueller Stand",
      renews: "Neues Datenvolumen in {days} Tagen, am {date}",
      renewsOne: "Neues Datenvolumen morgen, am {date}",
      renewsToday: "Neues Datenvolumen heute",
      daysShort: "noch {days} Tage",
      forecastShort: "Bei {rate} pro Tag reicht es bis {date}",
      forecastToday: "Bei {rate} pro Tag ist es heute aufgebraucht",
      forecastEnough: "Reicht bei {rate} pro Tag; bis zum Ende etwa {projected} von {total}",
      budget: "{text}; mit {budget} pro Tag reicht es",
      throttled: "Gedrosselt",
      updated: "Stand der Seite: {time}",
      chartVolume: "Volumen {volume}",
      chartUsed: "Verbraucht {volume}",
      chartExpected: "Erwartet bis zum Ende {volume}",
      passLeft: "{name}: {left} übrig",
      passUnlimited: "{name}: unbegrenzt",
      month: "Diesen Monat verbraucht: {used}",
      speed: "Geschwindigkeit: {speed}",
      size: "Größe",
      sizeAuto: "Nach dem Platz, den die Karte bekommt",
      sizeSmall: "Klein",
      sizeMedium: "Mittel",
      sizeLarge: "Groß",
      section: "Was gezeigt wird",
      show_bar: "Balken mit dem Rest",
      show_period: "Wann neues Datenvolumen kommt",
      show_forecast: "Prognose",
      show_budget: "Budget pro Tag",
      show_chart: "Diagramm",
      show_passes: "Gebuchte Pässe",
      show_month: "Diesen Monat verbraucht",
      show_speed: "Geschwindigkeit",
      show_updated: "Stand der Seite",
    },
  };

  // What informs is on; figures that need explaining (the calendar month, the speed) are off
  const DEFAULTS = {
    size: "auto",
    show_bar: true,
    show_period: true,
    show_forecast: true,
    show_budget: true,
    show_chart: true,
    show_passes: true,
    show_month: false,
    show_speed: false,
    show_updated: false,
  };
  const PARTS = ["show_bar", "show_period", "show_forecast", "show_budget", "show_chart", "show_passes", "show_month", "show_speed", "show_updated"];
  // Below this share of the volume the card asks for attention
  const LOW = 0.1;
  const DAY = 86400000;

  // The language of the last card that got its data, for the editor's labels
  let language = "en";
  const texts = (lang) => TEXTS[(lang || "en").split("-")[0]] || TEXTS.en;
  const fill = (text, values = {}) => text.replace(/\{(\w+)\}/g, (_, key) => String(values[key] ?? ""));
  const esc = (value) =>
    String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const number = (entity) => {
    const value = parseFloat(entity?.state);
    return Number.isFinite(value) ? value : null;
  };

  const STYLE = `
    :host { display: block; height: 100%; }
    ha-card { height: 100%; box-sizing: border-box; overflow: hidden; padding: 14px 16px; }
    .content.fill { height: 100%; }
    .head { display: flex; align-items: center; gap: 8px; }
    .head ha-icon { color: var(--secondary-text-color); --mdc-icon-size: 20px; }
    .title { flex: 1; font-size: var(--ha-font-size-l); font-weight: var(--ha-font-weight-medium); min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .pill { font-size: var(--ha-font-size-s); padding: 2px 10px; border-radius: 999px; white-space: nowrap;
      background: rgba(var(--rgb-primary-text-color), 0.06); color: var(--warning-color); }
    .main { margin-top: 10px; cursor: pointer; }
    .figure { font-size: var(--ha-font-size-xl); font-weight: var(--ha-font-weight-medium); }
    .low { color: var(--warning-color); }
    .bar { height: 8px; border-radius: 4px; margin-top: 8px; background: rgba(var(--rgb-primary-text-color), 0.08); overflow: hidden; }
    .bar span { display: block; height: 100%; border-radius: 4px; background: var(--primary-color); }
    .bar span.low { background: var(--warning-color); }
    .info { margin-top: 8px; font-size: var(--ha-font-size-s); color: var(--secondary-text-color); }
    .info + .info { margin-top: 2px; }
    .info.low { color: var(--warning-color); }
    .who { flex: 1; min-width: 0; }
    .name { font-size: var(--ha-font-size-m); font-weight: var(--ha-font-weight-medium); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .small { display: flex; align-items: center; gap: 10px; height: 100%; cursor: pointer; }
    .small ha-icon { color: var(--secondary-text-color); }
    .small .sub { font-size: var(--ha-font-size-s); color: var(--secondary-text-color); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .small .sub.low { color: var(--warning-color); }
    .chart { margin-top: 10px; }
    .chart svg { display: block; overflow: visible; }
    .chart text { font-size: var(--ha-font-size-xs); fill: var(--secondary-text-color); }
    .chart .volume { stroke: var(--error-color); stroke-width: 1.5; }
    .chart .used { stroke: var(--primary-color); stroke-width: 2.5; fill: none; stroke-linejoin: round; }
    .chart .area { fill: var(--primary-color); opacity: 0.12; }
    .chart .expected { stroke: var(--primary-color); stroke-opacity: 0.5; stroke-width: 2.5; stroke-dasharray: 5 4; fill: none; }
    .chart .expected.short { stroke: var(--warning-color); stroke-opacity: 1; }
    .chart .now { fill: var(--primary-color); }
    .chart .out { fill: var(--warning-color); }
    .chart .axis { stroke: var(--divider-color); stroke-width: 1; }
    .legend { display: flex; flex-wrap: wrap; gap: 2px 14px; margin-top: 6px; font-size: var(--ha-font-size-s); color: var(--secondary-text-color); }
    .legend span { display: inline-flex; align-items: center; gap: 6px; }
    .legend i { display: inline-block; width: 16px; height: 0; border-top: 2.5px solid var(--primary-color); }
    .legend i.volume { border-top: 1.5px solid var(--error-color); }
    .legend i.expected { border-top: 2.5px dashed var(--primary-color); opacity: 0.5; }
    .legend i.expected.short { border-top-color: var(--warning-color); opacity: 1; }
    .legend .short { color: var(--warning-color); }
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
          { type: "expandable", name: "parts", title: t.section, flatten: true, schema: PARTS.map(bool) },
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

    // Home Assistant sets it on every change of any state; the card draws again only
    // when one of its own entities, the entity registry, the language, the profile, the
    // configuration or the day changed ("in 3 days" changes at midnight without a new state)
    set hass(hass) {
      const before = this._hass;
      this._hass = hass;
      language = hass?.language || language;
      const same = before && hass && ["entities", "language", "locale", "config"].every((key) => before[key] === hass[key]);
      if (same && this._drawnDay === Math.floor(Date.now() / DAY)) {
        const ids = Object.values(this._ids(hass));
        if (ids.every((id) => before.states[id] === hass.states[id])) return;
      }
      this._render();
    }

    // The integration's entities by translation key, found again only when the
    // entity registry changed
    _ids(hass) {
      if (this._entities !== hass.entities) {
        this._entities = hass.entities;
        this._byKey = {};
        for (const entry of Object.values(hass.entities || {})) {
          if (entry.platform === DOMAIN && entry.translation_key) this._byKey[entry.translation_key] = entry.entity_id;
        }
      }
      return this._byKey;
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
      // A tap on the figure opens Home Assistant's own dialog of the entity: reading, no action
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
    // a renamed entity or another language changes nothing
    _data() {
      const hass = this._hass;
      const ids = this._ids(hass);
      const state = (key) => (ids[key] ? hass.states[ids[key]] : undefined);
      const remaining = state("remaining");
      if (!remaining) return null;
      const end = state("period_end");
      const runsOut = state("runs_out");
      const start = state("period_start");
      const expected = state("period_usage");
      // The last day the volume lasts all day, as a date (YYYY-MM-DD)
      const lastsUntil = runsOut && /^\d{4}-\d{2}-\d{2}$/.test(runsOut.state) ? runsOut.state : null;
      return {
        remaining,
        month: state("used_month"),
        speed: state("download_speed"),
        // The forecast: a usual day's usage with outliers capped (the integration's estimate)
        rate: number(state("daily_usage")),
        projected: number(expected),
        start: start && !Number.isNaN(Date.parse(start.state)) ? start.state : null,
        // What the period had used at the end of each day, for the chart
        days: Array.isArray(expected?.attributes.usage_by_day) ? expected.attributes.usage_by_day : [],
        lastsUntil,
        // What each day may use from now on so the volume lasts the period
        budget: number(state("daily_budget")),
        // Slow mobile internet: used up or a throttled speed, the integration's own sensor
        throttled: state("throttled")?.state === "on",
        updated: state("page_updated"),
        // Whether the volume does not last until the period ends: the integration's own sensor
        short: Boolean(lastsUntil) && state("runs_short")?.state === "on",
        left: number(remaining),
        whole: number(state("total")),
        end: end && !Number.isNaN(Date.parse(end.state)) ? end.state : null,
        passes: Array.isArray(remaining.attributes.passes) ? remaining.attributes.passes : [],
      };
    }

    _render() {
      if (!this._hass || !this.isConnected) return;
      const data = this._data();
      const fixed = this._layout === "grid";
      // The day is part of the key: "in 3 days" changes at midnight without a new state
      const day = (this._drawnDay = Math.floor(Date.now() / DAY));
      const key = JSON.stringify([data, this._config, this._hass.language, fixed, this.clientWidth, this.clientHeight, day]);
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

    // The day of a time (YYYY-MM-DD) in Home Assistant's time zone, as the
    // integration counts its days
    _day(value) {
      return new Intl.DateTimeFormat("en-CA", { timeZone: this._hass.config?.time_zone }).format(new Date(value));
    }

    _today() {
      return this._day(Date.now());
    }

    // A date as the user's profile writes it, in Home Assistant's time zone unless
    // the profile asks for the browser's; a day without a time in UTC, where it is noon
    _date(value, timeZone) {
      const locale = this._hass.locale || {};
      const zone = timeZone || (locale.time_zone === "local" ? undefined : this._hass.config?.time_zone);
      return new Intl.DateTimeFormat(locale.language || this._hass.language, { day: "2-digit", month: "2-digit", timeZone: zone }).format(
        new Date(value),
      );
    }

    // A volume in GB, in the profile's number format
    _volume(value, digits = 2) {
      const lang = this._hass.locale?.language || this._hass.language;
      return `${new Intl.NumberFormat(lang, { maximumFractionDigits: digits }).format(value)} GB`;
    }

    // The period as a chart: the volume as a red line, what was used so far as a
    // solid line and, from now on, what the forecast expects as a dashed one, marked
    // where it reaches the volume. What the period used at its start is nothing.
    _chart(data) {
      const t = this._t;
      const start = Date.parse(data.start);
      const end = Date.parse(data.end);
      if (!data.start || !data.end || !(end > start)) return "";
      const now = Math.max(start, Math.min(Date.now(), end));
      const used = Math.max(0, data.whole - data.left);
      const points = [[start, 0]];
      for (const day of data.days) {
        // The value of a day is its last: drawn at the day's end, before now
        const at = new Date(`${day.date}T23:59:59`).getTime();
        if (at > start && at < now && Number.isFinite(day.used)) points.push([at, day.used]);
      }
      points.push([now, used]);
      const projected = data.projected;
      const short = data.short;
      const width = Math.max(200, this.clientWidth - 32);
      const height = 130;
      const top = 16;
      const bottom = height - 18;
      const most = Math.max(data.whole, projected ?? 0, used) * 1.08 || 1;
      const x = (ms) => (((ms - start) / (end - start)) * width).toFixed(1);
      const y = (gb) => (bottom - (gb / most) * (bottom - top)).toFixed(1);
      const line = points.map(([at, gb]) => `${x(at)},${y(gb)}`).join(" ");
      let svg = `<line class="axis" x1="0" x2="${width}" y1="${bottom}" y2="${bottom}"/>`;
      svg += `<polygon class="area" points="${x(start)},${bottom} ${line} ${x(now)},${bottom}"/>`;
      svg += `<line class="volume" x1="0" x2="${width}" y1="${y(data.whole)}" y2="${y(data.whole)}"/>`;
      if (projected !== null && now < end) {
        svg += `<polyline class="expected${short ? " short" : ""}" points="${x(now)},${y(used)} ${x(end)},${y(projected)}"/>`;
      }
      svg += `<polyline class="used" points="${line}"/>`;
      svg += `<circle class="now" cx="${x(now)}" cy="${y(used)}" r="3.5"/>`;
      if (short && projected !== null && projected > used && now < end) {
        // Where the dashed line reaches the volume
        const out = now + ((data.whole - used) / (projected - used)) * (end - now);
        svg += `<circle class="out" cx="${x(Math.max(now, Math.min(end, out)))}" cy="${y(data.whole)}" r="4"/>`;
      }
      svg += `<text x="0" y="${height - 2}">${esc(this._date(data.start))}</text>`;
      svg += `<text x="${width}" y="${height - 2}" text-anchor="end">${esc(this._date(data.end))}</text>`;
      const legend = [
        `<span><i class="volume"></i>${esc(fill(t.chartVolume, { volume: this._volume(data.whole) }))}</span>`,
        `<span><i></i>${esc(fill(t.chartUsed, { volume: this._volume(used, 1) }))}</span>`,
      ];
      if (projected !== null) {
        legend.push(
          `<span class="${short ? "short" : ""}"><i class="expected${short ? " short" : ""}"></i>` +
            `${esc(fill(t.chartExpected, { volume: this._volume(projected, 0) }))}</span>`,
        );
      }
      return `<div class="chart"><svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img">${svg}</svg>` +
        `<div class="legend">${legend.join("")}</div></div>`;
    }

    // The card in one size. Every part asks its option first; a state reads as Home
    // Assistant writes it (formatEntityState), in the user's language and formats.
    _view(data, size) {
      const t = this._t;
      const c = this._config;
      const title = c.title || t.title;
      const state = (entity) => this._hass.formatEntityState?.(entity) ?? entity.state;
      const known = data.left !== null && data.whole !== null && data.whole > 0;
      const share = known ? Math.max(0, Math.min(1, data.left / data.whole)) : 0;
      const empty = known && data.left <= 0;
      const low = known && share < LOW;
      const days = data.end ? Math.max(0, Math.ceil((Date.parse(data.end) - Date.now()) / DAY)) : null;
      const entity = esc(data.remaining.entity_id);
      if (size === "small") {
        // The second line from most to least: the first that fits is shown
        const short = !known ? t.unknown : empty ? t.emptyShort : fill(t.leftShort, { left: state(data.remaining) });
        const lines = [];
        if (known && !empty && c.show_period && days !== null) lines.push(`${short} · ${fill(t.daysShort, { days })}`);
        lines.push(short);
        return `<div class="small" data-entity="${entity}"><ha-icon icon="mdi:signal-cellular-3"></ha-icon><div class="who"><div class="name">${esc(title)}</div>` +
          `<div class="sub${low ? " low" : ""}" data-lines="${esc(JSON.stringify(lines))}">${esc(lines[0])}</div></div></div>`;
      }
      // The headline in one line: what is left of how much, or why there is no figure
      let figure;
      if (!known) figure = t.unknown;
      else if (empty) figure = data.end ? fill(t.empty, { date: this._date(data.end) }) : t.emptyShort;
      // The tariff's volume as a plain number: Home Assistant would pad it with decimals
      else figure = fill(t.left, { left: state(data.remaining), total: this._volume(data.whole) });
      // Throttled says more than almost used up; used up says it in the headline already
      const pill = empty ? "" : data.throttled ? t.throttled : low ? t.low : "";
      let html = `<div class="head"><ha-icon icon="mdi:signal-cellular-3"></ha-icon><div class="title">${esc(title)}</div>` +
        (pill ? `<span class="pill">${esc(pill)}</span>` : "") + `</div>`;
      html += `<div class="main" data-entity="${entity}"><div class="figure${low ? " low" : ""}">${esc(figure)}</div>`;
      if (c.show_bar && known) {
        html += `<div class="bar"><span class="${low ? "low" : ""}" style="width: ${(share * 100).toFixed(1)}%"></span></div>`;
      }
      html += `</div>`;
      if (c.show_period && days !== null && known && !empty) {
        const text = days === 0 ? t.renewsToday : fill(days === 1 ? t.renewsOne : t.renews, { days, date: this._date(data.end) });
        html += `<div class="info">${esc(text)}</div>`;
      }
      if (c.show_forecast && known && !empty && data.rate !== null && data.end) {
        const rate = `≈ ${this._volume(data.rate)}`;
        if (data.short) {
          let text = data.lastsUntil < this._today()
            ? fill(t.forecastToday, { rate })
            : fill(t.forecastShort, { rate, date: this._date(`${data.lastsUntil}T12:00:00Z`, "UTC") });
          // What a day may use so the volume lasts the period: needed only while it does not
          if (c.show_budget && data.budget !== null && data.lastsUntil >= this._today()) {
            text = fill(t.budget, { text, budget: `≈\u00a0${this._volume(data.budget)}` });
          }
          html += `<div class="info low">${esc(text)}</div>`;
        } else if (data.projected !== null) {
          // What the period will have used, against the tariff's volume: room for a smaller tariff
          const projected = this._volume(data.projected, 0);
          html += `<div class="info">${esc(fill(t.forecastEnough, { rate, projected, total: this._volume(data.whole) }))}</div>`;
        }
      }
      if (size !== "large") return html;
      if (c.show_chart && known) html += this._chart(data);
      // Booked passes beside the tariff's own volume, which the headline already counts
      if (c.show_passes) {
        for (const item of data.passes.slice(1)) {
          const text = item.unlimited
            ? fill(t.passUnlimited, { name: item.name })
            : fill(t.passLeft, { name: item.name, left: this._volume(item.remaining) });
          html += `<div class="info">${esc(text)}</div>`;
        }
      }
      if (c.show_month && number(data.month) !== null) {
        html += `<div class="info">${esc(fill(t.month, { used: state(data.month) }))}</div>`;
      }
      if (c.show_speed && data.speed && !["unknown", "unavailable"].includes(data.speed.state)) {
        html += `<div class="info">${esc(fill(t.speed, { speed: data.speed.state }))}</div>`;
      }
      if (c.show_updated && data.updated && !["unknown", "unavailable"].includes(data.updated.state)) {
        html += `<div class="info">${esc(fill(t.updated, { time: state(data.updated) }))}</div>`;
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
