"""
add_link.py: dodaje do biblioteki asset na podstawie linku do strony.

Skrypt pobiera ze strony tytuł, opis i obrazek podglądu (z metadanych og:title,
og:description, og:image), zapisuje podgląd w folderze assetu i tworzy meta.json.
Plik "file" w meta.json wskazuje na podany link.

UŻYCIE (w głównym folderze repo):

    python add_link.py <link> [tag1 tag2 ...]

    Przykład:
    python add_link.py https://assetstore.unity.com/packages/tools/particles-effects/quick-outline-115488 unity3d outline

    Bez argumentów skrypt zapyta o link i tagi:
    python add_link.py

CO POWSTAJE:
    assets/<nazwa-z-tytułu>/meta.json
    assets/<nazwa-z-tytułu>/preview.<ext>   (jeśli udało się pobrać obrazek)

PO URUCHOMIENIU:
    1. Sprawdź meta.json (nazwa, opis, tagi) i popraw, jeśli trzeba.
    2. git pull
    3. git add .
    4. git commit -m "Dodano asset"
    5. git push
    index.json zbuduje się sam (GitHub Action).

UWAGI:
    - Jeśli folder o takiej nazwie już istnieje, skrypt się zatrzyma.
    - Jeśli strona nie udostępnia metadanych albo blokuje pobieranie, powstanie
      wpis z samym tytułem z adresu, a resztę uzupełnij ręcznie w meta.json.
    - Wymaga samego Pythona 3, bez dodatkowych bibliotek.
"""

import json
import re
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

ROOT = Path(__file__).parent
ASSETS_DIR = ROOT / "assets"

# Część serwisów odrzuca zapytania bez "przeglądarkowego" User-Agent
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}


class MetaParser(HTMLParser):
    """Wyciąga z HTML-a znaczniki <meta> (og:title, og:image...) oraz <title>."""

    def __init__(self):
        super().__init__()
        self.meta = {}
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            key = attrs.get("property") or attrs.get("name")
            if key and attrs.get("content"):
                self.meta.setdefault(key.lower(), attrs["content"])
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def fetch(url):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=15) as response:
        return response.read()


def make_slug(text):
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:50] or "asset"


def main():
    # URL z argumentu lub z pytania; reszta argumentów to tagi
    if len(sys.argv) > 1:
        url = sys.argv[1]
        tags = sys.argv[2:]
    else:
        url = input("Link: ").strip()
        tags = input("Tagi (oddzielone spacją): ").split()

    # 1. Pobieramy stronę i czytamy metadane
    parser = MetaParser()
    try:
        parser.feed(fetch(url).decode("utf-8", errors="replace"))
    except Exception as e:
        print(f"Nie udało się pobrać strony ({e}). Zrobię pusty wpis do ręcznego uzupełnienia.")

    title = (parser.meta.get("og:title") or parser.title or "").strip()
    description = (parser.meta.get("og:description") or parser.meta.get("description") or "").strip()
    image = parser.meta.get("og:image")
    if image:
        image = urljoin(url, image)  # obsługa linków względnych

    if not title:
        title = urlparse(url).path.rstrip("/").split("/")[-1] or urlparse(url).netloc

    # 2. Tworzymy folder assetu
    folder = ASSETS_DIR / make_slug(title)
    if folder.exists():
        print(f"Folder '{folder.name}' już istnieje, przerywam.")
        sys.exit(1)
    folder.mkdir(parents=True)

    # 3. Obrazek podglądu pobieramy do folderu (nie zależymy od cudzego serwera).
    #    Jeśli się nie uda, zostawiamy link do obrazka.
    preview = image or "preview.png"
    if image:
        ext = Path(urlparse(image).path).suffix or ".jpg"
        try:
            (folder / f"preview{ext}").write_bytes(fetch(image))
            preview = f"preview{ext}"
        except Exception as e:
            print(f"Nie udało się pobrać obrazka ({e}), zostawiam link.")

    # 4. Zapisujemy meta.json
    meta = {
        "name": title,
        "description": description[:200],
        "tags": [t.lower() for t in tags],
        "file": url,
        "preview": preview,
    }
    (folder / "meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"\nUtworzono: assets/{folder.name}/meta.json")
    print(f"  nazwa:   {meta['name']}")
    print(f"  podgląd: {meta['preview']}")
    print("Sprawdź meta.json (nazwa, opis, tagi), potem: git pull, git add ., git commit, git push")


main()