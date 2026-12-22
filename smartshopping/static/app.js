"use strict";

const state = {
  data: null,
  selectedListId: Number(localStorage.getItem("smartshopping-list")) || null,
  selectedStoreId: Number(localStorage.getItem("smartshopping-store")) || null,
  serialized: "",
  busy: false,
};

const elements = {
  listNav: document.querySelector("#list-nav"),
  listTitle: document.querySelector("#list-title"),
  itemCount: document.querySelector("#item-count"),
  addForm: document.querySelector("#add-form"),
  itemName: document.querySelector("#item-name"),
  itemQuantity: document.querySelector("#item-quantity"),
  suggestions: document.querySelector("#item-suggestions"),
  storeSelect: document.querySelector("#store-select"),
  runButton: document.querySelector("#run-button"),
  cancelRunButton: document.querySelector("#cancel-run-button"),
  storeHint: document.querySelector("#store-hint"),
  learningSummary: document.querySelector("#learning-summary"),
  storeList: document.querySelector("#store-list"),
  storeForm: document.querySelector("#store-form"),
  storeName: document.querySelector("#store-name"),
  sortHint: document.querySelector("#sort-hint"),
  itemList: document.querySelector("#item-list"),
  emptyState: document.querySelector("#empty-state"),
  errorBanner: document.querySelector("#error-banner"),
  syncStatus: document.querySelector("#sync-status"),
  syncLabel: document.querySelector("#sync-label"),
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
  if (request.body) {
    request.headers["Content-Type"] = "application/json";
  }
  const response = await fetch(path, request);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.error || "Die Anfrage ist fehlgeschlagen.");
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
  renderItems();
  updateSuggestions();
}

function renderLists() {
  const fragment = document.createDocumentFragment();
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
  }
  elements.listNav.replaceChildren(fragment);
}

function renderHeading() {
  const list = selectedList();
  if (!list) return;
  elements.listTitle.textContent = list.name;
  const count = state.data.items.length;
  elements.itemCount.textContent = `${count} ${count === 1 ? "Artikel" : "Artikel"}`;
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
  elements.runButton.textContent = activeRun ? "Einkauf abschließen" : "Einkauf starten";
  elements.runButton.classList.toggle("button-finish", Boolean(activeRun));
  elements.cancelRunButton.hidden = !activeRun;
  elements.cancelRunButton.disabled = state.busy;

  if (activeRun) {
    elements.storeHint.textContent = `Einkauf bei ${activeRun.store_name}: Hake die Artikel in deiner tatsächlichen Reihenfolge ab. Beim Abschließen lernt die Familie die Reihenfolge.`;
    elements.learningSummary.textContent = "Einkauf läuft";
  } else if (store) {
    elements.storeHint.textContent = "Wähle den Laden und starte den Einkauf. Die Artikel werden schon jetzt passend sortiert angezeigt.";
    elements.learningSummary.textContent = store.learning_count
      ? `${store.learning_count} ${store.learning_count === 1 ? "Einkauf" : "Einkäufe"} gelernt`
      : "Noch nicht gelernt";
  } else {
    elements.storeHint.textContent = "Füge unter „Läden verwalten“ zuerst einen Laden hinzu.";
    elements.learningSummary.textContent = "";
  }

  renderStoreManagement(list, activeRun);
}

function renderStoreManagement(list, activeRun) {
  const fragment = document.createDocumentFragment();
  for (const store of list.stores) {
    const row = makeElement("div", "store-row");
    row.append(makeElement("span", "", store.name));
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

    const position = makeElement("span", "position-badge", String(item.position));
    position.title = item.learned ? "Gelernte Position" : "Neue Position";
    const copy = makeElement("div", "item-copy");
    copy.append(makeElement("span", "item-name", item.name));
    if (item.quantity) copy.append(makeElement("span", "item-quantity", item.quantity));
    row.append(checkbox, position, copy);

    if (!item.learned) row.append(makeElement("span", "new-badge", "neu"));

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
    ? "Reihenfolge wird beim Abschluss gelernt"
    : store
      ? `Sortiert für ${store.name}`
      : "Noch kein Laden ausgewählt";
}

function normalize(value) {
  return value.normalize("NFKC").trim().toLocaleLowerCase("de-DE");
}

function updateSuggestions() {
  if (!state.data) return;
  const query = normalize(elements.itemName.value);
  const matches = state.data.suggestions
    .filter((name) => !query || normalize(name).includes(query))
    .slice(0, 8);
  const fragment = document.createDocumentFragment();
  for (const name of matches) {
    const option = makeElement("option");
    option.value = name;
    fragment.append(option);
  }
  elements.suggestions.replaceChildren(fragment);
}

async function perform(action) {
  if (state.busy) return;
  state.busy = true;
  updateBusyState();
  try {
    await action();
  } catch (error) {
    showError(error.message || "Etwas ist schiefgelaufen.");
    setConnection(false, "Verbindung prüfen");
    if (state.data) render();
  } finally {
    state.busy = false;
    updateBusyState();
    if (state.data) render();
  }
}

function updateBusyState() {
  elements.runButton.disabled = state.busy;
  elements.cancelRunButton.disabled = state.busy;
  elements.addForm.querySelector("button").disabled = state.busy;
  elements.storeForm.querySelector("button").disabled = state.busy;
}

elements.addForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const name = elements.itemName.value;
  const quantity = elements.itemQuantity.value;
  await perform(async () => {
    await api("/api/items", {
      method: "POST",
      body: JSON.stringify({ list_id: state.selectedListId, name, quantity }),
    });
    elements.addForm.reset();
    await refresh(true);
    elements.itemName.focus();
  });
});

elements.itemName.addEventListener("input", updateSuggestions);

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
  await perform(async () => {
    const result = await api("/api/stores", {
      method: "POST",
      body: JSON.stringify({ list_id: state.selectedListId, name }),
    });
    state.selectedStoreId = result.id;
    elements.storeForm.reset();
    await refresh(true);
  });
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
