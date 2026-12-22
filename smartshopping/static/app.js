"use strict";

const state = {
  data: null,
  selectedListId: Number(localStorage.getItem("smartshopping-list")) || null,
  selectedStoreId: Number(localStorage.getItem("smartshopping-store")) || null,
  serialized: "",
  busy: false,
  currentSuggestions: [],
  suggestionIndex: -1,
  settingsPreviousFocus: null,
  pressTimer: null,
  pressStart: null,
};

const elements = {
  listNav: document.querySelector("#list-nav"),
  mobileListSelect: document.querySelector("#mobile-list-select"),
  listTitle: document.querySelector("#list-title"),
  itemCount: document.querySelector("#item-count"),
  addForm: document.querySelector("#add-form"),
  itemName: document.querySelector("#item-name"),
  itemQuantity: document.querySelector("#item-quantity"),
  autocomplete: document.querySelector(".autocomplete"),
  suggestionList: document.querySelector("#suggestion-list"),
  storeSelect: document.querySelector("#store-select"),
  runButton: document.querySelector("#run-button"),
  cancelRunButton: document.querySelector("#cancel-run-button"),
  storeHint: document.querySelector("#store-hint"),
  storeList: document.querySelector("#store-list"),
  storeForm: document.querySelector("#store-form"),
  storeName: document.querySelector("#store-name"),
  settingsListName: document.querySelector("#settings-list-name"),
  sortHint: document.querySelector("#sort-hint"),
  itemList: document.querySelector("#item-list"),
  emptyState: document.querySelector("#empty-state"),
  errorBanner: document.querySelector("#error-banner"),
  syncStatus: document.querySelector("#sync-status"),
  syncLabel: document.querySelector("#sync-label"),
  settingsButton: document.querySelector("#settings-button"),
  settingsModal: document.querySelector("#settings-modal"),
  settingsClose: document.querySelector("#settings-close"),
  itemInfoPopup: document.querySelector("#item-info-popup"),
  itemInfoName: document.querySelector("#item-info-name"),
  itemInfoPurchase: document.querySelector("#item-info-purchase"),
};

function makeElement(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function showError(message) {
  elements.errorBanner.textContent = message;
  elements.errorBanner.hidden = false;
}

function clearError() {
  elements.errorBanner.hidden = true;
  elements.errorBanner.textContent = "";
}

function setConnection(online, label) {
  elements.syncStatus.classList.toggle("online", online);
  elements.syncStatus.classList.toggle("offline", !online);
  elements.syncLabel.textContent = label;
}

async function api(path, options = {}) {
  const request = { ...options, headers: { ...(options.headers || {}) } };
  if (request.body) request.headers["Content-Type"] = "application/json";
  const response = await fetch(path, request);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(payload.error || "Die Anfrage ist fehlgeschlagen.");
    error.status = response.status;
    throw error;
  }
  return payload;
}

async function refresh(forceRender = false) {
  const parameters = new URLSearchParams();
  if (state.selectedListId) parameters.set("list_id", state.selectedListId);
  if (state.selectedStoreId) parameters.set("store_id", state.selectedStoreId);
  const data = await api(`/api/state?${parameters.toString()}`);
  const serialized = JSON.stringify(data);
  const changed = serialized !== state.serialized;
  state.data = data;
  state.serialized = serialized;
  state.selectedListId = data.selected_list_id;
  state.selectedStoreId = data.selected_store_id;
  if (data.selected_list_id) {
    localStorage.setItem("smartshopping-list", data.selected_list_id);
  }
  if (data.selected_store_id) {
    localStorage.setItem("smartshopping-store", data.selected_store_id);
  } else {
    localStorage.removeItem("smartshopping-store");
  }
  setConnection(true, "Familie synchronisiert");
  clearError();
  if (forceRender || changed || !elements.listTitle.dataset.ready) {
    render();
    elements.listTitle.dataset.ready = "true";
  }
}

function selectedList() {
  return state.data.lists.find((list) => list.id === state.data.selected_list_id);
}

function selectedStore() {
  const list = selectedList();
  return list?.stores.find((store) => store.id === state.data.selected_store_id);
}

function render() {
  if (!state.data) return;
  renderLists();
  renderHeading();
  renderStores();
  renderStoreManagement();
  renderItems();
  updateSuggestions();
}

