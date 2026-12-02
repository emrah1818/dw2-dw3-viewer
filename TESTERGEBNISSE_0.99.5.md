# Prüfstand 0.99.5 – 02.12.2026

## Neu

- `dw2studio/dcb_format.py`: DRV-Archive, Kartentabelle CARD2.CDD, LZ-/Huffman-Entpacker (0x8001bff8),
  Kampfmodelle (OMD0, Streifen-/Fächer-Regeln des Renderers 0x8001f94c), Bewegungen, TIM/VRAM.
- `dw2studio/dcb.py`: `DcbDisc` mit derselben Schnittstelle wie `Dw3Disc`; schreibt `native_source.json`
  im Schema des DW3-Konverters, Seitenbilder und eine Vorschau-GLB mit allen Bewegungen.
- `dw2studio/dcb_actions.py`: Vorgaben für die DW2-Kampfplätze.
- `dw3_import.py`, `android_api.py`, `desktop.py`, `www/`: Quelle DW3 oder Card Battle, Kartennamen und
  Attacken in Liste, Importdialog und Animationseditor.

## Automatisch (ohne Spieldaten)

- `python -m pytest -q`: alle Tests bestanden, davon 8 neue in `tests/test_0995_dcb.py`
  (Entpacker mit überlappender Kopie, Streifen und Fächer, Hierarchie, nahtlose Schleife, Quellschema,
  native DW2-Kodierung, Öffnen/Katalog/Vorschau, kompletter Import in einen Feldplatz mit Animationseditor,
  Projekt-Rundlauf und PC-Port-Mod-Export, falsche Quelle).
- `integration/uitest/dcb_import.py`: Klicktest der Seite mit synthetischer Disc (Öffnen, Liste mit Attacken,
  Suche nach Zweitname, Vorschau mit acht Bewegungen).

## Mit der Card-Battle-Disc (USA) in der Entwicklungsumgebung

- 205 Modelldateien gelesen, Polygonaufbau gegen die Renderer-Regeln geprüft: 9 von rund 98 000 Polygonen haben
  einen doppelten Eckpunkt und werden übersprungen.
- Katalog: 190 Karten-Digimon (Omnimon hat zwei Karten) und 21 Modelle ohne Karte.
- Alle 211 Modelle in `native_source.json` umgesetzt; 210 mit `encode_model` und jeder Bewegung mit
  `encode_animation` kodiert. Sondermodell 235 überschreitet die Posen-Grenze einer DW2-Datei.
- Rundlauf DW2-nativ → glTF für Wormmon, Magnamon, Pegasusmon und Omnimon gerendert: Geometrie, Texturen
  und Bewegungen stimmen.

## Offen

- Import in eine echte dw2.pak und Test im PC-Port auf Windows.
- Bedeutung der Card-Battle-Bewegung 5 (Abgang) ist nicht gesichert.
