/* Casca estatica (Etapa 1): navegacao entre paginas e alternador de tema.
 *
 * Sem chamadas ao Python por enquanto: a ponte (Etapa 4) pluga em
 * window.App.emit/onEvent e substitui os blocos vazios de estado.
 */

(function () {
  "use strict";

  var PAGES = {
    dashboard: {
      title: "Visão geral",
      breadcrumb: "ZABBIX / AMBIENTE",
      subtitle: "Ambiente, próximas ações e resumo da planilha."
    },
    import: {
      title: "Importação de câmeras",
      breadcrumb: "ZABBIX / IMPORTAÇÃO",
      subtitle: "Planilha, revisão linha a linha e envio com relatório."
    },
    settings: {
      title: "Configurações",
      breadcrumb: "ZABBIX / CONFIGURAÇÕES",
      subtitle: "Conexão, aparência e a sessão atual."
    }
  };

  var pageTitle = document.getElementById("page-title");
  var pageSubtitle = document.getElementById("page-subtitle");
  var pageBreadcrumb = document.getElementById("page-breadcrumb");
  var navItems = Array.prototype.slice.call(
    document.querySelectorAll(".nav-item")
  );
  var pages = Array.prototype.slice.call(document.querySelectorAll(".page"));

  function setPage(key) {
    var meta = PAGES[key];
    if (!meta) return;
    navItems.forEach(function (item) {
      item.classList.toggle("is-active", item.dataset.page === key);
    });
    pages.forEach(function (pagina) {
      var ativa = pagina.dataset.page === key;
      pagina.classList.toggle("is-active", ativa);
      pagina.hidden = !ativa;
    });
    pageTitle.textContent = meta.title;
    pageSubtitle.textContent = meta.subtitle;
    pageBreadcrumb.textContent = meta.breadcrumb;
  }

  navItems.forEach(function (item) {
    item.addEventListener("click", function () {
      setPage(item.dataset.page);
    });
  });

  /* -------------------------------------------------------------- tema */
  var root = document.documentElement;
  var themeButton = document.getElementById("theme-button");
  var themeIconUse = document.getElementById("theme-icon-use");

  function setTheme(mode) {
    var dark = mode !== "light";
    root.dataset.theme = dark ? "dark" : "light";
    /* O icone mostra o destino (como no ThemeButton do Qt): sol no escuro,
       lua no claro — e o rotulo acessivel acompanha o destino. */
    themeIconUse.setAttribute("href", dark ? "#i-sun" : "#i-moon");
    var label = dark ? "Mudar para o tema claro" : "Mudar para o tema escuro";
    themeButton.title = label;
    themeButton.setAttribute("aria-label", label);
    try {
      window.localStorage.setItem("importador-zabbix:theme", root.dataset.theme);
    } catch (err) {
      /* storage indisponivel (ex.: origem file://): o tema vale sem persistir */
    }
    document.querySelectorAll(".segment").forEach(function (seg) {
      seg.setAttribute("aria-pressed", String(seg.id === "theme-" + root.dataset.theme + "-button"));
    });
    /* Etapa 4: persiste nas preferencias do Python quando a ponte existe. */
    var themeApi = window.pywebview && window.pywebview.api;
    if (themeApi && typeof themeApi.set_theme === "function") {
      Promise.resolve(themeApi.set_theme(root.dataset.theme)).catch(function () {});
    }
  }

  var temaSalvo = null;
  try {
    temaSalvo = window.localStorage.getItem("importador-zabbix:theme");
  } catch (err) {
    temaSalvo = null;
  }
  setTheme(temaSalvo === "light" ? "light" : "dark");

  themeButton.addEventListener("click", function () {
    setTheme(root.dataset.theme === "dark" ? "light" : "dark");
  });

  /* ------------------------------------------------- superficie de eventos
   * Etapa 1: apenas registro local. Na Etapa 4, o Python chama
   * window.App.emit(kind, payload) e cada tela assina o seu kind aqui. */
  var handlers = {};
  window.App = {
    on: function (kind, handler) {
      (handlers[kind] = handlers[kind] || []).push(handler);
    },
    emit: function (kind, payload) {
      (handlers[kind] || []).forEach(function (handler) {
        handler(payload);
      });
    }
  };

  /* ------------------------------------------------------------ login
   * Etapa 2: tela estatica com comportamento local completo (validacao,
   * erro inline, busy, olho da senha, servidor elidido e configuracoes).
   * O submit emite "login:submit" e chama pywebview.api.login quando a
   * ponte existir; na Etapa 4 o Python assume os dois caminhos. */
  var DEFAULT_SERVER_URL = "https://howbe.clouditservice.com.br"; /* espelho de DEFAULT_URL em main_window.py */
  var DEFAULT_PORT = "10051"; /* espelho de core.DEFAULT_PORT */

  var loginScreen = document.getElementById("screen-login");
  var shell = document.getElementById("app-shell");
  var loginForm = document.getElementById("login-form");
  var usernameInput = document.getElementById("username-input");
  var passwordInput = document.getElementById("password-input");
  var passwordEye = document.getElementById("password-eye");
  var eyeIconUse = document.getElementById("eye-icon-use");
  var loginButton = document.getElementById("login-button");
  var loginError = document.getElementById("login-error");
  var serverCard = document.getElementById("server-card");
  var serverUrlEl = document.getElementById("server-url");

  var serverUrl = DEFAULT_SERVER_URL;
  var serverPort = DEFAULT_PORT;
  var loginBusy = false;

  /* Eluisao NO MEIO (como a correcao do Qt): corte no fim esconderia o
     dominio; aqui mantem inicio e fim e o completo fica no title. */
  var measureCtx = document.createElement("canvas").getContext("2d");
  function elideMiddle(text, width) {
    if (!text || width <= 0) return text;
    measureCtx.font = window.getComputedStyle(serverUrlEl).font;
    if (measureCtx.measureText(text).width <= width) return text;
    var ellipsis = "…";
    var budget = width - measureCtx.measureText(ellipsis).width;
    if (budget <= 0) return ellipsis;
    var prefixLen = Math.ceil(text.length / 2);
    var suffixLen = Math.floor(text.length / 2);
    function fits() {
      var w = measureCtx.measureText(text.slice(0, prefixLen)).width
        + measureCtx.measureText(text.slice(text.length - suffixLen)).width;
      return w <= budget;
    }
    while (!fits() && (prefixLen > 0 || suffixLen > 0)) {
      if (prefixLen >= suffixLen && prefixLen > 0) prefixLen -= 1;
      else if (suffixLen > 0) suffixLen -= 1;
    }
    return text.slice(0, prefixLen) + ellipsis
      + (suffixLen > 0 ? text.slice(text.length - suffixLen) : "");
  }

  function renderServer() {
    var shown = serverUrl ? serverUrl : "—";
    serverUrlEl.textContent = elideMiddle(shown, serverUrlEl.clientWidth);
    serverUrlEl.title = serverUrl;
  }

  function setServer(url) {
    serverUrl = (url || "").trim();
    renderServer();
  }

  if (typeof window.ResizeObserver === "function") {
    new window.ResizeObserver(renderServer).observe(serverCard);
  }
  window.addEventListener("resize", renderServer);

  function showError(message) {
    loginError.textContent = message;
    loginError.classList.remove("is-info");
    loginError.hidden = false;
    usernameInput.setAttribute("aria-invalid", "true");
    passwordInput.setAttribute("aria-invalid", "true");
  }

  function showInfo(message) {
    loginError.textContent = message;
    loginError.classList.add("is-info");
    loginError.hidden = false;
  }

  function clearError() {
    loginError.textContent = "";
    loginError.hidden = true;
    usernameInput.removeAttribute("aria-invalid");
    passwordInput.removeAttribute("aria-invalid");
  }

  function setBusy(busy) {
    loginBusy = busy;
    usernameInput.disabled = busy;
    passwordInput.disabled = busy;
    passwordEye.disabled = busy;
    loginButton.disabled = busy;
    loginButton.textContent = busy ? "Conectando..." : "Entrar";
  }

  function submitLogin() {
    if (loginBusy) return Promise.resolve();
    var username = usernameInput.value.trim();
    var password = passwordInput.value;
    if (!username || !password) {
      showError("Informe usuário e senha.");
      (username ? passwordInput : usernameInput).focus();
      return Promise.resolve();
    }
    clearError();
    setBusy(true);
    window.App.emit("login:submit", {
      username: username, password: password, url: serverUrl, port: serverPort
    });
    var api = window.pywebview && window.pywebview.api;
    if (api && typeof api.login === "function") {
      return Promise.resolve(api.login(serverUrl, username, password))
        .then(function (result) {
          if (result && result.demo) {
            setBusy(false);
            showInfo("Demonstração (Etapa 2): o login real chega na Etapa 4.");
          }
        })
        .catch(function (err) {
          setBusy(false);
          showError("Falha na conexão: " + (err && err.message ? err.message : err));
        });
    }
    setBusy(false);
    showInfo("Demonstração (Etapa 2): o login real chega na Etapa 4.");
    return Promise.resolve();
  }

  loginForm.addEventListener("submit", function (event) {
    event.preventDefault();
    submitLogin();
  });

  /* Enter no usuario vai para a senha (como o returnPressed do Qt). */
  usernameInput.addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      event.preventDefault();
      passwordInput.focus();
    }
  });

  passwordEye.addEventListener("click", function () {
    var showing = passwordInput.type === "password";
    passwordInput.type = showing ? "text" : "password";
    eyeIconUse.setAttribute("href", showing ? "#i-eye-off" : "#i-eye");
    var label = showing ? "Ocultar a senha" : "Mostrar a senha";
    passwordEye.title = label;
    passwordEye.setAttribute("aria-label", label);
  });

  /* ------------------------------------------------------- configuracoes */
  var settingsModal = document.getElementById("settings-modal");
  var settingsForm = document.getElementById("settings-form");
  var settingsUrl = document.getElementById("settings-url");
  var settingsPort = document.getElementById("settings-port");
  var settingsError = document.getElementById("settings-error");
  var settingsCancel = document.getElementById("settings-cancel");

  function openSettings() {
    settingsUrl.value = serverUrl || DEFAULT_SERVER_URL;
    settingsPort.value = serverPort;
    settingsError.hidden = true;
    settingsModal.hidden = false;
    settingsUrl.focus();
  }

  function closeSettings() {
    settingsModal.hidden = true;
  }

  document.getElementById("login-settings-button").addEventListener("click", openSettings);
  settingsCancel.addEventListener("click", closeSettings);
  settingsModal.addEventListener("click", function (event) {
    if (event.target === settingsModal) closeSettings();
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !settingsModal.hidden) closeSettings();
  });

  settingsForm.addEventListener("submit", function (event) {
    event.preventDefault();
    var url = settingsUrl.value.trim() || DEFAULT_SERVER_URL;
    var port = Number(settingsPort.value);
    if (!Number.isInteger(port) || port < 1 || port > 65535) {
      settingsError.textContent = "Porta inválida: informe um número entre 1 e 65535.";
      settingsError.hidden = false;
      settingsPort.focus();
      return;
    }
    serverPort = String(port);
    setServer(url);
    closeSettings();
    window.App.emit("settings:saved", { url: serverUrl, port: serverPort });
    var api = window.pywebview && window.pywebview.api;
    if (api && typeof api.save_settings === "function") {
      Promise.resolve(api.save_settings(serverUrl, serverPort)).catch(function () {});
    }
  });

  /* ------------------------------------------------------- importacao
   * Etapa 3 (estatica): stepper, opcoes, preview com busca/ordenacao e
   * pills, e a secao de Envio. Nasce com a planilha demo dos screenshots;
   * a Etapa 4 substitui os dados via eventos (sheet:loaded etc.). */
  var stepperSteps = Array.prototype.slice.call(document.querySelectorAll(".step"));
  var prefixInput = document.getElementById("prefix-input");
  var suffixInput = document.getElementById("suffix-input");
  var proxySelect = document.getElementById("proxy-select");
  var fileLabel = document.getElementById("file-label");
  var previewSearch = document.getElementById("preview-search");
  var previewCounter = document.getElementById("preview-counter");
  var previewSummary = document.getElementById("preview-summary");
  var previewTbody = document.getElementById("preview-tbody");
  var importButton = document.getElementById("import-button");
  var importButtonText = document.getElementById("import-button-text");
  var cancelImportButton = document.getElementById("cancel-import-button");
  var progressWrap = document.getElementById("progress-wrap");
  var progressFill = document.getElementById("progress-fill");
  var progressText = document.getElementById("progress-text");

  function typedValue(input) {
    var v = input.value;
    return v.trim() ? v : "";
  }

  function setStep(current) {
    stepperSteps.forEach(function (step, index) {
      var state = index < current ? "done" : index === current ? "current" : "upcoming";
      step.dataset.state = state;
      step.querySelector(".step-dot").textContent = state === "done" ? "✓" : String(index + 1);
      var line = step.querySelector(".step-line");
      if (line) line.classList.toggle("is-done", index < current);
    });
  }

  var DEMO_ROWS = [
    { line: 2, original: "CAM-ENTRADA-PRINCIPAL", normalized: "CAM-ENTRADA-PRINCIPAL", ip: "10.0.0.10", mac: "AA-BB-CC-00-00-01", vendor: "Hikvision", model: "DS-2CD2043G2-I", tag: "site:MATRIZ", description: "Camera do portao principal", unit: "AME-STP2", status: "OK", kind: "success" },
    { line: 3, original: "CAM-ESTACIONAMENTO", normalized: "CAM-ESTACIONAMENTO", ip: "10.0.0.11", mac: "AA-BB-CC-00-00-02", vendor: "Dahua", model: "IPC-HFW1234E-Z", tag: "site:MATRIZ", description: "Camera do estacionamento", unit: "AME-STP2", status: "OK", kind: "success" },
    { line: 4, original: "CAM-CORREDOR-FUNDO", normalized: "CAM-CORREDOR-FUNDO", ip: "10.0.0.12", mac: "AA-BB-CC-00-00-03", vendor: "Dahua", model: "IPC-HFW1234E-Z", tag: "site:MATRIZ", description: "Corredor de fundo", unit: "AME-STP2", status: "OK", kind: "success" },
    { line: 5, original: "CAM-PORTARIA-SERVICOS", normalized: "CAM-PORTARIA-SERVICOS", ip: "10.0.0.13", mac: "AA-BB-CC-00-00-04", vendor: "Hikvision", model: "DS-2CD2143G2-I", tag: "site:MATRIZ", description: "Portaria de servicos", unit: "AME-STP2", status: "OK", kind: "success" },
    { line: 6, original: "CAM-RECEPCAO", normalized: "CAM-RECEPCAO", ip: "10.0.0.14", mac: "AA-BB-CC-00-00-05", vendor: "Hikvision", model: "DS-2CD2043G2-I", tag: "site:MATRIZ", description: "Recepcao", unit: "AME-STP2", status: "OK", kind: "success" },
    { line: 7, original: "CAM-DOCA-01", normalized: "CAM-DOCA-01", ip: "10.0.0.15", mac: "AA-BB-CC-00-00-06", vendor: "Intelbras", model: "VIP-1230-B", tag: "site:CD", description: "Doca de carga 1", unit: "CD-LOG", status: "OK", kind: "success" }
  ];

  var previewRows = DEMO_ROWS.slice();
  var visibleExtraCols = { Tag: true, Description: true, Unidade: true };
  var sortColumn = 0;
  var sortAscending = true;
  var sheetLoaded = true;
  var sheetValid = DEMO_ROWS.length;
  var sheetHasErrors = false;
  var sessionConnected = true; /* demo da Etapa 3; Etapa 4 dirige pelo evento */
  var importing = false;

  function rowValues(row) {
    return [
      String(row.line), row.original,
      typedValue(prefixInput) + row.normalized + typedValue(suffixInput),
      row.ip, row.mac, row.vendor, row.model, row.tag, row.description, row.unit,
      row.status
    ];
  }

  function updateSortIndicators() {
    document.querySelectorAll(".th-button").forEach(function (button) {
      var ind = button.querySelector(".sort-ind");
      var col = Number(button.dataset.sort);
      ind.textContent = col === sortColumn ? (sortAscending ? "▲" : "▼") : "";
    });
  }

  function renderPreview() {
    var term = previewSearch.value.trim().toLowerCase();
    var visible = previewRows.filter(function (row) {
      return !term || rowValues(row).join(" ").toLowerCase().indexOf(term) !== -1;
    });
    var sorted = visible.slice().sort(function (a, b) {
      var av = rowValues(a)[sortColumn];
      var bv = rowValues(b)[sortColumn];
      var cmp = sortColumn === 0
        ? Number(av) - Number(bv)
        : String(av).localeCompare(String(bv), "pt-BR", { numeric: true });
      return sortAscending ? cmp : -cmp;
    });
    previewTbody.textContent = "";
    sorted.forEach(function (row) {
      var tr = document.createElement("tr");
      rowValues(row).forEach(function (value, col) {
        var td = document.createElement("td");
        if (col === 10) {
          var pill = document.createElement("span");
          pill.className = "status-pill";
          pill.dataset.kind = row.kind || "neutral";
          pill.textContent = value;
          pill.title = value;
          td.appendChild(pill);
        } else {
          td.textContent = value;
          td.title = value;
        }
        tr.appendChild(td);
      });
      previewTbody.appendChild(tr);
    });
    var table = document.getElementById("preview-table");
    table.classList.toggle("hide-tag", !visibleExtraCols.Tag);
    table.classList.toggle("hide-description", !visibleExtraCols.Description);
    table.classList.toggle("hide-unit", !visibleExtraCols.Unidade);
    if (!previewRows.length) previewCounter.textContent = "";
    else if (term) previewCounter.textContent = visible.length + " de " + previewRows.length + " linhas";
    else previewCounter.textContent = previewRows.length + (previewRows.length === 1 ? " linha" : " linhas");
    updateSortIndicators();
  }

  previewSearch.addEventListener("input", renderPreview);
  document.querySelectorAll(".th-button").forEach(function (button) {
    button.addEventListener("click", function () {
      var col = Number(button.dataset.sort);
      if (col === sortColumn) sortAscending = !sortAscending;
      else { sortColumn = col; sortAscending = true; }
      renderPreview();
    });
  });
  [prefixInput, suffixInput].forEach(function (input) {
    input.addEventListener("input", renderPreview);
  });

  /* multiselect de grupos/templates (espelho do MultiSelectCombo do Qt) */
  var MULTI_PLACEHOLDERS = {
    groups: "Nenhum grupo selecionado",
    templates: "Nenhum template selecionado"
  };
  var multiselects = Array.prototype.slice.call(document.querySelectorAll(".multiselect"));

  function selectedValues(root) {
    return Array.prototype.slice.call(root.querySelectorAll('input[type="checkbox"]:checked'))
      .map(function (box) { return box.value; });
  }

  function refreshMultiText(root) {
    var key = root.dataset.multiselect;
    var boxes = Array.prototype.slice.call(root.querySelectorAll('input[type="checkbox"]:checked'));
    var labels = boxes.map(function (box) {
      var opt = box.closest(".multiselect-option");
      return opt ? opt.textContent.trim() : box.value;
    });
    var text = root.querySelector(".multiselect-text");
    if (!labels.length) text.textContent = MULTI_PLACEHOLDERS[key] || "";
    else if (labels.length <= 2) text.textContent = labels.join("; ");
    else text.textContent = labels.slice(0, 2).join("; ") + " (+" + (labels.length - 2) + ")";
  }

  function collectOptions() {
    var groupsRoot = document.querySelector('[data-multiselect="groups"]');
    var templatesRoot = document.querySelector('[data-multiselect="templates"]');
    return {
      prefix: typedValue(prefixInput),
      suffix: typedValue(suffixInput),
      groups: groupsRoot ? selectedValues(groupsRoot) : [],
      templates: templatesRoot ? selectedValues(templatesRoot) : [],
      proxy: proxySelect.value
    };
  }

  function emitOptionsChanged() {
    window.App.emit("options:changed", collectOptions());
    updateImportButton();
    apiCall("set_options", [collectOptions()]);
  }

  multiselects.forEach(function (root) {
    var button = root.querySelector(".multiselect-button");
    var panel = root.querySelector(".multiselect-panel");
    button.addEventListener("click", function (event) {
      event.stopPropagation();
      var willOpen = panel.hidden;
      multiselects.forEach(function (other) {
        other.querySelector(".multiselect-panel").hidden = true;
        other.querySelector(".multiselect-button").setAttribute("aria-expanded", "false");
      });
      panel.hidden = !willOpen;
      button.setAttribute("aria-expanded", String(willOpen));
    });
    root.querySelectorAll('input[type="checkbox"]').forEach(function (box) {
      box.addEventListener("change", function () {
        refreshMultiText(root);
        emitOptionsChanged();
      });
    });
    refreshMultiText(root);
  });
  document.addEventListener("click", function (event) {
    multiselects.forEach(function (root) {
      if (!root.contains(event.target)) {
        root.querySelector(".multiselect-panel").hidden = true;
        root.querySelector(".multiselect-button").setAttribute("aria-expanded", "false");
      }
    });
  });
  proxySelect.addEventListener("change", emitOptionsChanged);

  /* envio: estado do botao espelha _update_import_button do Qt */
  function updateImportButton() {
    if (importing) {
      importButton.disabled = true;
      setStep(3);
      return;
    }
    if (!sheetLoaded || !previewRows.length) {
      importButton.disabled = true;
      importButtonText.textContent = "Importar câmeras";
      setStep(0);
    } else if (sheetHasErrors) {
      importButton.disabled = true;
      importButtonText.textContent = "Corrija os erros na planilha";
      setStep(2);
    } else if (!sessionConnected) {
      importButton.disabled = true;
      importButtonText.textContent = "Conecte ao Zabbix primeiro";
      setStep(0);
    } else if (!collectOptions().groups.length) {
      importButton.disabled = true;
      importButtonText.textContent = "Marque ao menos um grupo";
      setStep(1);
    } else {
      importButton.disabled = false;
      importButtonText.textContent = "Importar " + sheetValid + " câmeras";
      setStep(2);
    }
  }

  function setImportingState(active) {
    importing = active;
    importButton.disabled = true;
    cancelImportButton.hidden = !active;
    progressWrap.hidden = !active;
    if (active) {
      progressFill.style.width = "0%";
      progressText.textContent = "";
      setStep(3);
    } else {
      updateImportButton();
    }
  }

  function setProgress(index, total, host) {
    progressFill.style.width = total > 0 ? String((index / total) * 100) + "%" : "0%";
    progressText.textContent = index + "/" + total + " · " + host;
  }

  function applySheet(payload) {
    previewRows = (payload && payload.rows) || [];
    if (payload && payload.columnsFound) {
      ["Tag", "Description", "Unidade"].forEach(function (col) {
        visibleExtraCols[col] = payload.columnsFound.indexOf(col) !== -1;
      });
    }
    sheetLoaded = previewRows.length > 0;
    sheetValid = payload && typeof payload.valid === "number" ? payload.valid : previewRows.length;
    sheetHasErrors = Boolean(payload && payload.hasErrors);
    if (payload && payload.fileLabel) fileLabel.textContent = payload.fileLabel;
    if (payload && payload.summary) previewSummary.textContent = payload.summary;
    renderPreview();
    updateImportButton();
  }

  function apiCall(method, args) {
    var api = window.pywebview && window.pywebview.api;
    if (api && typeof api[method] === "function") {
      return Promise.resolve(api[method].apply(api, args)).catch(function () {});
    }
    return Promise.resolve();
  }

  document.getElementById("choose-file-button").addEventListener("click", function () {
    window.App.emit("sheet:choose-requested", {});
    apiCall("pick_file", []);
  });
  document.getElementById("download-template-button").addEventListener("click", function () {
    window.App.emit("template:download-requested", {});
    apiCall("download_template", []);
  });
  importButton.addEventListener("click", function () {
    if (importButton.disabled || importing) return;
    var options = collectOptions();
    window.App.emit("import:requested", options);
    apiCall("import_rows", [options]);
  });
  cancelImportButton.addEventListener("click", function () {
    window.App.emit("import:cancel-requested", {});
    apiCall("cancel_import", []);
  });

  window.App.on("sheet:loaded", applySheet);
  window.App.on("import:started", function () { setImportingState(true); });
  window.App.on("import:progress", function (p) {
    setImportingState(true);
    if (!p) return;
    setProgress(p.index, p.total, p.host || "");
    if (p.status === "created" || p.status === "exists") {
      var changed = false;
      previewRows.forEach(function (row) {
        if (rowValues(row)[2] === p.host) {
          row.status = p.status === "created" ? "OK — criado" : "Já existia";
          row.kind = p.status === "created" ? "success" : "warning";
          changed = true;
        }
      });
      if (changed) renderPreview();
    }
  });
  window.App.on("import:finished", function (p) {
    setImportingState(false);
    if (p && p.results) {
      p.results.forEach(function (result) {
        previewRows.forEach(function (row) {
          if (String(row.line) === String(result.line)) {
            row.status = result.statusText;
            row.kind = result.kind;
          }
        });
      });
      renderPreview();
    }
  });
  window.App.on("session:connected", function () {
    sessionConnected = true;
    updateImportButton();
  });
  window.App.on("session:disconnected", function () {
    sessionConnected = false;
    updateImportButton();
  });

  window.App.setStep = setStep;
  window.App.setImportingState = setImportingState;
  window.App.setProgress = setProgress;

  renderPreview();
  updateImportButton();

  /* ------------------------------------------------- ponte Etapa 4: toasts */
  var toastsBox = document.getElementById("toasts");
  var TOAST_ICONS = { success: "✓", warning: "!", error: "×", info: "i" };
  var TOAST_DEFAULT_MS = { success: 4000, warning: 6000, error: 9000, info: 4000 };

  function showToast(message, kind, durationMs) {
    kind = TOAST_ICONS[kind] ? kind : "info";
    var item = document.createElement("div");
    item.className = "toast";
    item.dataset.kind = kind;
    var icon = document.createElement("span");
    icon.className = "toast-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = TOAST_ICONS[kind];
    var text = document.createElement("span");
    text.className = "toast-message";
    text.textContent = message;
    var close = document.createElement("button");
    close.type = "button";
    close.className = "toast-close";
    close.setAttribute("aria-label", "Fechar aviso");
    close.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#i-x"></use></svg>';
    var timer = null;
    function dismiss() {
      window.clearTimeout(timer);
      item.remove();
    }
    close.addEventListener("click", dismiss);
    item.appendChild(icon);
    item.appendChild(text);
    item.appendChild(close);
    toastsBox.appendChild(item);
    while (toastsBox.children.length > 5) toastsBox.firstChild.remove();
    var ms = typeof durationMs === "number" && durationMs > 0
      ? durationMs : TOAST_DEFAULT_MS[kind];
    timer = window.setTimeout(dismiss, ms);
  }
  window.App.toast = showToast;
  window.App.on("toast", function (p) {
    if (p) showToast(p.message || "", p.kind || "info", p.durationMs);
  });

  /* ------------------------------------------- ponte Etapa 4: dialogos */
  var appModal = document.getElementById("app-modal");
  var appModalTitle = document.getElementById("app-modal-title");
  var appModalMessage = document.getElementById("app-modal-message");
  var appModalOk = document.getElementById("app-modal-ok");
  var appModalCancel = document.getElementById("app-modal-cancel");
  var modalResolver = null;

  function openAppModal(title, message, confirmText, cancelText, resolver) {
    appModalTitle.textContent = title || "";
    appModalMessage.textContent = message || "";
    appModalOk.textContent = confirmText || "OK";
    appModalCancel.textContent = cancelText || "Cancelar";
    appModalCancel.hidden = !resolver;
    modalResolver = resolver;
    appModal.hidden = false;
    appModalOk.focus();
  }

  function closeAppModal(value) {
    appModal.hidden = true;
    var resolver = modalResolver;
    modalResolver = null;
    if (resolver) resolver(value);
  }

  appModalOk.addEventListener("click", function () { closeAppModal(true); });
  appModalCancel.addEventListener("click", function () { closeAppModal(false); });
  appModal.addEventListener("click", function (event) {
    if (event.target === appModal) closeAppModal(false);
  });

  window.App.dialogInfo = function (title, message) {
    return new Promise(function (resolve) {
      openAppModal(title, message, "OK", "", function (v) { resolve(v); });
      modalResolver = null; /* info nao devolve resultado ao Python */
    });
  };
  window.App.confirm = function (title, message, confirmText, cancelText) {
    return new Promise(function (resolve) {
      openAppModal(title, message, confirmText || "OK", cancelText || "Cancelar", resolve);
    });
  };

  window.App.on("dialog:info", function (p) {
    if (p) window.App.dialogInfo(p.title, p.message);
  });
  window.App.on("dialog:confirm", function (p) {
    if (!p) return;
    window.App.confirm(p.title, p.message, p.confirmText, p.cancelText)
      .then(function (value) {
        apiCall("dialog_result", [p.id, Boolean(value)]);
      });
  });

  /* ------------------------------------------- ponte Etapa 4: carregando */
  var loadingScreen = document.getElementById("screen-loading");
  var loadingServer = document.getElementById("loading-server");
  var loadingHint = document.getElementById("loading-hint");
  var slowHintTimer = null;

  window.App.on("login:loading", function (p) {
    loadingServer.textContent = (p && p.url) || "";
    loadingHint.textContent = "";
    window.clearTimeout(slowHintTimer);
    slowHintTimer = window.setTimeout(function () {
      loadingHint.textContent = "Está demorando mais que o normal — confira a rede e a URL do servidor.";
    }, 6000);
    showScreen("loading");
  });
  window.App.on("session:connected", function () {
    window.clearTimeout(slowHintTimer);
  });
  window.App.on("login:error", function () {
    window.clearTimeout(slowHintTimer);
    showScreen("login");
  });

  /* ------------------------------------------- ponte Etapa 4: sessao/casca */
  var connectionBadge = document.getElementById("connection-badge");
  var connectionDot = document.getElementById("connection-dot");
  var connectionTitle = document.getElementById("connection-title");
  var connectionText = document.getElementById("connection-text");
  var logoutButton = document.getElementById("logout-button");
  var refreshButton = document.getElementById("refresh-button");
  var avatarButton = document.getElementById("avatar");
  var envBanner = document.getElementById("env-banner");
  var sessionBadge = document.getElementById("session-badge");
  var sessionUserLabel = document.getElementById("session-user-label");
  var settingsPageUrl = document.getElementById("settings-page-url");
  var settingsPagePort = document.getElementById("settings-page-port");
  var actionImportButton = document.getElementById("action-import-button");

  function initialsOf(username) {
    var parts = String(username || "").trim().split(/[^A-Za-zÀ-ÿ0-9]+/).filter(Boolean);
    var first = parts[0] || "";
    var second = parts[1] || "";
    var ini = (first.charAt(0) + second.charAt(0)).toUpperCase();
    return ini || "?";
  }

  function setRefreshing(active) {
    refreshButton.disabled = active || !sessionConnected;
    refreshButton.title = active ? "Atualizando..." : "Reler o ambiente do Zabbix";
    refreshButton.setAttribute("aria-label", refreshButton.title);
  }

  function requestRefresh() {
    if (!sessionConnected) return;
    setRefreshing(true);
    var api = window.pywebview && window.pywebview.api;
    if (api && typeof api.refresh_options === "function") {
      Promise.resolve(api.refresh_options()).catch(function () { setRefreshing(false); });
    } else {
      setRefreshing(false);
    }
  }

  function applyState(state) {
    if (!state) return;
    var connected = Boolean(state.connected);
    sessionConnected = connected;
    connectionBadge.textContent = connected
      ? "● Conectado · Zabbix " + (state.version || "?") : "Sem conexão";
    connectionBadge.classList.toggle("is-connected", connected);
    connectionDot.classList.toggle("is-connected", connected);
    connectionTitle.textContent = connected
      ? "Conectado · Zabbix " + (state.version || "?") : "Desconectado";
    connectionText.textContent = connected
      ? "Sessão ativa nesta máquina" : "Entre para começar";
    logoutButton.hidden = !connected;
    document.getElementById("settings-logout-button").disabled = !connected;
    setRefreshing(false);
    avatarButton.textContent = connected ? initialsOf(state.username) : "?";
    avatarButton.title = connected
      ? "Token de: " + (state.username || "") : "Token sem usuário identificado";
    envBanner.hidden = connected;
    document.getElementById("env-server").textContent = state.serverUrl || "—";
    document.getElementById("env-user").textContent = state.username || "—";
    document.getElementById("env-proxy").textContent = state.proxyName || "—";
    document.getElementById("env-port").textContent = state.port || "—";
    sessionBadge.textContent = connected ? "Conectado" : "Desconectado";
    sessionBadge.dataset.kind = connected ? "success" : "neutral";
    sessionUserLabel.textContent = connected
      ? "Usuário: " + (state.username || "—") : "—";
    if (document.activeElement !== settingsPageUrl) {
      settingsPageUrl.value = state.serverUrl || "";
    }
    if (document.activeElement !== settingsPagePort) {
      settingsPagePort.value = state.port || "";
    }
    updateImportButton();
  }
  window.App.on("session:state", applyState);

  window.App.on("session:connected", function (p) {
    passwordInput.value = "";
    if (p && p.username) avatarButton.title = "Token de: " + p.username;
  });
  window.App.on("session:disconnected", function () {
    passwordInput.value = "";
  });

  /* opcoes reais -> multiselects/proxy (preserva marcacoes, como no Qt) */
  function populateMultiselect(key, items) {
    var rootEl = document.querySelector('[data-multiselect="' + key + '"]');
    if (!rootEl) return;
    var panel = rootEl.querySelector(".multiselect-panel");
    var previously = selectedValues(rootEl);
    panel.textContent = "";
    (items || []).forEach(function (item) {
      var value = String(item[0]);
      var label = document.createElement("label");
      label.className = "multiselect-option";
      var box = document.createElement("input");
      box.type = "checkbox";
      box.value = value;
      box.checked = previously.indexOf(value) !== -1;
      box.addEventListener("change", function () {
        refreshMultiText(rootEl);
        emitOptionsChanged();
      });
      var span = document.createElement("span");
      span.textContent = String(item[1]);
      label.appendChild(box);
      label.appendChild(span);
      panel.appendChild(label);
    });
    refreshMultiText(rootEl);
  }

  function populateProxy(items, preferredId) {
    var current = proxySelect.value;
    proxySelect.textContent = "";
    var empty = document.createElement("option");
    empty.value = "";
    empty.textContent = "Sem proxy";
    proxySelect.appendChild(empty);
    (items || []).forEach(function (item) {
      var opt = document.createElement("option");
      opt.value = String(item[0]);
      opt.textContent = String(item[1]);
      proxySelect.appendChild(opt);
    });
    var wanted = preferredId !== undefined ? preferredId : current;
    var exists = Array.prototype.some.call(proxySelect.options, function (o) {
      return o.value === String(wanted);
    });
    proxySelect.value = exists ? String(wanted) : "";
  }

  window.App.on("options:ready", function (p) {
    if (!p) return;
    populateMultiselect("groups", p.groups);
    populateMultiselect("templates", p.templates);
    populateProxy(p.proxies, "");
    document.getElementById("stat-groups").textContent = String((p.groups || []).length);
    document.getElementById("stat-templates").textContent = String((p.templates || []).length);
    setRefreshing(false);
    emitOptionsChanged();
  });
  window.App.on("options:error", function () { setRefreshing(false); });

  refreshButton.addEventListener("click", requestRefresh);
  document.getElementById("settings-refresh-button").addEventListener("click", requestRefresh);
  avatarButton.addEventListener("click", function () { setPage("settings"); });
  logoutButton.addEventListener("click", function () { apiCall("logout", []); });
  document.getElementById("settings-logout-button").addEventListener("click", function () {
    apiCall("logout", []);
  });

  /* dashboard */
  document.getElementById("action-template-button").addEventListener("click", function () {
    document.getElementById("download-template-button").click();
  });
  document.getElementById("action-choose-button").addEventListener("click", function () {
    document.getElementById("choose-file-button").click();
  });
  actionImportButton.addEventListener("click", function () { setPage("import"); });
  document.getElementById("action-report-button").addEventListener("click", function () {
    apiCall("open_reports_folder", []);
  });
  window.App.on("dashboard:sheet", function (p) {
    if (!p) return;
    document.getElementById("stat-ready").textContent = String(p.ready);
    document.getElementById("stat-errors").textContent = String(p.errors);
    actionImportButton.disabled = !p.ready || p.errors > 0;
  });

  /* configuracoes da pagina (alem do modal do login) */
  document.getElementById("settings-save-button").addEventListener("click", function () {
    var port = Number(settingsPagePort.value);
    if (!Number.isInteger(port) || port < 1 || port > 65535) {
      showToast("Porta inválida: informe um número entre 1 e 65535.", "error");
      settingsPagePort.focus();
      return;
    }
    var url = settingsPageUrl.value.trim() || DEFAULT_SERVER_URL;
    serverPort = String(port);
    setServer(url);
    var api = window.pywebview && window.pywebview.api;
    if (api && typeof api.save_settings === "function") {
      Promise.resolve(api.save_settings(url, String(port))).catch(function () {});
    }
  });
  document.getElementById("theme-dark-button").addEventListener("click", function () {
    setTheme("dark");
  });
  document.getElementById("theme-light-button").addEventListener("click", function () {
    setTheme("light");
  });

  window.App.on("sheet:error", function () {
    applySheet({ rows: [], fileLabel: "Arquivo: —", summary: "Nenhuma planilha carregada.", valid: 0, hasErrors: false });
  });
  window.App.on("import:error", function (p) {
    setImportingState(false);
  });

  /* handshake: a fila do Python so descarrega quando ready() e chamado */
  var handshakeDone = false;
  function handshake() {
    if (handshakeDone) return;
    var api = window.pywebview && window.pywebview.api;
    if (!api || typeof api.ready !== "function") return;
    handshakeDone = true;
    Promise.resolve(api.ready()).then(function (state) {
      if (!state) return;
      if (state.serverUrl) setServer(state.serverUrl);
      if (state.port) {
        serverPort = String(state.port);
        settingsPort.value = state.port;
      }
      if (state.version) {
        document.getElementById("brand-version").textContent = "v" + state.version;
      }
      if (state.theme) setTheme(state.theme);
    }).catch(function () {});
  }
  window.addEventListener("pywebviewready", handshake);
  handshake();

  /* ------------------------------------------------------------ telas */
  function showScreen(name) {
    loginScreen.hidden = name !== "login";
    loadingScreen.hidden = name !== "loading";
    shell.hidden = name !== "shell";
    toastsBox.classList.toggle("is-shell", name === "shell");
    if (name === "shell") setPage("dashboard");
  }
  window.App.on("session:connected", function () { showScreen("shell"); });
  window.App.on("session:disconnected", function () { showScreen("login"); });
  window.App.on("server:changed", function (payload) {
    setServer(typeof payload === "string" ? payload : payload && payload.url);
  });
  window.App.on("login:error", function (message) {
    setBusy(false);
    showError(String(message || "Falha na conexão."));
  });
  window.App.on("login:busy", function () { setBusy(true); });

  setServer(serverUrl);
  setPage("dashboard");

  /* Dev: ?screen=shell abre direto na casca (conferencia da Etapa 1). */
  var screenParam = null;
  try {
    screenParam = new window.URLSearchParams(window.location.search).get("screen");
  } catch (err) {
    screenParam = null;
  }
  if (screenParam === "shell") showScreen("shell");
  else usernameInput.focus();
})();
