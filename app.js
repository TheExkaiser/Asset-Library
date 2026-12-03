// ===== Stan aplikacji =====
// Zmienne "globalne" dla całego pliku, jak pola klasy w C#.
let allAssets = [];             // wszystkie assety z index.json
let searchText = "";            // aktualny tekst z wyszukiwarki
const selectedTags = new Set(); // wybrane tagi (Set = zbiór bez duplikatów)

// ===== Pobieranie danych =====
async function loadAssets() {
  const response = await fetch("index.json");
  return await response.json();
}

// ===== Ścieżki do plików =====
// Jeśli "file" zaczyna się od "http", to jest pełny link (np. inny serwer).
// W przeciwnym razie plik leży w folderze assetu w repo.
function getFileUrl(asset) {
  if (asset.file.startsWith("http")) {
    return asset.file;
  }
  return `assets/${asset.id}/${asset.file}`;
}

// Tak samo jak przy pliku: pełny link (http...) zostaje bez zmian,
// w przeciwnym razie szukamy obrazka w folderze assetu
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
  const tagsHtml = asset.tags
    .map(tag => {
      const active = selectedTags.has(tag) ? "active" : "";
      return `<span class="tag ${active}" data-tag="${tag}">${tag}</span>`;
    })
    .join("");

  return `
    <div class="card">
      <div class="thumb">
        <img src="${getPreviewUrl(asset)}" alt="${asset.name}"
             onerror="this.parentElement.classList.add('no-image')">
      </div>
      <div class="card-body">
        <h3>${asset.name}</h3>
        <p>${asset.description || ""}</p>
        ${tagsHtml}
        <br><br>
        <a href="${getFileUrl(asset)}" target="_blank" rel="noopener" download>Pobierz</a>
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
      return `<span class="tag ${active}" data-tag="${tag}">${tag} <small>${counts[tag]}</small></span>`;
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