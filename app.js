// ===== Pobieranie danych =====
// fetch() pobiera plik z serwera. "await" czeka na wynik,
// podobnie jak w C#. Dlatego funkcja jest oznaczona "async".
async function loadAssets() {
  const response = await fetch("index.json");
  return await response.json(); // zamienia tekst JSON na tablicę obiektów
}

// ===== Budowanie ścieżek =====
// Jeśli "file" zaczyna się od "http", to jest pełny link (np. inny serwer).
// W przeciwnym razie plik leży w folderze assetu w repo.
function getFileUrl(asset) {
  if (asset.file.startsWith("http")) {
    return asset.file;
  }
  return `assets/${asset.id}/${asset.file}`;
}

function getPreviewUrl(asset) {
  return `assets/${asset.id}/${asset.preview}`;
}

// ===== Tworzenie jednego kafelka =====
// Zwraca tekst HTML. Backticki ` pozwalają wstawiać zmienne przez ${...},
// jak interpolacja $"..." w C#.
function createCard(asset) {
  const tagsHtml = asset.tags
    .map(tag => `<span class="tag">${tag}</span>`)
    .join("");

  return `
    <div class="card">
      <div class="thumb">
        <!-- onerror odpala się, gdy obrazka nie da się wczytać -->
        <img src="${getPreviewUrl(asset)}" alt="${asset.name}"
             onerror="this.parentElement.classList.add('no-image')">
      </div>
      <div class="card-body">
        <h3>${asset.name}</h3>
        <p>${asset.description || ""}</p>
        ${tagsHtml}
        <br><br>
        <a href="${getFileUrl(asset)}" download>Pobierz</a>
      </div>
    </div>
  `;
}

// ===== Wyświetlanie wszystkich kafelków =====
function renderGrid(assets) {
  const grid = document.getElementById("grid");   // znajdź pojemnik z index.html
  grid.innerHTML = assets.map(createCard).join(""); // wstaw do niego kafelki
}

// ===== Start aplikacji =====
async function start() {
  const assets = await loadAssets();
  renderGrid(assets);
}

start();