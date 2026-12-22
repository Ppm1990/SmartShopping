# SmartShopping

Ein erster gemeinsamer Einkaufszettel-Prototyp für die Familie. Die Web-App verwaltet getrennte Listen für Supermarkt, Drogerie, Baumarkt und Apotheke. Der konkrete Laden wird erst beim Einkaufsstart ausgewählt; jede Filiale hat ihr eigenes, gemeinsam genutztes Sortierprofil.

## Funktionen

- Vier vorgegebene Listen mit Beispiel-Läden und Artikelvorschlägen
- Kompakte Hauptansicht mit Artikel und Menge in einer Zeile
- Native Listen-Auswahl auf kleinen Displays für den direkten Wechsel zwischen allen Listen
- Direktes Hinzufügen per Klick oder Tastatur auf einen Vorschlag; das Eingabefeld wird danach geleert
- Settings-Menü für die Ladenverwaltung außerhalb der Hauptansicht
- Artikel mit optionaler Mengenangabe hinzufügen und entfernen, ohne sichtbare Positionsnummern
- „Zuletzt gekauft“ als Popup beim langen Drücken auf einen Artikel; das Popup schließt beim Loslassen sofort und bestehende Datenbanken werden migriert
- Einkaufsmodus mit Abhaken in der tatsächlichen Reihenfolge
- Getrenntes Sortierlernen pro Filiale, beispielsweise REWE Stadt A und ALDI Stadt B
- Gemeinsame Aktualisierung aller verbundenen Geräte durch automatische Abfrage alle drei Sekunden
- Beim Abschließen verschwinden erledigte Artikel von der aktiven Liste; nicht erledigte bleiben erhalten
- Abgebrochene Einkäufe verändern das Sortierprofil nicht

Neue Artikel stehen zunächst hinter den bereits gelernten Artikeln. Die Reihenfolge wird beim **Einkauf abschließen** gespeichert. Die mitgelieferten Läden und Artikel sind Beispiele und können über die Oberfläche entfernt werden.

## Mit Docker starten

Vorausgesetzt werden Docker und das Docker-Compose-Plugin. Für ein Git-Deployment in Portainer ist als **Compose path** `docker-compose.yml` einzutragen; die Datei liegt im Repository-Stammverzeichnis. Das Image ist mit `smartshopping:0.3.1` versioniert und verwendet `pull_policy: build` für lokale Builds ohne Registry. Bei künftigen Releases wird dieses Tag erhöht. In Portainer muss **Re-pull image and redeploy** deaktiviert bleiben, da kein Image aus einer Registry geladen wird. Die laufende Version zeigt `/api/health`.

```bash
docker compose up --build
```

Danach ist die App unter [http://192.168.0.85:8082](http://192.168.0.85:8082) erreichbar. Die Compose-Datei ist für diesen privaten Server vorkonfiguriert. Beim ersten Start wird eine SQLite-Datenbank im benannten Volume `smartshopping-data` angelegt. Die Daten bleiben bei einem Neustart erhalten.

Zum Stoppen:

```bash
docker compose down
```

Das Volume und damit die Daten bleiben dabei erhalten.

### Zugriff für die Familie im Heimnetz

Die Docker-Konfiguration verwendet standardmäßig die private Adresse `192.168.0.85`; eine zusätzliche Environment Variable ist dafür nicht erforderlich. Für einen anderen Server kann in einer lokalen `.env`-Datei eine abweichende private IP-Adresse gesetzt werden:

```bash
BIND_ADDRESS=192.168.1.20
```

Danach starten:

```bash
docker compose up --build
```

Die Adresse muss zur tatsächlichen privaten Netzwerkkonfiguration passen. Der Prototyp hat **noch keine Benutzeranmeldung und kein HTTPS**. Deshalb nur in einem vertrauenswürdigen Heimnetz betreiben und nicht direkt ins Internet freigeben. Für einen produktiven Betrieb sind Anmeldung, HTTPS und eine Absicherung des Servers erforderlich.

## Bedienen

1. Links beziehungsweise oben eine Liste auswählen.
2. Einen Artikel eingeben. Ein angeklickter Vorschlag wird sofort hinzugefügt; bei freiem Text verwendet **Enter** oder **Hinzufügen** den eingegebenen Namen. Danach ist das Feld wieder leer.
3. Über **Einstellungen** bei Bedarf eigene Filialen anlegen oder entfernen.
4. Den Laden auswählen und **Start** wählen.
5. Artikel in der tatsächlichen Reihenfolge abhaken, in der sie in den Wagen gelegt werden. Dabei wird auch „Zuletzt gekauft“ gespeichert.
6. Für Artikelinfos einen Artikel etwa eine halbe Sekunde lang drücken. Das Popup zeigt „Zuletzt gekauft“ und schließt beim Loslassen sofort.
7. **Fertig** wählen. Die beobachtete Reihenfolge wird für genau diesen Laden gespeichert.

## Ohne Docker entwickeln

Python 3.12 oder neuer wird benötigt; es gibt keine externen Python-Pakete.

```bash
python3 -m smartshopping.server
```

Der Entwicklungsserver bindet standardmäßig nur an `127.0.0.1:8080`. Die Datenbank liegt dann unter `data/smartshopping.db`.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Die Tests decken Artikel-Normalisierung, Direktvorschläge, die kompakte Oberfläche, Settings, ladenbezogene Sortierprofile, „Zuletzt gekauft“ einschließlich Datenbankmigration, gemeinsame Lernstände sowie den HTTP-Ablauf ab. Der HTTP-Testserver bindet ausschließlich an Loopback.

## Bewusste Grenzen des Prototyps

- Keine Benutzeranmeldung oder Rechteverwaltung
- Keine Offline-Synchronisation
- Keine verschlüsselte Übertragung
- Ein einfacher Python-Webserver, noch kein produktionsreifer Application Server
- Beispiel-Läden und Beispiel-Artikel sind keine vollständige Produktdatenbank
