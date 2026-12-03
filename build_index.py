import json
import sys
from pathlib import Path

# Ścieżki liczone względem miejsca, w którym leży ten skrypt
ROOT = Path(__file__).parent
ASSETS_DIR = ROOT / "assets"
OUTPUT = ROOT / "index.json"


def main():
    assets = []
    errors = []

    for folder in sorted(ASSETS_DIR.iterdir()):
        if not folder.is_dir():
            continue

        meta_path = folder / "meta.json"
        if not meta_path.exists():
            print(f"UWAGA: brak meta.json w folderze '{folder.name}', pomijam")
            continue

        # utf-8-sig: poradzi sobie też z plikami zapisanymi z BOM (Notatnik)
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as e:
            errors.append(f"{folder.name}/meta.json: błąd składni JSON ({e})")
            continue

        # Pola obowiązkowe
        missing = [key for key in ("name", "file") if not meta.get(key)]
        if missing:
            errors.append(f"{folder.name}/meta.json: brak pól {missing}")
            continue

        # Ostrzeżenie, jeśli plik lokalny nie istnieje (nie blokuje budowania)
        file_value = meta["file"]
        if not file_value.startswith("http") and not (folder / file_value).exists():
            print(f"UWAGA: '{folder.name}' wskazuje na brakujący plik '{file_value}'")

        assets.append({
            "id": folder.name,
            "name": meta["name"],
            "description": meta.get("description", ""),
            "tags": [t.strip().lower() for t in meta.get("tags", [])],
            "file": file_value,
            "preview": meta.get("preview", "preview.png"),
        })

    # Przy błędach niczego nie zapisujemy, żeby nie zepsuć działającego indeksu
    if errors:
        print("\nBŁĘDY:")
        for error in errors:
            print(" -", error)
        sys.exit(1)

    assets.sort(key=lambda a: a["name"].lower())

    OUTPUT.write_text(
        json.dumps(assets, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Zapisano index.json ({len(assets)} assetów)")


main()