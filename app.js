// ===== Stan aplikacji =====
// Zmienne "globalne" dla całego pliku, jak pola klasy w C#.
let allAssets = [];             // wszystkie assety z index.json
let searchText = "";            // aktualny tekst z wyszukiwarki
const selectedTags = new Set(); // wybrane tagi (Set = zbiór bez duplikatów)

// ===== Pobieranie danych =====
async function loadAssets() {
  // cache: "no-cache" każe przeglądarce za każdym razem zapytać serwer,
  // czy plik się zmienił (lista assetów ma być zawsze świeża)
  const response = await fetch("index.json", { cache: "no-cache" });
  return await response.json();
}

// ===== Bezpieczne wstawianie tekstu do HTML-a =====
// Zamienia znaki specjalne (np. cudzysłów), żeby nie psuły atrybutów
// ani struktury strony.
function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// ===== Ścieżki do plików =====
// Jeśli wartość zaczyna się od "http", to jest pełny link (np. inny serwer).
// W przeciwnym razie plik leży w folderze assetu w repo.
function getFileUrl(asset) {
  if (asset.file.startsWith("http")) {
    return asset.file;
  }
  return `assets/${asset.id}/${asset.file}`;
}

function getPreviewUrl(asset) {
  if (asset.preview.startsWith("http")) {
    return asset.preview;
  }
  return `assets/${asset.id}/${asset.preview}`;
}

// ===== Filtrowanie =====
// Zwraca true, jeśli asset pasuje do wyszukiwarki i wybranych tagów.
function matchesFilters(asset) {
  // 1. Tagi: asset musi mieć WSZYSTKIE wybrane tagi
  for (const tag of selectedTags) {
    if (!asset.tags.includes(tag)) {
      return false;
    }
  }

  // 2. Tekst: każde słowo z wyszukiwarki musi gdzieś występować
  //    w nazwie, opisie lub tagach (wielkość liter bez znaczenia)
  const haystack = [asset.name, asset.description || "", ...asset.tags]
    .join(" ")
    .toLowerCase();

  const words = searchText.toLowerCase().split(" ").filter(w => w !== "");
  return words.every(word => haystack.includes(word));
}

// ===== Tworzenie jednego kafelka =====
function createCard(asset) {
  // Wybrane tagi idą na początek, żeby nie zniknęły w ucięciu
  // (true - false daje 1, więc wybrane lądują przed resztą)
  const sortedTags = [...asset.tags].sort(
    (a, b) => selectedTags.has(b) - selectedTags.has(a)
  );

  const tagsHtml = sortedTags
    .map(tag => {
      const active = selectedTags.has(tag) ? "active" : "";
      const safe = escapeHtml(tag);
      return `<span class="tag ${active}" data-tag="${safe}">${safe}</span>`;
    })
    .join("");

  const name = escapeHtml(asset.name);
  const description = escapeHtml(asset.description || "");
  const allTags = escapeHtml(asset.tags.join(", "));

  return `
    <div class="card">
      <div class="thumb">
        <img src="${escapeHtml(getPreviewUrl(asset))}" alt="${name}"
             referrerpolicy="no-referrer"
             onerror="this.parentElement.classList.add('no-image')">
      </div>
      <div class="card-body">
        <h3 title="${name}">${name}</h3>
        <p title="${description}">${description}</p>
        <div class="card-tags" title="${allTags}">${tagsHtml}</div>
        <a href="${escapeHtml(getFileUrl(asset))}" target="_blank" rel="noopener" download>Pobierz</a>
      </div>
    </div>
  `;
}

// ===== Wyświetlanie kafelków =====
function renderGrid() {
  const visible = allAssets.filter(matchesFilters);
  const grid = document.getElementById("grid");

  if (visible.length === 0) {
    grid.innerHTML = `<div class="empty">Nic nie znaleziono.</div>`;
  } else {
    grid.innerHTML = visible.map(createCard).join("");
  }

  document.getElementById("status").textContent =
    `Wyświetlono ${visible.length} z ${allAssets.length}`;
}

// ===== Panel tagów =====
function renderTags() {
  // Liczymy, ile assetów ma dany tag
  const counts = {};
  for (const asset of allAssets) {
    for (const tag of asset.tags) {
      counts[tag] = (counts[tag] || 0) + 1;
    }
  }

  // Sortujemy: najpierw najczęstsze, potem alfabetycznie
  const sorted = Object.keys(counts).sort(
    (a, b) => counts[b] - counts[a] || a.localeCompare(b)
  );

  document.getElementById("tags").innerHTML = sorted
    .map(tag => {
      const active = selectedTags.has(tag) ? "active" : "";
      const safe = escapeHtml(tag);
      return `<span class="tag ${active}" data-tag="${safe}">${safe} <small>${counts[tag]}</small></span>`;
    })
    .join("");
}

// Odświeża wszystko, co zależy od filtrów
function refresh() {
  renderTags();
  renderGrid();
}

// ===== Obsługa tagów =====
function toggleTag(tag) {
  if (selectedTags.has(tag)) {
    selectedTags.delete(tag);
  } else {
    selectedTags.add(tag);
  }
  refresh();
}

// ===== Suwak rozmiaru =====
function applySize(value) {
  document.getElementById("grid").style.setProperty("--card-min", value + "px");
}

// ===== Start aplikacji =====
async function start() {
  allAssets = await loadAssets();

  // Wyszukiwarka: przy każdej zmianie tekstu filtrujemy od nowa
  document.getElementById("search").addEventListener("input", event => {
    searchText = event.target.value;
    renderGrid();
  });

  // Klik w dowolny tag (w panelu lub na kafelku).
  // Nasłuchujemy na całej stronie, bo kafelki powstają dynamicznie.
  document.addEventListener("click", event => {
    const el = event.target.closest(".tag[data-tag]");
    if (el) {
      toggleTag(el.dataset.tag);
    }
  });

  // Przycisk "Wyczyść filtry"
  document.getElementById("clear-tags").addEventListener("click", () => {
    selectedTags.clear();
    refresh();
  });

  // Suwak rozmiaru, z zapamiętaniem wartości w przeglądarce
  const sizeInput = document.getElementById("size");
  try {
    const saved = localStorage.getItem("cardSize");
    if (saved) sizeInput.value = saved;
  } catch (e) { /* localStorage może być zablokowany, nic się nie dzieje */ }

  applySize(sizeInput.value);
  sizeInput.addEventListener("input", () => {
    applySize(sizeInput.value);
    try { localStorage.setItem("cardSize", sizeInput.value); } catch (e) {}
  });

  refresh();
}

start();