function renderLists() {
  const fragment = document.createDocumentFragment();
  const mobileFragment = document.createDocumentFragment();
  for (const list of state.data.lists) {
    const button = makeElement("button", "list-button");
    button.type = "button";
    button.classList.toggle("active", list.id === state.data.selected_list_id);
    button.setAttribute("aria-pressed", String(list.id === state.data.selected_list_id));
    button.append(
      makeElement("span", "list-icon", list.icon),
      makeElement("span", "list-name", list.name),
      makeElement("span", "list-count", String(list.item_count)),
    );
    button.addEventListener("click", async () => {
      state.selectedListId = list.id;
      state.selectedStoreId = null;
      await perform(() => refresh(true));
    });
    fragment.append(button);
    const option = makeElement("option", "", `${list.icon} ${list.name}`);
    option.value = String(list.id);
    mobileFragment.append(option);
  }
  elements.listNav.replaceChildren(fragment);
  elements.mobileListSelect.replaceChildren(mobileFragment);
  elements.mobileListSelect.value = String(state.data.selected_list_id);
}

function renderHeading() {
  const list = selectedList();
  if (!list) return;
  elements.listTitle.textContent = list.name;
  elements.itemCount.textContent = `${state.data.items.length} Artikel`;
}

function renderStores() {
  const list = selectedList();
  if (!list) return;
  const activeRun = state.data.active_run;
  const store = selectedStore();
  const fragment = document.createDocumentFragment();
  for (const item of list.stores) {
    const option = makeElement("option", "", item.name);
    option.value = String(item.id);
    option.selected = item.id === state.data.selected_store_id;
    fragment.append(option);
  }
  elements.storeSelect.replaceChildren(fragment);
  elements.storeSelect.disabled = Boolean(activeRun) || list.stores.length === 0;
  elements.runButton.disabled = state.busy || (!activeRun && !store);
  elements.runButton.textContent = activeRun ? "Fertig" : "Start";
  elements.runButton.title = activeRun ? "Einkauf abschließen" : "Einkauf starten";
  elements.runButton.setAttribute("aria-label", elements.runButton.title);
  elements.cancelRunButton.hidden = !activeRun;
  elements.cancelRunButton.disabled = state.busy;
  elements.storeHint.textContent = activeRun
    ? "Hake die Artikel in deiner tatsächlichen Reihenfolge ab."
    : store
      ? ""
      : "Füge über die Einstellungen einen Laden hinzu.";
}

function renderStoreManagement() {
  const list = selectedList();
  if (!list) return;
  const activeRun = state.data.active_run;
  elements.settingsListName.textContent = list.name;
  const fragment = document.createDocumentFragment();
  for (const store of list.stores) {
    const row = makeElement("div", "store-row");
    row.append(makeElement("span", "store-name", store.name));
    const learningText = store.learning_count
      ? `${store.learning_count} ${store.learning_count === 1 ? "Einkauf" : "Einkäufe"} gelernt`
      : "Noch nicht gelernt";
    row.append(makeElement("span", "store-learning", learningText));
    const remove = makeElement("button", "icon-button", "×");
    remove.type = "button";
    remove.title = `${store.name} entfernen`;
    remove.setAttribute("aria-label", `${store.name} entfernen`);
    remove.disabled = state.busy || activeRun?.store_id === store.id;
    remove.addEventListener("click", async () => {
      if (!window.confirm(`${store.name} und das gelernte Sortierprofil wirklich löschen?`)) return;
      await perform(async () => {
        await api(`/api/stores/${store.id}`, { method: "DELETE" });
        state.selectedStoreId = null;
        await refresh(true);
      });
    });
    row.append(remove);
    fragment.append(row);
  }
  if (!list.stores.length) {
    fragment.append(makeElement("p", "settings-description", "Noch keine Läden angelegt."));
  }
  elements.storeList.replaceChildren(fragment);
}

