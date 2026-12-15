const DEFAULT_MODE = "all";
const DEFAULT_SORT = "name";
const DEFAULT_COLUMNS = 2;
const MAX_COLUMNS = 6;
const DEFAULT_CPU_WARNING = 80;
const DEFAULT_MEMORY_WARNING = 80;
const MIN_COLUMN_WIDTH = "240px";
const MODE_OPTIONS = ["all", "problems"];
const SORT_OPTIONS = ["name", "cpu", "memory", "health"];
const SORT_BUTTONS = ["name", "cpu", "memory"];
const DIRECTION_OPTIONS = ["asc", "desc"];
const DIRECTION_ARROWS = { asc: "↑", desc: "↓" };
const UNKNOWN_STATES = ["unavailable", "unknown"];

const HEALTH_ORDER = { unhealthy: 0, unavailable: 1, stopped: 2, healthy: 3, none: 4 };

function defaultDirection(sort) {
  return sort === "name" ? "asc" : "desc";
}

const TRANSLATIONS = {
  en: {
    "card.default_title": "Containers",
    "card.filter": "Filter",
    "card.all": "All",
    "card.problems": "Problems",
    "card.sort": "Sort by",
    "card.name": "Name",
    "card.cpu": "CPU",
    "card.memory": "Memory",
    "card.health_healthy": "Healthy",
    "card.health_unhealthy": "Unhealthy",
    "card.health_none": "No health check",
    "card.health_stopped": "Stopped",
    "card.health_unavailable": "Unavailable",
    "card.empty_all_ok": "All containers OK",
    "card.empty_none": "No containers found",
    "editor.title": "Title",
    "editor.devices": "Containers to show (leave empty for all)",
    "editor.mode": "Display",
    "editor.mode_all": "All containers",
    "editor.mode_problems": "Only containers with problems",
    "editor.sort": "Sort by",
    "editor.sort_name": "Name",
    "editor.sort_cpu": "CPU usage",
    "editor.sort_memory": "Memory usage",
    "editor.sort_health": "Health",
    "editor.sort_direction": "Sort direction",
    "editor.direction_asc": "Ascending",
    "editor.direction_desc": "Descending",
    "editor.columns": "Maximum columns",
    "editor.cpu_warning": "CPU warning threshold",
    "editor.memory_warning": "Memory warning threshold",
    "editor.show_unavailable": "Show stopped containers",
  },
  "pt-BR": {
    "card.default_title": "Contêineres",
    "card.filter": "Filtro",
    "card.all": "Todos",
    "card.problems": "Problemas",
    "card.sort": "Ordenar por",
    "card.name": "Nome",
    "card.cpu": "CPU",
    "card.memory": "Memória",
    "card.health_healthy": "Saudável",
    "card.health_unhealthy": "Com problema",
    "card.health_none": "Sem health check",
    "card.health_stopped": "Parado",
    "card.health_unavailable": "Indisponível",
    "card.empty_all_ok": "Todos os contêineres OK",
    "card.empty_none": "Nenhum contêiner encontrado",
    "editor.title": "Título",
    "editor.devices": "Contêineres a exibir (vazio = todos)",
    "editor.mode": "Exibição",
    "editor.mode_all": "Todos os contêineres",
    "editor.mode_problems": "Somente contêineres com problema",
    "editor.sort": "Ordenar por",
    "editor.sort_name": "Nome",
    "editor.sort_cpu": "Uso de CPU",
    "editor.sort_memory": "Uso de memória",
    "editor.sort_health": "Saúde",
    "editor.sort_direction": "Direção da ordenação",
    "editor.direction_asc": "Crescente",
    "editor.direction_desc": "Decrescente",
    "editor.columns": "Máximo de colunas",
    "editor.cpu_warning": "Limite de aviso de CPU",
    "editor.memory_warning": "Limite de aviso de memória",
    "editor.show_unavailable": "Mostrar contêineres parados",
  },
};

const EDITOR_LABEL_KEYS = {
  title: "editor.title",
  devices: "editor.devices",
  mode: "editor.mode",
  sort: "editor.sort",
  sort_direction: "editor.sort_direction",
  columns: "editor.columns",
  cpu_warning: "editor.cpu_warning",
  memory_warning: "editor.memory_warning",
  show_unavailable: "editor.show_unavailable",
};

