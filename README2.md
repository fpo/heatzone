# HeatZone

Home-Assistant-Integration zur Heizungssteuerung in Zonen. Jede Zone bekommt ihre Solltemperatur (manuell oder aus einem Zeitprofil). Aus allen Zonen entsteht ein gemeinsames Signal „Heizung an“.

## Voraussetzungen

- Eingerichtete MQTT-Integration in Home Assistant (Speicherort der Profile)
- Thermostate als `climate`-Entitäten
- Für „Heizung an“: eine eigene Automation, die den Wärmeerzeuger schaltet

## Installation

1. Über HACS installieren oder `custom_components/heatzone` nach `/config/custom_components/` kopieren.
2. Home Assistant neu starten.
3. *Einstellungen → Geräte & Dienste → Integration hinzufügen → HeatZone*.
4. Über *Konfigurieren* die Zonen anlegen.

Die Karten `heatzone-card` und `heatzone-profile-card` bringt die Integration mit und lädt sie selbst. Ein eigener Ressourcen-Eintrag ist nicht nötig; früher separat installierte Karten müssen entfernt werden.

## Zonen

| Feld | Pflicht | Bedeutung |
|---|---|---|
| Name | ja | daraus entsteht die `zone_id` (z. B. „Gäste-WC“ → `gaeste_wc`) |
| Thermostate | ja | ein oder mehrere `climate`-Entitäten |
| Temperatursensor | nein | externer Sensor; ohne ihn zählt der interne Fühler |
| Feuchtesensor | nein | nur Anzeige |
| Fensterkontakte | nein | Fenster- oder Türsensoren |

Mit externem Sensor wird ein passendes Thermostat (z. B. Aqara über Zigbee2MQTT) auf `external` gestellt und bekommt die Temperatur. Ohne externen Sensor wird es auf `internal` gestellt.

## Entitäten je Zone

| Entität | Bedeutung |
|---|---|
| `select.<zone>_mode` | `off`, `manual`, `profile`, `holiday` |
| `number.<zone>_manual_temp` | Solltemperatur im manuellen Modus |
| `text.<zone>_profile` | Name des Zeitprofils |
| `number.<zone>_priority` | Gewicht für „Heizung an“ (0–10) |
| `number.<zone>_delay` | Verzögerung der Fensterreaktion in Minuten |
| `number.<zone>_temp_calibrate` | Korrektur der Ist-Temperatur |
| `switch.<zone>_present` | Anwesend; aus = Abwesenheitstemperatur (nur Modus `profile`) |
| `switch.<zone>_boost` | zeitlich begrenzter Boost |
| `sensor.<zone>_temperature_sensor` | Ist-Temperatur inkl. Kalibrierung |
| `sensor.<zone>_humidity_sensor` | Luftfeuchte |
| `sensor.<zone>_target_temperature` | aktuelle Solltemperatur |
| `binary_sensor.<zone>_window_sensor` | ein Fenster der Zone ist offen |

Bei offenem Fenster wird nach Ablauf der Verzögerung 5 °C gesetzt.

## Verstellung am Thermostat

| Situation | Verhalten |
|---|---|
| Profil, Urlaub, Aus | sofort überschrieben (Aus = 5 °C) |
| Boost, Fenster offen | sofort überschrieben |
| Manuell | Wert wird als manuelle Temperatur übernommen |

Weicht ein Thermostat weiter ab, wird nach 30 Sekunden erneut gesendet, nach 5 Versuchen nur noch alle 10 Minuten.

## Profile

Profile werden in der Profil-Karte bearbeitet und als „retained“ Nachrichten unter `heatzone/profiles/<name>/` gespeichert.

- `Temp1`–`Temp4`, `TempAway`, `TempHoliday`: Temperaturstufen
- `Day1` (Montag) bis `Day7` (Sonntag): Zeitplan als JSON mit `From`, `To`, `TempID`

| TempID | Bedeutung |
|---|---|
| 0 | letzten Wert beibehalten |
| 1–4 | `Temp1`–`Temp4` |
| 5 | aus (das Thermostat erhält seine Mindesttemperatur) |

## Gerät „⚙ Global“

| Entität | Standard | Bedeutung |
|---|---|---|
| Boost-Dauer / Boost-Temperatur | 60 min / 25 °C | gilt für alle Zonen |
| Hysterese | 0,5 °C | Schwelle, über der geheizt wird |
| Dauerhaft an ab | 1,5 °C | ab dieser Differenz kein Takten |
| Zykluszeit | 15 min | Länge eines Takts |
| Mindestlaufzeit | 4 min | kürzeste An-Zeit |
| Mindestpause | 4 min | kürzeste Aus-Zeit |
| Temperaturdifferenz | – | maßgebliche gewichtete Differenz |
| Heizung an | – | Schaltsignal, Attribut `heating_ratio` in Prozent |

Dazu Tasten, um alle Zonen auf Aus, Manuell, Profil oder Urlaub zu stellen.

## Regelung

**Differenz je Zone:** `(Soll − Ist) × Priorität / 10`, nie kleiner als 0. Die **größte** Differenz aller Zonen zählt. Zonen ohne Ist-Temperatur werden übersprungen (Warnung im Protokoll).

**Start und Ende:** Geheizt wird, sobald die Differenz über der Hysterese liegt, und so lange, bis sie wieder 0 ist.

**Taktung:** `An-Zeit = Zykluszeit × Differenz / "Dauerhaft an ab"`, begrenzt durch Mindestlaufzeit und Mindestpause.

| Differenz | an / Pause (Standardwerte) |
|---|---|
| ab 1,5 °C | dauerhaft an |
| 1,2 °C | 11 / 4 min |
| 0,9 °C | 9 / 6 min |
| 0,6 °C | 6 / 9 min |
| bis 0,4 °C (laufende Heizphase) | 4 / 11 min |

Steigt der Bedarf deutlich (um mindestens 25 Prozentpunkte), beginnt sofort ein neuer Zyklus. Die Mindestzeiten gelten auch beim Ausschalten.

Es gibt **keinen Frostschutz** für den Fall, dass alle Temperaturwerte ausfallen: „Heizung an“ ist dann aus.

## Dienst

`heatzone.force_update` berechnet alle Zonen sofort neu.

## Fehlersuche

Auf der Integrationsseite die Debug-Protokollierung aktivieren. Nach Änderungen an Python-Dateien Home Assistant vollständig neu starten.