function renderItems() {
  const activeRun = state.data.active_run;
  const store = selectedStore();
  const fragment = document.createDocumentFragment();
  for (const item of state.data.items) {
    const row = makeElement("li", "item-row");
    row.classList.toggle("checked", item.checked);
    row.dataset.itemId = String(item.id);
    row.dataset.lastPurchasedAt = item.last_purchased_at || "";

    const checkbox = makeElement("input", "item-checkbox");
    checkbox.type = "checkbox";
    checkbox.checked = item.checked;
    checkbox.disabled = !activeRun || state.busy;
    checkbox.setAttribute("aria-label", `${item.name} abhaken`);
    checkbox.addEventListener("change", async () => {
      await perform(async () => {
        await api(`/api/items/${item.id}/checked`, {
          method: "POST",
          body: JSON.stringify({ run_id: activeRun.id, checked: checkbox.checked }),
        });
        await refresh(true);
      });
    });

    const copy = makeElement("div", "item-copy item-info-trigger");
    copy.title = "Lange drücken für Artikelinfos";
    copy.tabIndex = 0;
    copy.setAttribute("role", "button");
    copy.setAttribute("aria-label", `${item.name}: Info durch langes Drücken anzeigen`);
    const nameLine = makeElement("div", "item-name-line");
    nameLine.append(makeElement("span", "item-name", item.name));
    if (item.quantity) nameLine.append(makeElement("span", "item-quantity", item.quantity));
    copy.append(nameLine);
    copy.addEventListener("pointerdown", (event) => startItemInfoPress(item, event));
    copy.addEventListener("pointermove", moveItemInfoPress);
    copy.addEventListener("pointerleave", cancelItemInfoPress);
    copy.addEventListener("contextmenu", (event) => event.preventDefault());
    copy.addEventListener("keydown", (event) => {
      if ([" ", "Enter"].includes(event.key)) {
        event.preventDefault();
        if (!event.repeat) startItemInfoPress(item, event);
      }
    });
    copy.addEventListener("keyup", (event) => {
      if ([" ", "Enter"].includes(event.key)) {
        event.preventDefault();
        cancelItemInfoPress();
      }
    });
    copy.addEventListener("blur", cancelItemInfoPress);
    row.append(checkbox, copy);

    const remove = makeElement("button", "icon-button", "×");
    remove.type = "button";
    remove.title = `${item.name} von der Liste entfernen`;
    remove.setAttribute("aria-label", `${item.name} von der Liste entfernen`);
    remove.disabled = state.busy;
    remove.addEventListener("click", async () => {
      await perform(async () => {
        await api(`/api/items/${item.id}`, { method: "DELETE" });
        await refresh(true);
      });
    });
    row.append(remove);
    fragment.append(row);
  }
  elements.itemList.replaceChildren(fragment);
  elements.emptyState.hidden = state.data.items.length > 0;
  elements.sortHint.textContent = activeRun
    ? `Lernt für ${activeRun.store_name}`
    : store
      ? `Sortiert für ${store.name}`
      : "Kein Laden ausgewählt";
}

function normalize(value) {
  return value.normalize("NFKC").trim().toLocaleLowerCase("de-DE");
}

function formatPurchaseDate(value) {
  if (!value) return "";
  const isoValue = value.includes("T") ? value : value.replace(" ", "T");
  const hasTimezone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(isoValue);
  const date = new Date(hasTimezone ? isoValue : `${isoValue}Z`);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("de-DE", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    timeZone: "Europe/Berlin",
  }).format(date);
}

function showItemInfo(item) {
  const lastPurchased = formatPurchaseDate(item.last_purchased_at);
  elements.itemInfoName.textContent = item.name;
  elements.itemInfoPurchase.textContent = lastPurchased
    ? `Zuletzt gekauft: ${lastPurchased}`
    : "Noch nicht gekauft";
  elements.itemInfoPopup.hidden = false;
}

function cancelItemInfoPress() {
  if (state.pressTimer !== null) {
    window.clearTimeout(state.pressTimer);
    state.pressTimer = null;
  }
  state.pressStart = null;
  elements.itemInfoPopup.hidden = true;
}

function startItemInfoPress(item, event) {
  if (event.pointerType === "mouse" && event.button !== 0) return;
  cancelItemInfoPress();
  state.pressStart = { x: event.clientX || 0, y: event.clientY || 0 };
  state.pressTimer = window.setTimeout(() => {
    state.pressTimer = null;
    showItemInfo(item);
  }, 550);
}

function moveItemInfoPress(event) {
  if (!state.pressStart) return;
  const deltaX = (event.clientX || 0) - state.pressStart.x;
  const deltaY = (event.clientY || 0) - state.pressStart.y;
  if (Math.hypot(deltaX, deltaY) > 10) cancelItemInfoPress();
}