function resolveLang(hass) {
  const lang = (hass && (hass.locale?.language || hass.language || hass.selectedLanguage)) || "en";
  if (TRANSLATIONS[lang]) return lang;
  if (lang.split("-")[0] === "pt") return "pt-BR";
  return "en";
}

function localize(hass, key) {
  const lang = resolveLang(hass);
  return TRANSLATIONS[lang]?.[key] ?? TRANSLATIONS.en[key] ?? key;
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
  );
}

function parseNumber(state) {
  if (!state || UNKNOWN_STATES.includes(state.state)) return null;
  const value = Number(state.state);
  return Number.isFinite(value) ? value : null;
}

function percentage(value, fallback, name) {
  if (value == null) return fallback;
  if (typeof value !== "number" || value < 0 || value > 100) {
    throw new Error(`docker-monitor-card: "${name}" must be a number between 0 and 100`);
  }
  return value;
}

function share(value, total) {
  if (value === null || !Number.isFinite(total) || total <= 0) return null;
  return Math.min(100, (value / total) * 100);
}

function formatMemory(megabytes) {
  if (megabytes === null) return "—";
  if (megabytes >= 1024) return `${(megabytes / 1024).toFixed(2)} GiB`;
  return `${megabytes >= 100 ? Math.round(megabytes) : megabytes.toFixed(1)} MiB`;
}

function formatPercent(percent) {
  if (percent === null) return "—";
  return `${percent >= 10 ? Math.round(percent) : percent.toFixed(1)}%`;
}

function formatCpuDetail(percent, onlineCpus) {
  if (percent === null) return "";
  if (!Number.isFinite(onlineCpus) || onlineCpus <= 0) return `${percent.toFixed(1)}%`;
  return `${(percent / 100).toFixed(2)} / ${onlineCpus} CPU`;
}

function formatMemoryDetail(megabytes, limitMegabytes) {
  if (megabytes === null) return "";
  if (!Number.isFinite(limitMegabytes) || limitMegabytes <= 0) return formatMemory(megabytes);
  return `${formatMemory(megabytes)} / ${formatMemory(limitMegabytes)}`;
}

function compareNumbers(a, b, sign) {
  if (a === null && b === null) return 0;
  if (a === null) return sign;
  if (b === null) return -sign;
  return a - b;
}

const SORT_COMPARATORS = {
  name: (a, b, byName) => byName(a, b),
  cpu: (a, b, _byName, sign) => compareNumbers(a.cpuPercent, b.cpuPercent, sign),
  memory: (a, b, _byName, sign) => compareNumbers(a.memoryPercent, b.memoryPercent, sign),
  health: (a, b) => HEALTH_ORDER[a.health] - HEALTH_ORDER[b.health],
};

class DockerMonitorCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._runtimeMode = null;
    this._runtimeSort = null;
    this._runtimeDirection = null;
    this._signature = null;
  }

  static getConfigElement() {
    return document.createElement("docker-monitor-card-editor");
  }

  static getStubConfig() {
    return {
      mode: DEFAULT_MODE,
      sort: DEFAULT_SORT,
      columns: DEFAULT_COLUMNS,
      cpu_warning: DEFAULT_CPU_WARNING,
      memory_warning: DEFAULT_MEMORY_WARNING,
      show_unavailable: true,
    };
  }

  setConfig(config) {
    const mode = config.mode ?? DEFAULT_MODE;
    if (!MODE_OPTIONS.includes(mode)) {
      throw new Error(`docker-monitor-card: "mode" must be one of ${MODE_OPTIONS.join(", ")}`);
    }
    const sort = config.sort ?? DEFAULT_SORT;
    if (!SORT_OPTIONS.includes(sort)) {
      throw new Error(`docker-monitor-card: "sort" must be one of ${SORT_OPTIONS.join(", ")}`);
    }
    const direction = config.sort_direction ?? defaultDirection(sort);
    if (!DIRECTION_OPTIONS.includes(direction)) {
      throw new Error(
        `docker-monitor-card: "sort_direction" must be one of ${DIRECTION_OPTIONS.join(", ")}`
      );
    }
    const columns = Number.parseInt(config.columns, 10);
    const devices =
      Array.isArray(config.devices) && config.devices.length ? config.devices.slice() : null;
    this._config = {
      title: config.title ?? null,
      mode,
      sort,
      direction,
      columns: Number.isFinite(columns) ? Math.min(MAX_COLUMNS, Math.max(1, columns)) : DEFAULT_COLUMNS,
      cpuWarning: percentage(config.cpu_warning, DEFAULT_CPU_WARNING, "cpu_warning"),
      memoryWarning: percentage(config.memory_warning, DEFAULT_MEMORY_WARNING, "memory_warning"),
      showUnavailable: config.show_unavailable ?? true,
      devices,
    };
    this._runtimeMode = null;
    this._runtimeSort = null;
    this._runtimeDirection = null;
    this._signature = null;
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 4;
  }

  getGridOptions() {
    return { min_columns: 6, min_rows: 3 };
  }

  _effectiveMode() {
    return this._runtimeMode ?? this._config.mode;
  }

  _effectiveSort() {
    return this._runtimeSort ?? this._config.sort;
  }

  _effectiveDirection() {
    if (this._runtimeDirection) return this._runtimeDirection;
    if (this._runtimeSort && this._runtimeSort !== this._config.sort) {
      return defaultDirection(this._runtimeSort);
    }
    return this._config.direction;
  }

  _toggleSort(sort) {
    if (sort === this._effectiveSort()) {
      this._runtimeDirection = this._effectiveDirection() === "asc" ? "desc" : "asc";
    } else {
      this._runtimeSort = sort;
      this._runtimeDirection = defaultDirection(sort);
    }
    this._signature = null;
    this._render();
  }

  _collect() {
    const hass = this._hass;
    const entities = hass.entities || {};
    const devices = hass.devices || {};

    const byDevice = {};
    for (const entry of Object.values(entities)) {
      if (entry.platform !== "docker_monitor" || !entry.device_id) continue;
      (byDevice[entry.device_id] ??= []).push(entry);
    }

    const wanted = this._config.devices ? new Set(this._config.devices) : null;
    const items = [];

    for (const [deviceId, list] of Object.entries(byDevice)) {
      if (wanted && !wanted.has(deviceId)) continue;

      const byKey = {};
      for (const entry of list) {
        if (entry.translation_key) byKey[entry.translation_key] = entry.entity_id;
      }
      if (!byKey.cpu && !byKey.state) continue;

      const device = devices[deviceId] || {};
      const cpuState = hass.states[byKey.cpu];
      const containerState = hass.states[byKey.state];
      const knownState = Boolean(containerState) && !UNKNOWN_STATES.includes(containerState.state);
      const stopped = knownState && containerState.state !== "running";
      const memoryState = byKey.memory ? hass.states[byKey.memory] : null;
      const healthState = byKey.health ? hass.states[byKey.health] : null;

      const available = !stopped && (!containerState || knownState) && Boolean(cpuState) && cpuState.state !== "unavailable";
      const cpu = parseNumber(cpuState);
      const onlineCpus = Number(cpuState?.attributes?.online_cpus);
      const cpuPercent = share(cpu, Number.isFinite(onlineCpus) && onlineCpus > 0 ? onlineCpus * 100 : 100);
      const memory = parseNumber(memoryState);
      const memoryLimit = Number(memoryState?.attributes?.memory_limit_mb);
      const memoryPercent = share(memory, memoryLimit);

      let health = "none";
      if (stopped) health = "stopped";
      else if (!available) health = "unavailable";
      else if (healthState?.state === "on") health = "unhealthy";
      else if (healthState?.state === "off") health = "healthy";

      const cpuHigh = cpuPercent !== null && cpuPercent >= this._config.cpuWarning;
      const memoryHigh = memoryPercent !== null && memoryPercent >= this._config.memoryWarning;

      items.push({
        deviceId,
        name: device.name_by_user || device.name || cpuState?.attributes?.friendly_name || byKey.cpu || byKey.state,
        image: device.sw_version || "",
        available,
        health,
        cpu,
        onlineCpus,
        cpuPercent,
        cpuHigh,
        memory,
        memoryLimit,
        memoryPercent,
        memoryHigh,
        problem: !available || health === "unhealthy" || cpuHigh || memoryHigh,
      });
    }

    const filtered = this._config.showUnavailable ? items : items.filter((i) => i.available);
    const collator = new Intl.Collator(undefined, { sensitivity: "base", numeric: true });
    const byName = (a, b) => collator.compare(a.name, b.name);
    const sign = this._effectiveDirection() === "asc" ? 1 : -1;
    const compare = SORT_COMPARATORS[this._effectiveSort()] ?? byName;
    filtered.sort((a, b) => {
      if (a.available !== b.available) return a.available ? -1 : 1;
      return sign * compare(a, b, byName, sign) || byName(a, b);
    });
    return filtered;
  }

  _healthColor(item) {
    if (!item.available) return "var(--secondary-text-color)";
    if (item.health === "unhealthy") return "var(--error-color)";
    if (item.health === "healthy") return "var(--success-color)";
    return "var(--primary-color)";
  }

  _metricColor(high) {
    return high ? "var(--warning-color)" : "var(--primary-color)";
  }

  _render() {
    if (!this._hass) return;
    const hass = this._hass;
    const t = (key) => localize(hass, key);
    const lang = resolveLang(hass);
    const mode = this._effectiveMode();
    const sort = this._effectiveSort();
    const direction = this._effectiveDirection();
    const title = this._config.title ?? t("card.default_title");
    const items = this._collect();
    const shown = mode === "problems" ? items.filter((i) => i.problem) : items;

    const signature = JSON.stringify([
      lang,
      mode,
      title,
      sort,
      direction,
      this._config.columns,
      shown.map((i) => [i.deviceId, i.name, i.image, i.health, i.cpu, i.cpuPercent, i.memory, i.memoryPercent, i.cpuHigh, i.memoryHigh]),
    ]);
    if (signature === this._signature) return;
    this._signature = signature;

    const empty =
      mode === "problems"
        ? `<div class="empty"><ha-icon icon="mdi:check-circle-outline"></ha-icon><span>${esc(t("card.empty_all_ok"))}</span></div>`
        : `<div class="empty"><ha-icon icon="mdi:docker"></ha-icon><span>${esc(t("card.empty_none"))}</span></div>`;

    this.shadowRoot.innerHTML = `
      <style>${DockerMonitorCard.styles}</style>
      <ha-card>
        <div class="header">
          <div class="title">${esc(title)}</div>
          <div class="controls">
            <ha-control-select class="mode" label="${esc(t("card.filter"))}"></ha-control-select>
            <ha-control-select class="sort" label="${esc(t("card.sort"))}"></ha-control-select>
          </div>
        </div>
        <div class="grid" style="--columns:${this._config.columns}">
          ${shown.length ? shown.map((item) => this._renderContainer(item)).join("") : empty}
        </div>
      </ha-card>`;

    const modeSelect = this.shadowRoot.querySelector("ha-control-select.mode");
    modeSelect.options = MODE_OPTIONS.map((value) => ({ value, label: t(`card.${value}`) }));
    modeSelect.value = mode;
    modeSelect.addEventListener("value-changed", (event) => {
      this._runtimeMode = event.detail.value;
      this._signature = null;
      this._render();
    });

    const sortSelect = this.shadowRoot.querySelector("ha-control-select.sort");
    sortSelect.options = SORT_BUTTONS.map((value) => ({
      value,
      label: value === sort ? `${t(`card.${value}`)} ${DIRECTION_ARROWS[direction]}` : t(`card.${value}`),
      ariaLabel: t(`card.${value}`),
    }));
    sortSelect.value = sort;
    sortSelect.addEventListener("value-changed", (event) => this._toggleSort(event.detail.value));

    this.shadowRoot.querySelectorAll(".container").forEach((element) => {
      element.addEventListener("click", () => this._openDevicePage(element.dataset.device));
      element.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        this._openDevicePage(element.dataset.device);
      });
    });
  }

  _renderContainer(item) {
    const t = (key) => localize(this._hass, key);
    const healthColor = this._healthColor(item);
    const tooltip = item.image ? `${item.name} · ${item.image}` : item.name;
    const metric = (label, percent, high, detail) => {
      const color = this._metricColor(high);
      return `
        <div class="metric" style="--metric-color:${color}">
          <span class="label">${esc(label)}</span>
          <div class="bar"><div class="fill" style="width:${percent ?? 0}%"></div></div>
          <span class="value">
            <span class="share">${esc(formatPercent(percent))}</span>
            <span class="detail">${esc(detail)}</span>
          </span>
        </div>`;
    };
    return `
      <ha-card
        class="container ${item.available ? "" : "is-stopped"}"
        data-device="${esc(item.deviceId)}"
        role="button"
        tabindex="0"
        aria-label="${esc(item.name)}"
        title="${esc(tooltip)}"
        style="--health-color:${healthColor}"
      >
        <ha-ripple></ha-ripple>
        <div class="head">
          <ha-tile-icon icon="mdi:docker"></ha-tile-icon>
          <ha-tile-info primary="${esc(item.name)}" secondary="${esc(t(`card.health_${item.health}`))}"></ha-tile-info>
        </div>
        ${metric(t("card.cpu"), item.cpuPercent, item.cpuHigh, formatCpuDetail(item.cpu, item.onlineCpus))}
        ${metric(t("card.memory"), item.memoryPercent, item.memoryHigh, formatMemoryDetail(item.memory, item.memoryLimit))}
      </ha-card>`;
  }

  _openDevicePage(deviceId) {
    if (!deviceId) return;
    window.history.pushState(null, "", `/config/devices/device/${deviceId}`);
    window.dispatchEvent(
      new CustomEvent("location-changed", { detail: { replace: false }, bubbles: true, composed: true })
    );
  }

  static get styles() {
    return `
      :host { display: block; }
      ha-card { padding: var(--ha-space-3, 12px) var(--ha-space-4, 16px) var(--ha-space-4, 16px); }
      .header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--ha-space-3, 12px);
        margin-bottom: var(--ha-space-3, 12px);
        flex-wrap: wrap;
      }
      .title {
        font-size: var(--ha-font-size-xl, 20px);
        font-weight: var(--ha-font-weight-normal, 400);
        line-height: var(--ha-line-height-condensed, 1.2);
        color: var(--ha-card-header-color, var(--primary-text-color));
      }
      .controls {
        display: flex;
        align-items: center;
        gap: var(--ha-space-2, 8px);
        flex-wrap: wrap;
      }
      ha-control-select {
        --control-select-thickness: 36px;
        --control-select-padding: 3px;
        font-size: var(--ha-font-size-s, 12px);
      }
      ha-control-select.mode { width: 200px; }
      ha-control-select.sort { width: 240px; }
      .grid {
        --columns: 1;
        --gap: var(--ha-space-3, 12px);
        display: grid;
        gap: var(--gap);
        grid-template-columns: repeat(
          auto-fill,
          minmax(max(${MIN_COLUMN_WIDTH}, calc((100% - (var(--columns) - 1) * var(--gap)) / var(--columns))), 1fr)
        );
      }
      .container {
        --ha-ripple-color: var(--health-color);
        --ha-ripple-hover-opacity: 0.04;
        --ha-ripple-pressed-opacity: 0.12;
        position: relative;
        display: flex;
        flex-direction: column;
        gap: var(--ha-space-2, 8px);
        padding: var(--ha-space-2, 8px) var(--ha-space-3, 12px) var(--ha-space-3, 12px);
        overflow: hidden;
        cursor: pointer;
        outline: none;
      }
      .container:focus-visible { box-shadow: 0 0 0 2px var(--health-color); }
      .container.is-stopped { opacity: 0.55; }
      .head {
        display: flex;
        align-items: center;
        gap: var(--ha-space-3, 12px);
        min-width: 0;
        min-height: 40px;
      }
      ha-tile-icon { flex: none; --tile-icon-color: var(--health-color); }
      ha-tile-info {
        flex: 1;
        min-width: 0;
        --ha-tile-info-secondary-color: var(--health-color);
      }
      .metric {
        display: flex;
        align-items: center;
        gap: var(--ha-space-2, 8px);
      }
      .label {
        flex: 0 0 52px;
        color: var(--secondary-text-color);
        font-size: var(--ha-font-size-xs, 10px);
        font-weight: var(--ha-font-weight-medium, 500);
        text-transform: uppercase;
        letter-spacing: 0.04em;
      }
      .bar {
        flex: 1 1 auto;
        height: 6px;
        border-radius: var(--ha-border-radius-pill, 9999px);
        background: var(--divider-color);
        overflow: hidden;
      }
      .fill {
        height: 100%;
        border-radius: inherit;
        background: var(--metric-color);
        transition: width 0.3s ease;
      }
      .value {
        flex: 0 0 auto;
        min-width: 68px;
        display: flex;
        flex-direction: column;
        align-items: flex-end;
        line-height: 1.2;
        font-variant-numeric: tabular-nums;
        white-space: nowrap;
      }
      .share {
        font-size: var(--ha-font-size-s, 12px);
        font-weight: var(--ha-font-weight-bold, 600);
        color: var(--metric-color);
      }
      .detail {
        font-size: var(--ha-font-size-xs, 10px);
        color: var(--secondary-text-color);
      }
      .empty {
        grid-column: 1 / -1;
        display: flex;
        align-items: center;
        gap: var(--ha-space-2, 8px);
        color: var(--secondary-text-color);
        padding: var(--ha-space-4, 16px) var(--ha-space-1, 4px);
      }
    `;
  }
}

