# DW2 Mod Studio 0.99.5 – Digimon Card Battle import

Version 0.99.5 vom 02.12.2026. Deutsch weiter unten.

## English

The import page (now **DW3/DCB import**) also opens **Digimon Digital Card Battle (USA, SLUS_013.28)**.
Use **Open Card Battle image** and pick your own BIN/CUE or ISO. Everything works the same way as for DW3:
single import with the motion assignment, batch import, the animation editor (actions, loops, blends),
**Resize**, project files and the PC-port mod export.

- **All Digimon of the game:** every one of the 190 card Digimon is listed with its card name, card number and
  its three attacks. 20 further models without a card (movie/boss models) are listed as special models.
- **Model and textures:** the battle model with its own skeleton, every texture page and palette, untextured
  coloured parts and semi-transparency. Read directly from the disc, no extra converter.
- **Motions:** all eight motions of each Digimon at 30 frames per second: standby (seamless loop), the card's three
  attacks ⭘ △ ✕, hit, leaving, knockout and appearing.
- **Preset battle places:** A0 standby, F0/G0/H0 the three card attacks (named after the card, then standby),
  B0/C0 hit, C1/C2 falling and lying from the knockout motion, K0 knockout. Card Battle has no getting up (J0)
  and no victory pose (I0): those places stay marked “open” (standby) and can be set in the editor.
- **Size:** Digimon DW2 also has (by name) keep DW2's height; the others use the DW2 size curve.
- In the 3D viewer every Card Battle model can be previewed with all eight motions before importing.

Limits: the 128×224 native texture area of a DW2 slot cannot hold every Card Battle texture page at full size;
as with DW3 imports, the PC port uses the full-resolution HD texture. The special model 235 (a human,
44-key standby) exceeds the 254-pose limit of one DW2 animation file. Imports were tested with synthetic files
and with the Card Battle disc in the developer's environment (all 210 other models convert); not yet tested in the
game on a Windows PC.

## Deutsch

Die Import-Seite (jetzt **DW3/DCB-Import**) öffnet auch **Digimon Digital Card Battle (USA, SLUS_013.28)**.
Mit **Card-Battle-Abbild öffnen** das eigene BIN/CUE oder ISO wählen. Alles funktioniert wie beim DW3-Import:
Einzelimport mit Bewegungszuordnung, Stapelimport, Animationseditor (Aktionen, Schleifen, Übergänge),
**Größe ändern**, Projektdateien und Export als PC-Port-Mod.

- **Alle Digimon des Spiels:** alle 190 Karten-Digimon mit Kartenname, Kartennummer und ihren drei Attacken.
  20 weitere Modelle ohne Karte (Film-/Bossmodelle) stehen als Sondermodelle in der Liste.
- **Modell und Texturen:** das Kampfmodell mit eigenem Skelett, alle Texturseiten und Paletten, ungetexturierte
  Farbflächen und Halbtransparenz. Direkt von der Disc gelesen, ohne zusätzlichen Konverter.
- **Bewegungen:** alle acht Bewegungen jedes Digimon mit 30 Bildern pro Sekunde: Standby (nahtlose Schleife),
  die drei Kartenattacken ⭘ △ ✕, Treffer, Abgang, K.o. und Erscheinen.
- **Vorbelegte Kampfplätze:** A0 Standby, F0/G0/H0 die drei Kartenattacken (mit Kartennamen, danach Standby),
  B0/C0 Treffer, C1/C2 Fallen und Liegen aus der K.o.-Bewegung, K0 K.o. Aufstehen (J0) und Siegerpose (I0) gibt
  es im Card Battle nicht: Diese Plätze sind als „offen“ (Standby) markiert und im Editor wählbar.
- **Größe:** Digimon, die es (nach Namen) auch in DW2 gibt, bekommen ihre DW2-Höhe; die anderen die DW2-Größenkurve.
- Im 3D-Viewer lässt sich jedes Card-Battle-Modell vor dem Import mit allen acht Bewegungen ansehen.

Grenzen: Die native 128×224-Texturfläche eines DW2-Platzes fasst nicht jede Card-Battle-Texturseite in voller
Größe; wie bei DW3-Importen verwendet der PC-Port die HD-Textur in voller Auflösung. Das Sondermodell 235 (ein
Mensch, Standby mit 44 Schlüsselbildern) überschreitet die Grenze von 254 Posen je DW2-Animationsdatei.
Geprüft mit synthetischen Dateien und mit der Card-Battle-Disc in der Entwicklungsumgebung (alle anderen
210 Modelle werden umgesetzt); im Spiel auf einem Windows-PC noch nicht getestet.

Prüfstand: [TESTERGEBNISSE_0.99.5.md](TESTERGEBNISSE_0.99.5.md). Eigene dw2.pak und dw2.pak.slus bleiben erforderlich.