function hideSuggestions() {
  elements.suggestionList.hidden = true;
  elements.itemName.setAttribute("aria-expanded", "false");
  elements.itemName.removeAttribute("aria-activedescendant");
  state.suggestionIndex = -1;
}

function updateSuggestionSelection() {
  const options = elements.suggestionList.querySelectorAll(".suggestion-option");
  options.forEach((option, index) => {
    const selected = index === state.suggestionIndex;
    option.classList.toggle("active", selected);
    option.setAttribute("aria-selected", String(selected));
    if (selected) {
      elements.itemName.setAttribute("aria-activedescendant", option.id);
      option.scrollIntoView({ block: "nearest" });
    }
  });
  if (state.suggestionIndex < 0) elements.itemName.removeAttribute("aria-activedescendant");
}

function updateSuggestions() {
  if (!state.data) return;
  const query = normalize(elements.itemName.value);
  const activeNames = new Set(state.data.items.map((item) => normalize(item.name)));
  const catalog = state.data.catalog || state.data.suggestions.map((name) => ({
    name,
    last_purchased_at: null,
  }));
  const matches = catalog
    .filter((item) => !activeNames.has(normalize(item.name)))
    .filter((item) => !query || normalize(item.name).includes(query))
    .sort((first, second) => {
      const firstPrefix = normalize(first.name).startsWith(query);
      const secondPrefix = normalize(second.name).startsWith(query);
      if (firstPrefix !== secondPrefix) return firstPrefix ? -1 : 1;
      return first.name.localeCompare(second.name, "de");
    })
    .slice(0, 6);
  state.currentSuggestions = matches;
  state.suggestionIndex = -1;
  const fragment = document.createDocumentFragment();
  matches.forEach((item, index) => {
    const option = makeElement("button", "suggestion-option");
    option.type = "button";
    option.id = `suggestion-${index}`;
    option.setAttribute("role", "option");
    option.setAttribute("aria-selected", "false");
    option.dataset.lastPurchasedAt = item.last_purchased_at || "";
    option.append(
      makeElement("span", "suggestion-name", item.name),
      makeElement("span", "suggestion-add", "+"),
    );
    option.addEventListener("mousedown", (event) => event.preventDefault());
    option.addEventListener("click", () => {
      void addItem(item.name, elements.itemQuantity.value);
    });
    fragment.append(option);
  });
  elements.suggestionList.replaceChildren(fragment);
  const visible = Boolean(query) && matches.length > 0 && document.activeElement === elements.itemName;
  elements.suggestionList.hidden = !visible;
  elements.itemName.setAttribute("aria-expanded", String(visible));
  if (!visible) elements.itemName.removeAttribute("aria-activedescendant");
}

async function perform(action) {
  if (state.busy) return false;
  state.busy = true;
  updateBusyState();
  let succeeded = false;
  try {
    await action();
    succeeded = true;
  } catch (error) {
    showError(error.message || "Etwas ist schiefgelaufen.");
    if (!error.status || error.status >= 500) setConnection(false, "Verbindung prüfen");
    if (state.data) render();
  } finally {
    state.busy = false;
    updateBusyState();
    if (state.data) render();
  }
  return succeeded;
}

function updateBusyState() {
  elements.runButton.disabled = state.busy;
  elements.cancelRunButton.disabled = state.busy;
  elements.addForm.querySelector("button").disabled = state.busy;
  elements.storeForm.querySelector("button").disabled = state.busy;
}

async function addItem(name, quantity) {
  const succeeded = await perform(async () => {
    await api("/api/items", {
      method: "POST",
      body: JSON.stringify({ list_id: state.selectedListId, name, quantity }),
    });
    await refresh(true);
  });
  if (!succeeded) return;
  elements.addForm.reset();
  state.currentSuggestions = [];
  hideSuggestions();
  elements.itemName.focus();
}

function openSettings() {
  state.settingsPreviousFocus = document.activeElement;
  renderStoreManagement();
  elements.settingsModal.hidden = false;
  document.body.classList.add("modal-open");
  elements.settingsClose.focus();
}

function closeSettings() {
  elements.settingsModal.hidden = true;
  document.body.classList.remove("modal-open");
  state.settingsPreviousFocus?.focus();
}