class DockerMonitorCardEditor extends HTMLElement {
  constructor() {
    super();
    this._config = {};
    this._hass = null;
  }

  setConfig(config) {
    this._config = config;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _schema() {
    const t = (key) => localize(this._hass, key);
    return [
      { name: "title", selector: { text: {} } },
      {
        name: "devices",
        selector: {
          device: {
            multiple: true,
            filter: { integration: "docker_monitor" },
          },
        },
      },
      {
        name: "mode",
        selector: {
          select: {
            mode: "dropdown",
            options: [
              { value: "all", label: t("editor.mode_all") },
              { value: "problems", label: t("editor.mode_problems") },
            ],
          },
        },
      },
      {
        name: "sort",
        selector: {
          select: {
            mode: "dropdown",
            options: [
              { value: "name", label: t("editor.sort_name") },
              { value: "cpu", label: t("editor.sort_cpu") },
              { value: "memory", label: t("editor.sort_memory") },
              { value: "health", label: t("editor.sort_health") },
            ],
          },
        },
      },
      {
        name: "sort_direction",
        selector: {
          select: {
            mode: "dropdown",
            options: [
              { value: "asc", label: t("editor.direction_asc") },
              { value: "desc", label: t("editor.direction_desc") },
            ],
          },
        },
      },
      {
        name: "columns",
        selector: { number: { min: 1, max: MAX_COLUMNS, mode: "box" } },
      },
      {
        name: "cpu_warning",
        selector: { number: { min: 0, max: 100, mode: "box", unit_of_measurement: "%" } },
      },
      {
        name: "memory_warning",
        selector: { number: { min: 0, max: 100, mode: "box", unit_of_measurement: "%" } },
      },
      { name: "show_unavailable", selector: { boolean: {} } },
    ];
  }

  _labels(schema) {
    return localize(this._hass, EDITOR_LABEL_KEYS[schema.name] ?? schema.name);
  }

  _render() {
    if (!this._hass) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (schema) => this._labels(schema);
      this._form.addEventListener("value-changed", (ev) => {
        const config = { type: "custom:docker-monitor-card", ...this._config, ...ev.detail.value };
        for (const [key, value] of Object.entries(config)) {
          if (value === "" || value == null) delete config[key];
        }
        this.dispatchEvent(
          new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true })
        );
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.schema = this._schema();
    this._form.data = {
      title: this._config.title ?? "",
      devices: this._config.devices ?? [],
      mode: this._config.mode ?? DEFAULT_MODE,
      sort: this._config.sort ?? DEFAULT_SORT,
      sort_direction: this._config.sort_direction,
      columns: this._config.columns ?? DEFAULT_COLUMNS,
      cpu_warning: this._config.cpu_warning ?? DEFAULT_CPU_WARNING,
      memory_warning: this._config.memory_warning ?? DEFAULT_MEMORY_WARNING,
      show_unavailable: this._config.show_unavailable ?? true,
    };
  }
}

// The module is evaluated once per URL, and the URL carries the integration
// version: upgrading without a restart loads it a second time.
if (!customElements.get("docker-monitor-card")) {
  customElements.define("docker-monitor-card", DockerMonitorCard);
  customElements.define("docker-monitor-card-editor", DockerMonitorCardEditor);

  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "docker-monitor-card",
    name: "Docker Monitor Card",
    description: "Lists Docker containers with their health check status, CPU and memory usage.",
    preview: true,
    documentationURL: "https://github.com/roquerodrigo/ha-docker-monitor",
  });

  console.info("%c docker-monitor-card ", "background:#2496ED;color:#fff;border-radius:3px", "loaded");
}