function keepFocusInSettings(event) {
  if (event.key !== "Tab" || elements.settingsModal.hidden) return;
  const focusable = [...elements.settingsModal.querySelectorAll("button:not(:disabled), input:not(:disabled), select:not(:disabled), [tabindex='0']")]
    .filter((node) => node.offsetParent !== null);
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

elements.addForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const name = elements.itemName.value;
  if (!name.trim()) return;
  await addItem(name, elements.itemQuantity.value);
});

elements.itemName.addEventListener("input", updateSuggestions);
elements.itemName.addEventListener("focus", () => {
  if (elements.itemName.value.trim()) updateSuggestions();
});
elements.itemName.addEventListener("blur", () => {
  window.setTimeout(hideSuggestions, 120);
});
elements.itemName.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    hideSuggestions();
    return;
  }
  if (["ArrowDown", "ArrowUp"].includes(event.key) && state.currentSuggestions.length) {
    event.preventDefault();
    if (elements.suggestionList.hidden) updateSuggestions();
    if (elements.suggestionList.hidden) return;
    const direction = event.key === "ArrowDown" ? 1 : -1;
    const count = state.currentSuggestions.length;
    state.suggestionIndex = state.suggestionIndex < 0
      ? direction === 1 ? 0 : count - 1
      : (state.suggestionIndex + direction + count) % count;
    updateSuggestionSelection();
    return;
  }
  if (event.key === "Enter" && !elements.suggestionList.hidden && state.suggestionIndex >= 0) {
    event.preventDefault();
    const selected = state.currentSuggestions[state.suggestionIndex];
    void addItem(selected.name, elements.itemQuantity.value);
  }
});

document.addEventListener("pointerup", cancelItemInfoPress);
document.addEventListener("pointercancel", cancelItemInfoPress);
window.addEventListener("blur", cancelItemInfoPress);

document.addEventListener("pointerdown", (event) => {
  if (!elements.autocomplete.contains(event.target)) hideSuggestions();
});

elements.mobileListSelect.addEventListener("change", async () => {
  state.selectedListId = Number(elements.mobileListSelect.value);
  state.selectedStoreId = null;
  await perform(() => refresh(true));
});

elements.storeSelect.addEventListener("change", async () => {
  state.selectedStoreId = Number(elements.storeSelect.value);
  await perform(() => refresh(true));
});

elements.runButton.addEventListener("click", async () => {
  const activeRun = state.data.active_run;
  await perform(async () => {
    if (activeRun) {
      await api(`/api/runs/${activeRun.id}/finish`, { method: "POST", body: "{}" });
    } else {
      await api("/api/runs", {
        method: "POST",
        body: JSON.stringify({
          list_id: state.selectedListId,
          store_id: state.selectedStoreId,
        }),
      });
    }
    await refresh(true);
  });
});

elements.cancelRunButton.addEventListener("click", async () => {
  const activeRun = state.data.active_run;
  if (!activeRun || !window.confirm("Einkauf abbrechen? Die Abhak-Reihenfolge wird nicht gelernt.")) return;
  await perform(async () => {
    await api(`/api/runs/${activeRun.id}/cancel`, { method: "POST", body: "{}" });
    await refresh(true);
  });
});

elements.storeForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const name = elements.storeName.value;
  const succeeded = await perform(async () => {
    const result = await api("/api/stores", {
      method: "POST",
      body: JSON.stringify({ list_id: state.selectedListId, name }),
    });
    state.selectedStoreId = result.id;
    await refresh(true);
  });
  if (succeeded) {
    elements.storeForm.reset();
    elements.storeName.focus();
  }
});

elements.settingsButton.addEventListener("click", openSettings);
elements.settingsClose.addEventListener("click", closeSettings);
elements.settingsModal.addEventListener("click", (event) => {
  if (event.target === elements.settingsModal) closeSettings();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !elements.settingsModal.hidden) closeSettings();
  keepFocusInSettings(event);
});

document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refresh().catch((error) => showError(error.message));
});

setInterval(() => {
  const activeTag = document.activeElement?.tagName;
  if (document.hidden || state.busy || ["INPUT", "SELECT", "TEXTAREA"].includes(activeTag)) return;
  refresh().catch((error) => {
    showError(error.message || "Verbindung zum Familien-Server verloren.");
    setConnection(false, "Offline");
  });
}, 3000);

refresh(true).catch((error) => {
  showError(error.message || "Die App konnte nicht geladen werden.");
  setConnection(false, "Offline");
});
