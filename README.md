# Curricarta

Curricarta turns curricula and educational standards (PDF, HTML, DOCX) into structured, source-anchored
competency data: every statement links back to the passage it came from. It is built on an open curriculum
ontology (Curriculum Core 1.0) with SHACL validation, editorial review and RDF export.

**Status: pre-release, under active development.** Interfaces and the data model still change.

What works today:

- a **source register** of curricula with their rights status, upload and fetch by URL (public addresses
  only, robots.txt respected);
- **conversion** of PDF, DOCX and HTML into blocks with stable ids (pdfplumber; Docling and OCR in an
  optional converter service, CPU only);
- **extraction** in stages by a language model behind an OpenAI-compatible API, with token budgets per
  account - and a check of every extracted wording against the blocks it claims to come from;
- **validation** with SHACL, findings stored row by row; an **editor** with review states; **frozen
  revisions** with stable identifiers;
- **MEM-Schule**: import of a plan from its SPARQL endpoint into a document, export as RDF in the
  Lehrplan ontology of FWU, the KMK's educational standards included;
- **interpretation** (off by default): statements taken apart into what learners do and with what, and
  linked to concepts, by the language model and a search by words and, computed on the operator's own CPU, by
  vectors; editors confirm, rename and merge the concepts; export as RDF;
- **links to authority data** the operator loads: confirmed concepts to Wikidata, the GND and the skills of
  ESCO, vocational curricula to the occupations of the KldB and of ESCO. Rules propose, the language model
  chooses among candidates where it is asked to, and only what editors confirmed is exported.

Not there yet: public read access, competence frameworks other than ESCO, the knowledge map across
curricula, released images.

Good to know:

- The user interface and most of the documentation are **German**; code, comments and commit messages
  are English. The rest of this README is the German guide for development and operation.
- **Licences:** © 2026 Jan Schachtschabel. Code under Apache-2.0 ([LICENSE](LICENSE)): whoever passes
  Curricarta or a work derived from it on keeps the [NOTICE](NOTICE) and names its author. The project's
  own data - the ontology, its vocabularies and profiles, the research notes - under CC BY 4.0. Parts by
  others (the Lehrplan ontology of FWU under CC BY-SA 4.0, the seed, the tokenizer encoding) carry their
  own licences; NOTICE lists them by path. The repository holds **no curriculum texts of third parties
  and no data of MEM-Schule** - the application fetches them at run time, the tests use synthetic plans.
  Nor does it, or an image, hold authority data (Wikidata, GND, ESCO, KldB, introductions of Wikipedia's articles): operators load it
  ("Normdaten" below, sources and terms in NOTICE).
- The ontology lives in [`ontology/`](ontology/) (core, vocabularies, profiles, shapes); its IRIs are
  provisional until the namespace is registered.
- Comments cite the project's design notes as "plan M1 ...", "Gesamtplan ..." or "audit ...". These
  planning documents are not part of the repository.
- Security reports: [SECURITY.md](SECURITY.md). Contributing: [CONTRIBUTING.md](CONTRIBUTING.md).
  Answers for operators: [`docs/uebergabe/`](docs/uebergabe/) (German).

## Entwicklung

Backend (Python 3.13, uv):

```bash
cd backend
uv sync --frozen
.venv/Scripts/python.exe -m pytest
```

`uv.lock` legt alle Versionen für jede Plattform fest, mit Prüfsummen. Wer eine Abhängigkeit
ändert, sperrt neu (`uv lock`) und schreibt die Exporte für die Images neu:
`uv export --frozen --no-dev --format requirements-txt -o ../deploy/requirements-api.txt` und, mit
der Gruppe `convert` (Docling für das Konverter-Image),
`uv export --frozen --no-dev --group convert --format requirements-txt -o ../deploy/requirements-convert.txt`
(Tests vergleichen sie mit dem Lock). torch und torchvision kommen ohne CUDA vom CPU-Index von
PyTorch (`tool.uv.index` `pytorch-cpu`). Der Workflow `.github/workflows/audit.yml` prüft beide Exporte
und `frontend/package-lock.json` wöchentlich, von Hand und in jedem Pull Request, der einen Lock ändert, auf
bekannte Sicherheitslücken (Ausnahmen mit Begründung und Prüfdatum in `deploy/audit-allowlist.toml`).

Datenbank-Tests (Marker `pg`) brauchen einen PostgreSQL-Server nur für Tests, etwa diesen
Container (Daten nur im Arbeitsspeicher, Port nur lokal):

```bash
docker run -d --name curricarta-test-pg -e POSTGRES_USER=curricarta -e POSTGRES_PASSWORD=curricarta-test -e POSTGRES_DB=curricarta -p 127.0.0.1:55432:5432 --tmpfs /var/lib/postgresql/data pgvector/pgvector:pg17
```

Dann legt jeder Test eine eigene Datenbank `curricarta_t_…` an und entfernt sie wieder; jede Sitzung
legt dazu ein oder zwei Vorlagen `curricarta_tpl_…` an und entfernt sie am Ende, nur ein abgebrochener
Lauf kann beide zurücklassen:

```bash
CURRICARTA_TEST_DATABASE_URL=postgresql://curricarta:curricarta-test@127.0.0.1:55432/curricarta .venv/Scripts/python.exe -m pytest
```

Ohne `CURRICARTA_TEST_DATABASE_URL` werden die Datenbank-Tests übersprungen; mit `CURRICARTA_REQUIRE_PG=1`
(oder in CI) scheitern sie stattdessen.

Die S3-Tests (Marker `s3`) laufen gegen einen MinIO-Container nur für Tests (Chainguard-Build,
weil MinIO seit Oktober 2025 keine Community-Images mehr veröffentlicht; Zugangsdaten erfunden,
Daten nur im Arbeitsspeicher). Unter Git Bash vorher `export MSYS_NO_PATHCONV=1`, sonst werden
`/data` und `server /data` zu Windows-Pfaden:

```bash
docker run -d --name curricarta-test-minio -e MINIO_ROOT_USER=curricarta-test -e MINIO_ROOT_PASSWORD=curricarta-test-secret -p 127.0.0.1:59000:9000 --tmpfs /data:rw,uid=65532,gid=65532 cgr.dev/chainguard/minio@sha256:fe57367a6bfc78779367b86ad0cdd3d5df32965b7cb3c000c94032f138627c41 server /data
CURRICARTA_TEST_S3_URL=http://127.0.0.1:59000 CURRICARTA_TEST_S3_ACCESS_KEY=curricarta-test CURRICARTA_TEST_S3_SECRET_KEY=curricarta-test-secret .venv/Scripts/python.exe -m pytest -m s3
```

Ohne `CURRICARTA_TEST_S3_URL` werden sie übersprungen; mit `CURRICARTA_REQUIRE_S3=1` (oder in CI) scheitern sie.

Frontend (Vite, Vue 3, TypeScript; Node 22.22 oder 24.15 und neuer):

```bash
cd frontend
npm ci
npm run dev
```

`npm run dev` dient unter `http://localhost:5173` und reicht `/api` an das Backend auf Port
8000 weiter. `npm test` startet die Tests, `npm run lint` ESLint, `npm run build` prüft die
Typen und baut nach `dist/`, mit den Lizenzen der Schriften und Bibliotheken in
`dist/licenses.txt`.

## Betrieb

`python -m app.db.migrate` wendet die Migrationen an (einmal je Release, nie aus API
oder Worker), `python -m app.vocab.load` lädt die Vokabulare und das Lexikon (die
Terminologieprofile der Bereiche mit ihren Erkennungshinweisen, auch aus Unterordnern wie
`profile/laender/`) aus `ONTOLOGY_DIR` (Standard: `ontology/` dieses Repositorys), `python -m app.serve` startet die API auf `PUBLIC_PORT` und
`INTERNAL_PORT` (`/health`, `/ready`, `/metrics`), `python -m app.jobs.worker` den Worker
(`WORKER_KINDS` beschränkt ihn auf Job-Arten, kommagetrennt). Beide starten nur mit einem
nutzbaren Objektspeicher (lokal etwa `STORAGE_DIR=../data/store`). Der Worker bedient
`/health` und `/metrics` ebenfalls auf `INTERNAL_PORT`; im Cluster hat jeder Pod seinen eigenen.
Die Messgrößen der Warteschlange liest nur die API, die Alarmregeln für Prometheus liegen in
`deploy/alerts/curricarta.rules.yaml`; `docker build --build-arg REVISION=<commit>` nennt den Commit
in `curricarta_build_info`.
`python -m app.retention` räumt auf, gestartet vom Zeitgeber des Betreibers: beendete Jobs nach
`RETENTION_JOBS_DAYS` (Standard 90; der letzte Job eines Dokuments bleibt), Einträge des Audit-Logs nach
`RETENTION_AUDIT_DAYS` (365), die Rohantworten eines Laufs `RETENTION_RAW_ANSWERS_DAYS` (30) nach seinem
Ende; 0 behält alles. Dazu nimmt es Vektoren, die keine Suche mehr vergleicht. Die Buchungen des Kostenbuchs
bleiben immer. `--dry-run` zählt nur; die Ausgabe ist eine JSON-Zeile mit Zählwerten, Exit-Code 3 heißt, dass schon ein Lauf die Sperre hält
(`docs/uebergabe/konfiguration.md`).
`python -m app.db.name_frozen` gibt einmal je Instanz nach Migration 0034 den Spezifikationen und Varianten
der Dokumente, die schon vorher festgeschrieben waren, ihre IRIs (`<dokument>/spec/<schlüssel>`,
`…/variant/<schlüssel>`), nach Migration 0038 ebenso ihren Regeln (`<dokument>/rule-<n>`), wie das
Festschreiben sie heute gibt: eine Regel, die eine spätere Revision kopierte, heißt wie die, der sie
entspricht, auch in einer inzwischen offenen Entwurfskopie, deren Festschreiben den Namen behält. Prüfungen
und Verwendungen benennt er nicht: Ihre Tabellen kamen erst mit Migration 0039 und 0040, ihre IRIs vergibt
das Festschreiben. Hat eine Replica des vorigen Images einen Entwurf mit ihnen festgeschrieben, bleiben sie in
dieser Revision ohne IRI; exportiert wird sie über eine Entwurfskopie, die – mit dem neuen Image – wieder
festgeschrieben wird. Ein zweiter Lauf ändert nichts. Er
läuft, wenn keine Replica des vorigen Images mehr läuft; hat eine solche inzwischen festgeschrieben, ist ein
weiterer Lauf nötig und gefahrlos. Im
Compose-Beispiel: `docker compose -f deploy/docker-compose.yml exec -T api python -m app.db.name_frozen`.
Die Ausgabe ist eine JSON-Zeile mit Zählwerten (`documents`, `specifications`, `variants`, `rules`), ein
Fehler endet mit einer Logzeile und Exit-Code 1, ohne dass etwas benannt ist.
`python -m app.db.map_rules` schreibt für jedes festgeschriebene Dokument, dem auf der Landkarte etwas fehlt oder
das nach einem älteren Regelstand gezählt ist, Fach, Jahrgänge, Stufe, Schulform, seine Zahlen und die Wörter, mit
denen die Suche es findet, neu: einmal nach dem Update auf die Migrationen 0052 bis 0056 und nach jedem, das den
Regelstand hebt (`MAP_RULES`; Reihenfolge und Dauer: `docs/uebergabe/konfiguration.md`, „Reihenfolge beim Update“). Bis dahin nennt die Suche solche Dokumente als noch nicht durchsuchbar. Er läuft, wenn keine
Replica des vorigen Images mehr festschreibt; hat eine solche inzwischen festgeschrieben, ist ein weiterer Lauf
nötig und gefahrlos. Was von Hand gesetzt ist, bleibt. Bis dahin behält ein Dokument seinen Platz. Jedes Dokument
wird für sich geschrieben: Scheitert eines, nennt das Log seine ID, die übrigen sind geschrieben. Im
Compose-Beispiel: `docker compose -f deploy/docker-compose.yml exec -T api python -m app.db.map_rules`.
Die Ausgabe ist eine JSON-Zeile mit Zählwerten (`documents`, `failed`), Exit-Code 1 heißt, dass eines oder der
Lauf selbst scheiterte.
Migration 0035 legt Niveau, Zeit und Umfang als eigene Tabellen an (`level_assignment`, `time_span`,
`workload`); eine Entwurfskopie, die eine Replica des vorigen Images während des Updates anlegt, übernimmt
sie nicht: Die Kopie eines mit Werten festgeschriebenen Dokuments kommt dann ohne sie. Darum alle Replicas
aktualisieren, bevor Werte gesetzt werden (`PUT …/values`).
Migration 0036 merkt sich an jedem Lauf von X5 die Version des Kern-Graphen, den er geprüft hat. Ein Entwurf,
dessen letzte Prüfung eine ältere oder – vor der Migration oder durch eine Replica des vorigen Images –
keine Version nennt, schuldet X5 eine Prüfung (`POST …/check`, ohne Modell), bevor er festgeschrieben wird:
nach dem Update also jeder bisher geprüfte Entwurf einmal, und nach jedem Update, das den Graphen ändert.
Migration 0037 legt die Geltungskontexte einer Spezifikation an (`applicability_context`, mit eigener Zeit
und eigenem Niveau). Eine Replica des vorigen Images kopiert sie nicht: Die Entwurfskopie eines Dokuments,
dessen Kontexte Zeit oder Niveau tragen, verweigert sie dann (`vocabulary_changed`), die eines Dokuments mit
Kontexten ohne Werte kommt ohne sie. Darum alle Replicas aktualisieren, bevor Kontexte gesetzt werden.
Migration 0038 legt die Verknüpfungen der Regeln an (`rule_link`, dazu die Spalten `iri` und `by_hand` an
`frame_part`). Eine Replica des vorigen Images kopiert sie nicht: Die Entwurfskopie eines Dokuments mit
verknüpften Regeln kommt dann ohne die Verknüpfungen, und jede Regel darin gilt als nicht von Hand angelegt
(`by_hand` falsch: eine wird dann beim Entfernen verworfen statt gelöscht). Festgeschrieben bleiben die Regeln
dort ohne IRI, bis `python -m app.db.name_frozen` ein weiteres Mal lief. Darum alle Replicas aktualisieren,
bevor Regeln verknüpft oder von Hand angelegt werden.
Migration 0039 legt die Prüfungen eines Dokuments an (`assessment`, `assessment_target`, dazu die Spalten
`assessment_id` an `level_assignment` und `anchor`). Eine Replica des vorigen Images kopiert sie nicht: Die
Entwurfskopie eines Dokuments mit Prüfungen kommt dann ohne sie, und ein Niveau an einer Prüfung verweigert
die Kopie (`vocabulary_changed`). Festgeschrieben bleiben sie dort ohne IRI. Darum alle Replicas
aktualisieren, bevor Prüfungen angelegt oder festgeschrieben werden.
Migration 0040 legt die Verwendungen der Knoten an (`placement`, dazu die Spalte `placement_id` an
`time_span` und `workload`). Eine Replica des vorigen Images kopiert sie nicht: Die Entwurfskopie eines
Dokuments mit Verwendungen kommt dann ohne sie, und Zeit oder Umfang an einer Verwendung verweigert die Kopie
(`vocabulary_changed`). Festgeschrieben bleiben sie dort ohne IRI. Darum alle Replicas aktualisieren, bevor
Verwendungen angelegt oder festgeschrieben werden.
Läuft ein Worker neben der API auf demselben Rechner, braucht er ein eigenes `INTERNAL_PORT`
(etwa `INTERNAL_PORT=9001`): Sonst startet der zweite Prozess nicht, oder beide teilen sich den
Port still (Windows).

Anmeldung: Es gibt nur API-Tokens (`curricarta_…`), die ein Admin ausgibt; die Datenbank hält ihren
HMAC unter `API_KEY_PEPPER` (Geheimnis, mindestens 32 Zeichen, auch als Datei über
`API_KEY_PEPPER_FILE`). Ohne Pepper startet die API nicht; ein neuer Pepper macht alle Tokens
ungültig.

- Saat des Quellregisters: `python -m app.sources.seed` legt die 1.498 Kandidaten des
  Vergleichsdatensatzes an (`data/seed/vergleichsdatensatz/`, auch im API-Image), ohne Konto
  und ungeprüft, dazu 353 Zugangsnotizen zu gesperrten Portalen und Umwegen (je Land, Schulform
  und Fach; eine Notiz ohne Fach gilt für alle Fächer; die Einzelansicht eines Eintrags nennt
  sie). Ein zweiter Lauf ändert nichts. Vorher muss das Vokabular geladen sein. In Compose:
  `docker compose -f deploy/docker-compose.yml run --rm migrate python -m app.sources.seed`.
- Zweite Saat aus der eigenen Länderrecherche: `python -m app.sources.research_t1` legt die
  668 Dokumente der T1-Tabellen an (`ontology/recherche-ergebnisse/`, auch im API-Image), mit
  Bildungsbereich je Auftrag, Beleg E/S und gekennzeichneten Archiv-, Spiegel- und
  Sekundärquellen (nach Host oder Vermerk; ein Vermerk gilt für jeden Eintrag derselben
  Adresse). Danach meldet der Befehl, wie viele Adressen nur der Vergleichsdatensatz
  kennt, nur die Recherche oder beide. Ein zweiter Lauf ändert nichts. Vorher muss das
  Vokabular geladen sein (alle fünf Bildungsbereiche, sonst Exit-Code 1). In Compose:
  `docker compose -f deploy/docker-compose.yml run --rm migrate python -m app.sources.research_t1`.
- Prüfung der Saat: `POST /api/v1/sources/checks` (nur Admin) startet den Job `source.check`.
  Er fragt jede Adresse der Einträge ohne Konto und ohne Datei einmal ab – nach beiden Saaten
  rund 1.800 Adressen auf über 140 Hosts – und streamt und hasht den Inhalt, ohne ihn zu
  speichern. Jede Adresse, auch jedes Weiterleitungsziel, prüft er zuerst gegen die robots.txt
  ihres Hosts und fragt jeden Host höchstens alle `CHECK_HOST_INTERVAL_S` Sekunden, über alle
  Worker. Nichts wird umgangen: kein anderer User-Agent, kein Archiv oder Spiegel statt der
  Adresse. Ausgänge und Registerstand: 2xx erreichbar; 4xx (auch 403), 5xx, keine Antwort, die
  es geben kann, und ein Verbot laut robots.txt nicht erreichbar; 429 und 503 („später“)
  lassen den Eintrag ungeprüft und halten den Host für die verlangte Zeit (`Retry-After`,
  höchstens ein Tag) zurück; 502, 504, Zeitüberschreitung und Verbindungsabbruch gelten als
  vorübergehend nicht erreichbar. Diese beiden fragt eine spätere Prüfung erneut, und der Host
  wartet bis dahin: seine übrigen Adressen und jede Weiterleitung zu ihm. Ebenso wartet ein
  Host, dessen Name gerade nicht aufgelöst wird oder dessen robots.txt gerade nicht zu haben
  ist; seine Adressen bleiben ungeprüft. Ein Weiterleitungsziel über 2.000 Zeichen wird nicht
  gefragt; die Adresse, die dorthin führt, gilt als nicht erreichbar (endgültig, ohne Status).
  Ein neuer Start prüft nur, was noch offen ist; ein
  Kandidat, der später mit einer schon geprüften Adresse dazukommt, übernimmt deren Ergebnis.
  Ein zweiter Start, solange einer wartet oder läuft, gibt 409 `check_running` mit der Job-ID.
  Der Lauf dauert Stunden (allein ein Host trägt 400 Adressen) und belegt einen Worker; dafür
  einen eigenen Worker mit `WORKER_KINDS=source.check` vorsehen.
- Datei eines Kandidaten: `POST /api/v1/sources/{id}/fetch` (Redaktion und Admin) startet den Job
  `source.fetch_listed` für einen Eintrag ohne Konto, der eine Adresse und noch keine Datei hat.
  - **Höflich wie die Prüfung:** Vor jeder Adresse, auch jedem Weiterleitungsziel, liest er die
    robots.txt und wartet, bis der Host an der Reihe ist (`CHECK_HOST_INTERVAL_S`, gemeinsam mit der
    Prüfung). Verbietet robots.txt die Adresse, endet er mit `robots_forbidden`. Bittet der Host um eine
    Pause (429, 503) oder ist seine robots.txt gerade nicht zu haben, endet er sofort mit
    `host_resting` und lässt den Eintrag, wie er war; ein `Retry-After` hält den Host für alle Worker
    zurück.
  - **Antwort:** 202 mit dem Job; wartet oder läuft schon einer für den Eintrag, 200 mit diesem.
    Weigerungen: 409 `has_file`, `no_address`, `private_entry` (der Eintrag gehört einem Konto), 429
    `too_many_imports` (zählt mit den URL-Importen, `URL_IMPORTS_PER_MINUTE`).
  - **Stand:** Redaktion und Admin lesen ihn am Eintrag (`fetch` in `GET /api/v1/sources/{id}`): der
    offene Job, warum der letzte scheiterte und ab wann der Host wieder gefragt werden darf
    (`rests_until`).
  - **Falsche Datei:** `DELETE /api/v1/sources/{id}/file` (Redaktion und Admin; 204) nimmt sie vom Eintrag. Er
    ist wieder Kandidat, mit dem Stand, den die Prüfung seiner Adresse gab, und lässt sich neu abrufen. Hält
    kein anderer Eintrag dieselben Bytes, gehen ihre Konvertierungen gleich und das Objekt beim nächsten
    Aufräumen; wann und woher sie kam, bleibt vermerkt. Die Rechte sind wieder `unklar`, ohne Beleg und
    Lizenz (die nächste Datei kann ein anderes Werk sein); `geschuetzt` und der Titel bleiben.
    Weigerungen: 409 `private_entry` (der Eintrag eines
    Kontos wird als Ganzes gelöscht), `no_file`, `has_documents`, `job_open`. Audit `source.file.delete`.
  - **Weiterleitungen:** Wohin die Adresse führte (`acquisitions[].chain`), liest bei Einträgen ohne Konto
    nur die Redaktion; andere Konten sehen die erste Adresse.
  - **Beim Update:** Worker mit gesetztem `WORKER_KINDS` brauchen dort `source.fetch_listed`, sonst
    wartet der Job. Am besten bei denen, die `source.fetch` nehmen. Der tägliche Lauf `app.retention` pausiert,
    solange er noch das ältere Image fährt (`docs/uebergabe/sicherung.md`, „Rollback“).
- Stapel von Quellen, nur für die Redaktion und Admin (sonst 403 `not_editor`): `POST /api/v1/batches`
  (`request_key`, eine UUID je Vorhaben, `title`, 1 bis 200 `source_ids`, dazu `sector` und `regions` für Einträge
  ohne eigene Angabe) legt ihn an (201). Derselbe Schlüssel mit demselben Inhalt ist eine Wiederholung und antwortet 200
  mit dem damals angelegten Stapel, in welchem Stand er auch ist; mit anderem Inhalt 409 `key_taken`. Er gilt je Konto.
  Die Worker rufen ab, wandeln um und schätzen, ohne ein Modell zu fragen. Weigerungen: 422 `sector_missing`,
  `no_way_to_fetch`, `unknown_source` (je mit `details.source_ids`), `unknown_sector`, `unknown_region`, 409
  `too_many_batches` (drei offene je Konto).
  - **Stand:** `GET /api/v1/batches` nennt die eigenen, Admins alle; `GET /api/v1/batches/{id}` die Zählwerte je
    Stand, die Schätzung als Spanne, was verbraucht und reserviert ist, den Deckel und was er noch lässt, den Rest des
    Kontingents und die Quellen seitenweise (`state`, `limit`, `offset`). Ein fremder Stapel ist 404 `no_batch`.
    `note` `begun_before` an einer Quelle heißt: Ein anderes Dokument derselben Umwandlung ist schon zum Teil
    ausgelesen (`begun_document_id`); hier entsteht ein neues, und das Gelesene wird noch einmal bezahlt.
    Wie viele das im ganzen Stapel sind, steht in `estimate.sources_begun_before`. `being_read` heißt: Ein solches
    Dokument wird gerade ausgelesen; die Quelle wartet und wird übersprungen, sobald es zu Ende gelesen ist.
    Hat ein anderer Stapel oder jemand von Hand eine Umwandlung inzwischen zu Ende ausgelesen, so zählt die Quelle in
    `estimate.sources_read_since` und in keiner anderen Zahl der Schätzung und des Vorschlags. Sie wird übersprungen
    (`has_document`) und nennt dann das vorhandene Dokument als `document_id`.
  - **Freigabe:** `POST /api/v1/batches/{id}/release` ist die Zustimmung zu den Kosten: `cap_tokens`, dazu der gezeigte
    Vorschlag (`rest_tokens` aus `proposal` als `shown_rest_tokens`, und `price`). Nur das Konto, das ihn gestartet hat und zahlt, gibt frei, auch
    kein Admin (403 `not_payer`). Der Deckel gilt über das ganze Leben des Stapels: Was schon ausgegeben ist, zählt mit.
    Weigerungen: 409 `not_ready`, `figures_changed` (es ist mehr auszugeben als gezeigt oder zu einem anderen
    Preis; der neue Vorschlag steht in `details`), `figures_pending`, `figures_missing`, `host_rests` (`details.rests_until`),
    `nothing_to_read` (nichts ist mehr zu bezahlen; sind alle offenen Quellen inzwischen ausgelesen, endet der Stapel
    ohne Freigabe von selbst als `done`), 422 `cap_too_low` (`details.least_tokens`).
    Ein freigegebener Stapel hält an (`held`, `held_code`) bei `cap_reached`, `no_budget`, `price_changed` und
    `model_failing` (das Sprachmodell fehlt, oder die Quellen enden der Reihe nach an ihm); weiter geht es mit einer
    neuen Freigabe.
  - **Wieder aufnehmen:** `POST /api/v1/batches/{id}/retry` (ebenfalls nur, wer zahlt) nimmt gescheiterte Quellen vom
    letzten fertigen Schritt an wieder auf und verlangt eine neue Freigabe; 409 `not_ready`, `still_reading` (eine Quelle wird
    gerade ausgelesen), `nothing_to_retry` und, wenn der Stapel schon fertig war, `too_many_batches`. Wurde das Dokument
    einer angefangenen Quelle gelöscht, endet sie als `lost`; erst ein Wiederaufnehmen liest sie neu.
  - **Abbrechen:** `POST /api/v1/batches/{id}/cancel` (auch Admin), wiederholbar; 409 `batch_done`. Dateien,
    Umwandlungen und Dokumente bleiben. Audit `batch.create`, `batch.release` (mit Deckel, Schätzung und Preis),
    `batch.retry`, `batch.cancel`.
  - **Beim Update:** Worker mit gesetztem `WORKER_KINDS` brauchen dazu `batch.reckon` und `batch.extract`; Reihenfolge
    und Dauer eines Stapels: `docs/uebergabe/konfiguration.md`.
- Katalog von MEM-Schule: `POST /api/v1/mem/catalog` (nur Admin) startet den Job
  `source.mem_catalog`. Er liest aus jedem erlaubten Graphen des Endpunkts `MEM_SPARQL_URL`
  (öffentliche https-Adresse; BY, RP, SN, BE und die KMK-Bildungsstandards) alle Pläne seitenweise
  in die Tabelle `mem_plan`: Titel, Klasse, Land, Fächer und Schularten. Was der Endpunkt nicht
  mehr hat, fällt heraus; antwortet ein Graph mit gar keinem Plan, bleiben seine bisherigen stehen
  (`kept` im Ergebnis). Pläne, bei denen Graph und Klasse über die KMK uneins sind (KMK-Graph
  ohne Bildungsstandard oder Bildungsstandard anderswo), zählt `mismatched` und das Log. Ist der
  Endpunkt gerade nicht erreichbar, versucht es der Job erneut, beim letzten Versuch endet er mit
  `mem_unavailable` (ebenso der Import); eine
  Antwort, die er nicht annehmen kann, hält die übrigen Graphen nicht auf, beendet den Job danach aber
  (`mem_refused`, mit den Graphen). `MEM_SPARQL_URL` nennt nur Host und Pfad (ohne `@`, `?`, `#`), denn
  sie steht in jeder Namensnennung. Ein zweiter Start, solange einer
  wartet oder läuft, gibt 409 `catalog_running` mit der Job-ID. `GET /api/v1/mem/plans` (Redaktion
  und Admin) sucht im Katalog nach Region (`region`, `DE-SN`; `DE` für die KMK-Bildungsstandards,
  eine unbekannte gibt 422 `unknown_region`), Land (`land`, die IRI aus `LP_0000029`), Fach
  (`subject`, IRI) und Titel (`title`, Teil des Titels in beliebiger Schreibung), seitenweise (`limit`
  bis 200, `offset`); jeder Plan nennt seine Region und wann der Katalog ihn zuletzt gelesen hat
  (`read_at`), die Seite, wann der Katalog zuletzt gelesen wurde (`catalog_read_at`, leer: nie).
- Import eines MEM-Plans: `POST /api/v1/sources/{id}/mem-import` (Redaktion und Admin) mit
  `{plan_iri, conversion_id}` legt in einer Transaktion ein Dokument der fertigen Umwandlung des
  Eintrags an – Bereich Schule, Region aus dem Land des Plans (KMK: `DE`), Typ Lehrplan bzw.
  Bildungsstandards, eine Spezifikation mit dem Plantitel – und reiht den Job `extract.mem_import`
  unter dem Schlüssel der Extraktion ein (202). Der Job fragt den Plan am Endpunkt ab, legt die
  Antworten roh unter dem Lauf ab, schreibt den Baum als Lauf `IM` (Herkunft Import, Prüfstatus
  vorgeschlagen, Anker im Text der Umwandlung, Suchzeit `MEM_SEARCH_BUDGET_S`) und prüft ihn wie X5;
  sein Fortschritt: `mem_read`, `mem_anchor`, dann `check_document`.
  Weigerungen: 422 `mem_unknown_plan` (nicht im Katalog), 404 `mem_no_conversion`, 409 `mem_plan_taken`
  (die Umwandlung hat den Plan schon; `details.document_id`), 503 `service_unavailable` (das Dokument wurde
  gerade entfernt, erneut versuchen). Endete der Job vor `IM`, startet derselbe
  Aufruf ihn auf demselben Dokument neu. Ein Import wird nicht extrahiert oder repariert (409
  `not_extractable`); nach `IM` ist er bearbeitbar und darf neu geprüft werden (`/check`), auch wenn
  sein X5 scheiterte. Die Kostenschätzung nennt für ihn keine Modellanfragen.
- Export eines MEM-Imports: `GET /api/v1/documents/{id}/export.ttl` gibt ein festgeschriebenes Import-Dokument
  als RDF von MEM-Schule aus (Turtle, als Download). Unveränderte Zeilen stehen unter ihrer MEM-IRI und mit
  MEMs Klassen; bearbeitete oder neue Zeilen stehen unter ihrer eigenen IRI. Das Dokument nennt den
  MEM-Plan als Quelle, die Namensnennung und den Rechtestatus; eine Lizenz nur, wo eine für die Daten
  eingetragen ist. Ein bearbeiteter Knoten behält die Grundklasse, die seine MEM-Klassen erreichen; ein
  Verweis ohne Ziel und ohne Halter, den die Redaktion anlegte oder zu einem machte, geht als Hinweis hinaus
  (beides Entscheidungen im Plan, Gesamtreview nach M2-6).
  - **Prüfung:** Vor der Ausgabe prüft ein Kindprozess die Daten gegen die MEM-Shapes, innerhalb von
    `MEM_EXPORT_TIMEOUT_S` (30 s). Das Ergebnis bleibt im Speicher unter `exports/<Dokument>/`, bis sich
    Version, Rechtestatus, Lizenz oder die Shapes ändern.
  - **Weigerungen:** 409 `export_not_frozen`, `not_mem_import` und `export_invalid` (Verletzungen je Zeile in
    `details.violations`); 503 `export_unavailable` mit `Retry-After`; 429 `too_many_exports`
    (`EXPORTS_PER_MINUTE`, Standard 10). Zugriff hat, wer das Dokument bearbeiten und den Inhalt seines
    Eintrags lesen darf.
  - **Oberfläche:** Den Import bietet die Seite des Eintrags Redaktion und Admin unter „Import aus
    MEM-Schule“ an, sobald die Umwandlung fertig ist: Suche nach Land (Bund für die KMK) und Titel, der
    Stand des Katalogs (Admins lesen ihn dort ein), Namensnennung und Lizenz des gewählten Plans. Die
    Dokumentseite eines Imports nennt seine Herkunft, verfolgt den Import (Neustart, solange `IM` nicht
    fertig ist) und bietet nach dem Festschreiben den Export an: Die Datei wird mit dem Token geladen und
    gespeichert; Verletzungen stehen als Tabelle, mit Links auf die Zeilen im Baum, wo sie eine Zeile treffen.
- Kern-Export: `GET /api/v1/documents/{id}/kern.ttl` gibt jedes festgeschriebene Dokument – extrahiert oder
  aus MEM-Schule importiert – als RDF nach dem Curriculum-Kern 1.0 aus (Turtle, als Download), unter den IRIs,
  die es beim Festschreiben bekam: Werk (`cur:versionOf`), Revision (`owl:versionInfo`), ersetzte Ausgabe,
  Spezifikationen mit ihren Geltungskontexten (`cur:applicability`), Varianten, Knoten und Aussagen mit ihren
  Niveaus, Zeiträumen und Umfängen (`cur:levelAssignment`, `cur:timeSpan`, `cur:workload`/`cur:totalWorkload`),
  Regeln (`<dokument>/rule-<n>`), Prüfungen mit ihren Niveaus (`<dokument>/assessment-<n>`) und Verwendungen
  mit ihren Zeiträumen und Umfängen (`<dokument>/placement-<n>`); Fundstellen, Werte, Geltungskontexte und
  die Quelldatei als leere Knoten. Verworfene Aussagen, Werte, Regeln, Prüfungen und Verwendungen fehlen
  darin wie im Graphen, den X5 prüft; ein verworfener Knoten bleibt. Er nennt
  die Quelldatei mit Prüfsumme, als Quelle (`dct:source`) die Adresse des Eintrags, wo er eine hat (ein
  hochgeladener ohne Adresse nennt nur die Prüfsumme), und den Rechtestatus der Wortlaute (`dct:rights`),
  keine Lizenz eigener Angaben. Ein Import nennt dazu wie sein MEM-Export den MEM-Plan als Quelle und Herkunft
  (`prov:wasDerivedFrom`), die Namensnennung und, wo eingetragen, die Lizenz der MEM-Daten am Plan. Die Zahl der
  beim Festschreiben angenommenen Verstöße steht im Kopf `Curricarta-Accepted-Violations` und als
  Kommentarzeile am Anfang der Datei. Die Version des Kern-Graphen (heute 13) steigt mit jeder Änderung
  dessen, was der Graph aus denselben Zeilen macht, oder wie X5 ihn prüft (Formen, Modell, pyshacl); jeder
  Lauf von X5 merkt sich die, unter der er prüfte.
  Hat X5 das Dokument unter einer anderen Version des Kern-Graphen geprüft, als die API jetzt baut – oder
  vor Migration 0036, dann `unknown` –, nennt der Kopf
  `Curricarta-Graph-Version` beide (`checked=unknown; built=13`), ebenso eine Kommentarzeile; festgeschrieben
  wird es nicht neu geprüft, die Zahl der angenommenen Verstöße bleibt die beim Festschreiben.
  - **Bau:** ein Kindprozess je Export, höchstens zwei je Prozess, innerhalb von `KERN_EXPORT_TIMEOUT_S`
    (30 s), ohne erneute SHACL-Prüfung (X5 hat denselben Graphen unter Entwurfsnamen geprüft). Das Ergebnis
    bleibt im Speicher unter `exports/<Dokument>/`, bis sich Revision, Version des Exports oder des
    Kern-Graphen, rdflib, Rechtestatus, Zahl der angenommenen Verstöße, Adresse des Eintrags, Lizenz oder
    Namensnennung des Imports, die Länder oder die Begriffe ändern, die das Vokabular zu Einheit und
    Voraussetzungsart einer Regel nennt; zwei Bauten ergeben dieselben Bytes. Wie lange ein Bau
    dauert, misst `python -m app.exports.measure_kern [Knoten] [Aussagen] [Werte]` an einem synthetischen
    Dokument, X5 auf demselben daneben (`docs/uebergabe/konfiguration.md`).
  - **Weigerungen:** 409 `export_not_frozen`; 409 `export_unnamed` für ein Dokument, das vor der Vergabe der
    Spezifikations- oder Regel-IRIs festgeschrieben wurde, bis `python -m app.db.name_frozen` lief, und für
    eines, dessen Prüfungen oder Verwendungen eine Replica des vorigen Images ohne IRI festschrieb (Migration
    0039, 0040): Exportiert wird dann seine Entwurfskopie, sobald sie festgeschrieben ist; 503
    `export_unavailable` mit `Retry-After`; 429 `too_many_exports` (`EXPORTS_PER_MINUTE` zählt beide Exporte
    zusammen, auch eine Anfrage, die danach mit `export_unnamed` endet).
  - **Wer was bekommt:** alles, wer das Dokument bearbeitet und den Inhalt seines Eintrags lesen darf. Jedes
    andere Konto bekommt ein freigegebenes Dokument, solange der Rechtestatus der Quelle und
    `THIRD_PARTY_VERBATIM` den Wortlaut ganz freigeben (sonst 403 `wording_hidden`; ein nicht freigegebenes ist
    ihm 404 `no_document`), und zwar das, was ihm auch die Seiten zeigen: keine verworfene Zeile und nichts
    unter einem verworfenen Knoten, an jeder Zeile und jedem Wert den Prüfstatus. Es fehlen die Adresse eines
    fremden Eintrags, die Quelldatei, eine nicht freigegebene ersetzte Ausgabe und was die Seiten anderen nicht
    nennen (etwa Rechtsform und Geltungsdauer, Layout, Zeichenstellen). Die Kommentarzeilen sagen, dass die
    Datei nicht das ganze Dokument ist und nach welchem Rechtestatus sie den Wortlaut enthält; von der Prüfung
    durch X5 sagt sie nichts, und beide Köpfe fehlen. Auch diese Datei wird aufgehoben, unter
    eigenem Schlüssel; ausgegeben wird sie nur über diese Route, die die Rechte jedes Mal neu prüft, zuletzt vor
    dem ersten Byte.
  - **Oberfläche:** Die Dokumentseite bietet ihn nach dem Festschreiben unter „Export als Curriculum-Kern“
    an; ein Import hat beide Knöpfe.
- Export der Konzepte: `GET /api/v1/documents/{id}/concepts.ttl` gibt neben dem Kern-Export, was in ein
  festgeschriebenes Dokument gedeutet wurde (Turtle, als Download). Der Kern-Export bleibt davon unberührt;
  diese Datei nennt seine Aussagen und Knoten nur mit ihrer IRI.
  - **Zerlegungen** (`cur:Decomposition`, leere Knoten) stehen darin, geprüft oder nicht, jede mit Herkunft,
    Prüfstatus und Konfidenz; verworfene fehlen, ebenso solche, zu denen der Wortlaut oder die Art der Aussage
    nicht mehr passt.
  - **Bezüge** (`cur:mentions`, `cur:expresses`, an Knoten auch `cur:inArea`) stehen darin nur, wenn der Bezug und sein Konzept bestätigt
    sind, denn die Kante selbst kann keinen Prüfstatus tragen. Ein zusammengelegtes Konzept erscheint als das,
    in dem es aufging.
  - **Konzepte:** die verknüpften, dazu ihre Oberbegriffe und der Inhalt einer Kompetenz, mit Bezeichnung,
    Alternativen (`skos:altLabel`), Körnung und dem Zusatz bei Homonymen (`skos:scopeNote`). Vorschläge und
    verborgene Bezeichnungen (darunter die vor einer Umbenennung) gehen nicht hinaus.
  - **Normdaten:** zu jedem genannten Konzept die bestätigten Verknüpfungen mit Wikidata, GND und ESCO
    (`cur:Alignment` mit eigener IRI, dazu die Kurzform am Konzept, etwa `skos:closeMatch`), auch die der darin
    aufgegangenen Konzepte. Vom Ziel stehen IRI, System und Fassung darin, nie Bezeichnung oder Beschreibung.
    Brachte eine Zusammenlegung zwei bestätigte `exactMatch` desselben Systems zusammen, kann nur einer gelten:
    Die Datei gibt beide als `closeMatch` aus, gespeichert bleiben sie, wie sie sind. Nennt die Datei Einträge
    aus ESCO, steht deren Pflichtsatz in den Kommentarzeilen und als `dcterms:source` am Schema der Konzepte
    (führt ein Beruf dorthin, an diesem).
  - **Berufe:** die bestätigten Berufe der Spezifikationen (`cur:occupation`, `cur:Occupation`) mit dem Code der
    KldB (`beruf:kldbCode`) und den Worten des Dokuments als `rdfs:label`, je Beruf eines: Nennen ihn mehrere
    Spezifikationen verschieden, gilt die erste nach ihrem Schlüssel; nennt ihn das Dokument nicht wörtlich,
    fehlt es. Die Benennung der Bundesagentur steht nie darin, ihre Quelle in den Kommentarzeilen und als `dcterms:source` am Beruf. Bestätigte Verknüpfungen eines Berufs mit ESCO stehen
    darin wie die der Konzepte.
  - **Zählung:** Der Kopf `Curricarta-Generated` und die Kommentarzeilen der Datei nennen die erzeugten
    Zerlegungen, die ungeprüften davon, die Bezüge, die als ungeprüft ausgelassenen, ebenso die Verknüpfungen
    und die ausgelassenen davon, dazu die als `closeMatch` ausgegebenen `exactMatch`, die Berufe und die
    ausgelassenen davon (`generated=3; unreviewed=2; links=1; unreviewed-links=4; alignments=2;
    unreviewed-alignments=1; exact-as-close=0; occupations=1; unreviewed-occupations=0`). Ein nie gedeutetes
    Dokument gibt einen leeren Graphen mit Nullen.
  - **Bau:** bei jeder Anfrage neu aus einem Schnappschuss der Datenbank, ohne Ablage, da jede Prüfung den
    Inhalt ändert; in den Kindprozessen und der Zeit des Kern-Exports, davon höchstens einer für alle, die
    bearbeiten, und einer für alle anderen, beim Kern-Export mitgezählt. Auch mit `INTERPRETATION_ENABLED=false` gibt die Route aus, was da ist: Sie fragt kein
    Modell.
  - **Weigerungen:** wie beim Kern-Export, ohne `export_unnamed`: 409 `export_not_frozen`, 503
    `export_unavailable` mit `Retry-After`, 429 `too_many_exports` (`EXPORTS_PER_MINUTE` zählt alle drei
    Exporte zusammen).
  - **Wer was bekommt:** wie beim Kern-Export. Andere Konten bekommen nur, was bestätigt ist, auch von den
    Zerlegungen, ohne deren Konfidenz und ohne die Rolle, die eine Verknüpfung bestätigte; wie viel ungeprüft
    ist, nennen ihnen weder der Kopf `Curricarta-Generated` noch die Kommentarzeilen.
  - **Oberfläche:** Sie hat dafür noch keinen Knopf; die Datei gibt nur die Route.
- Register: `GET /api/v1/sources` nennt die Einträge, die das Konto sieht, die neuesten zuerst;
  `POST /api/v1/sources` lädt eine Datei hoch (`multipart/form-data`, bis `MAX_UPLOAD_MB`),
  `POST /api/v1/sources/import` holt sie von ihrer Adresse; `PATCH /api/v1/sources/{id}` ändert einen
  Eintrag (sein Eigentümer die Beschreibung, Redaktion und Admin auch die Nutzungsbedingungen); nennt die
  Anfrage in `rights_status_seen` den Rechtestatus, der vor Augen stand, und hat der Eintrag inzwischen einen
  anderen, antwortet 409 `rights_changed`, und nichts ist geändert;
  `GET /api/v1/sources/{id}/file` gibt die Datei eines Eintrags als Download aus (wer sie bekommt:
  `docs/uebergabe/anforderungen.md`, „Datei-Download?“).
  `GET /api/v1/info` nennt ohne Token Name und Version des Dienstes, was Besucher dürfen, und die
  Uploadgrenze.
- Konvertierung (X0): `POST /api/v1/sources/{id}/conversions` startet für die Datei eines
  Eintrags den Job `source.convert` (pdfplumber) oder `source.convert_docling` (Docling) (202) oder
  gibt die vorhandene Konvertierung zurück (200, eine gescheiterte startet neu). Welche Engines
  angeboten sind, sagt `CONVERSION_ENGINES` (kommagetrennt, Standard `pdfplumber`; eine andere im Body:
  422 `engine_not_offered`). Fehlt `engine` im Body (die Oberfläche nennt keine), gilt die Engine einer
  vorhandenen, nicht gescheiterten Konvertierung der Datei (kostenlos), sonst die erste angebotene, deren
  Seiten das Konto bezahlen kann – pdfplumber ist frei, Docling nicht, wo es für diese Datei an
  Seitenmangel scheiterte. Fehlt `engine` im Abruf, gilt die erste vorhandene, nicht gescheiterte
  Konvertierung in der angebotenen Reihenfolge, dann eine einer nicht mehr angebotenen Engine, eine
  gescheiterte nur, wo keine andere ist. Docling-Seiten kosten: Sie zählen gegen `page_limit` des
  Kontingents und werden gebucht, wenn die Konvertierung fertig ist; ein Konto ohne Seiten oder ohne
  Kontingent startet keine (403 `no_pages`). Der Job hält die Datei beim Start an die Restseiten: keine
  übrig oder eine längere Datei endet mit `no_pages`, bevor Docling liest (eine auch über
  `MAX_PDF_PAGES`: `too_many_pages`). Genau ist das, wo ein Konverter läuft; laufen mehrere nebeneinander,
  kann ein Konto je weiterem um eine Datei überziehen. `GET /api/v1/sources/{id}/conversion` nennt Stand,
  Seiten, gedruckte Seiten und Befunde, `GET /api/v1/sources/{id}/conversion/blocks?page=N` die Blöcke
  einer Seite (`p<Seite>-b<Block>`,
  Tabellenzellen `T<n>:r<i>c<j>`). Wer die Datei eines Eintrags lesen darf (Eigentümer,
  Redaktion, Admin; Einträge ohne Konto nach `THIRD_PARTY_MARKDOWN` und nur mit dem Rechtestatus
  `amtlich` oder `offen_lizenziert` und unter `THIRD_PARTY_VERBATIM=full`, sonst 403 `file_hidden`), darf sie umwandeln lassen
  und die Blöcke lesen. Die Konvertierung gehört zur Datei (gleiche SHA-256), nicht zum Eintrag:
  Ein Konto, das dieselbe Datei hochlädt, findet die vorhandene und erfährt so, dass die Datei
  schon hier war – der Preis dafür, jede Datei nur einmal umzuwandeln. Die Job-ID nennt die
  Antwort nur dem Konto, das den Job gestartet hat, und Admins. Umgewandelt werden PDF, DOCX und
  HTML: Gefragt wird nur eine Engine, die den Typ des Eintrags liest – pdfplumber PDFs, Docling auch DOCX
  und HTML (unten) –, ohne `engine` die erste angebotene davon; liest keine angebotene den Typ (Markdown,
  Text, Turtle, RTF, ein DOCX oder eine HTML-Seite ohne Docling, ein anderes Paket wie XLSX oder ODT, das
  seiner Signatur nach als DOCX gilt, aber seine Endung behält), antwortet die API 422 `not_pdf`. Welche
  Engines die Datei eines Eintrags lesen, nennt `GET /api/v1/sources/{id}` in `conversion_engines`
  (`app/conversion/readers.py`); die Seite des Eintrags bietet die Umwandlung nur dort an. Ob irgendeine Engine
  sie liest, angeboten oder nicht, sagt `conversion_readable`: Eine Umwandlung, die Docling machte, als es
  angeboten war, bleibt so mit Blöcken und Dokumenten sichtbar, nur ohne Neustart. Der Job bekommt
  den Typ mit, schreibt die Datei mit dessen Endung und prüft sie an ihren Bytes (sonst `not_pdf`). pdfplumber liest
  keine Scans: Tragen weniger als vier Fünftel der Seiten Text, endet es mit `needs_ocr`, und eine
  Anfrage ohne Engine nimmt danach eine, die Scans liest. Docling liest jede Seite mit weniger als
  20 Zeichen Text und Bildern über mindestens 5 % der Fläche per Texterkennung (OCR, unten); mehr als
  200 solcher Seiten enden mit `too_many_ocr_pages`, bevor eine gelesen wird. Mehr als
  `MAX_PDF_PAGES` (800) Seiten enden mit `too_many_pages`, eine Seite mit mehr als 100.000 Zeichen
  mit `too_dense`, länger als `CONVERT_TIMEOUT_S` (900 s) mit `timed_out`. Die Umwandlung läuft
  in einem eigenen Kindprozess, den Abbruch, Frist und Lease-Verlust beenden; dafür eigene
  Worker mit `WORKER_KINDS=source.convert` vorsehen, ein Job je Pod, und für Docling Worker des
  Konverter-Images mit `WORKER_KINDS=source.convert_docling` (unten). Nur ein Worker, in dem Docling
  installiert ist, kennt diese Job-Art; ohne die Modelle unter `/models` startet er nicht.
  `CHILD_MEMORY_LIMIT_MB` (ohne Standard) begrenzt unter Linux zusätzlich den Speicher jedes
  Kindprozesses, der Umwandlung wie der SHACL-Prüfung; was eine Anforderung über der Grenze
  beendet, steht in `docs/uebergabe/konfiguration.md`.
- Formular: `GET /api/v1/profiles/{bereich}/form` (jedes Konto; `bereich` wie `school`) nennt die
  Felder eines Knotens und einer Aussage mit Art, Pflicht, Mehrfachwert und Höchstlänge und je
  Auswahlliste die aktiven Werte des Profils, nach Label geordnet – Knotentypen und Unterarten mit
  Label, weiteren Namen, Definition, Anmerkung, Abgrenzung und Beispielen; kein aktives Profil: 404
  `unknown_sector`. Die Felder sind nicht laxer als die SHACL-Formen des Kerns (Test). `values` nennt je
  Art der Werte (`level_assignments`, `time_spans`, `workloads`) die Träger, an denen sie angeboten wird
  (Niveau an Knoten, Aussage, Spezifikation und Prüfung; Zeit und Umfang an Knoten und Spezifikation), ihre
  Felder
  (auch `number`, `boolean`) und bei `workloads` die Art der Zeiträume (`periods`); Niveaus und
  Kompetenzdimensionen tragen ihr Niveausystem bzw. Kompetenzmodell als `group`, dessen Label `groups` nennt;
  ein Niveau dazu die Dimension seines Systems (`dimension`), und `rules` nennt, welche Dimensionen ein Träger
  nach den SHACL-Formen nie trägt (Qualifikationsniveau an einer Aussage, Noten außer an einem Standard,
  an einer Prüfungsspezifikation – `unless` nennt die Klasse, `cur:AssessmentSpecification` – und nie in
  einem Geltungskontext, Träger `applicability_context`). `context` nennt die Felder eines Geltungskontexts
  (`sector`, `formality`, `institution_text`, `target_group_text`) und die Arten seiner Werte
  (`level_assignments`, `time_spans`).
- Dokumente: `POST /api/v1/documents` (`source_id`, `conversion_id`, `sector`, `regions`) legt aus der
  fertigen Umwandlung eines Eintrags ein Dokument an und startet seine Extraktion (202 mit Dokument und
  Job), als Modelljob zugelassen (403 `no_budget`, 429 `too_many_jobs` / `too_many_starts`). `POST
  /api/v1/documents/{id}/extraction` startet sie neu, nur durch den Eigentümer (403 `not_owner`) und solange
  er den Inhalt des Eintrags lesen darf (403 `file_hidden`), nicht für ein festgeschriebenes Dokument (409
  `frozen`), keine Entwurfskopie und kein Import aus MEM-Schule (409 `not_extractable`; wie die Reparatur); `GET
  /api/v1/documents?source_id=…` (alle des Eintrags, mit `work_id=…` alle des Werks, die der Aufrufer
  lesen darf – ein unbekanntes oder ihm verborgenes Werk gibt eine leere Liste; ohne beides die neuesten 100,
  veraltet, dafür gibt es `GET /documents/page`), `GET /documents/{id}`,
  `GET /documents/{id}/runs`, `GET /documents/{id}/units`,
  `GET /documents/{id}/findings` lesen sie (`units` und `findings` nur, wer auch den Inhalt des Eintrags lesen
  darf, sonst 403 `file_hidden` – ihre Pfade und Befunde nennen Titel und Wortlaut)
  (jedes Dokument mit `issuer`, `edition`, `work` – Id, Titel, Land,
  Kurztitel, IRI –, `iri`, `revision`, `frozen_at` und `copy_of`, der Revision, die eine Entwurfskopie
  kopiert, und `mem` (Plan-IRI, Namensnennung und Lizenz eines Imports aus MEM-Schule, sonst leer); die Job-ID nur für Eigentümer und Admins, den Fehlercode des letzten Jobs,
  `extraction.error_code`, alle Leser; `units`: die Arbeitspakete mit Stand `done` samt Zahl der Aussagen,
  `open`, `frame` oder `none`, vor X2 leer; `findings`: die Befunde der Stufen, Verstöße zuerst, je mit Art,
  Wortlaut oder Titel der Zeile, die sie betreffen (gekürzt mit „…“) – bei einem Wert (Niveau, Zeitraum,
  Umfang) die seines Trägers, den `focus.holder_kind` und `focus.holder_id` nennen (ein Zeitraum eines
  Umfangs den des Umfangs; keinen, wo der Wert nicht mehr besteht) –, dem Arbeitspaket, das sie nennen, und
  der Sprache der Meldung, wo die Stufe sie kennt (`message_lang`: „de“ für die deutschen Meldungen der
  SHACL-Formen, sonst Englisch) – höchstens 500, die Zahlen je Schwere über alle). Ein Dokument lesen und
  bearbeiten sein Eigentümer und die Redaktion, ein freigegebenes lesen auch andere Konten; ändern und seinen
  Arbeitsstand (Läufe, Einheiten, Befunde, Stand der Deutung) lesen dürfen diese nicht: 403
  `not_yours_to_edit`. Was andere Konten lesen, entscheidet die Abfrage Feld für Feld: Gliederung, Nummern und
  Listenwerte immer, den Wortlaut nur, wo der Rechtestatus der Quelle und `THIRD_PARTY_VERBATIM` ihn ganz
  erlauben. Jede Antwort zu einem Dokument sagt es in `wording` (`full`, `quote`, `hidden`; ein verborgenes
  Feld ist `null`, eine Liste leer) und das Dokument in `may_edit`, ob der Aufrufer es bearbeiten darf.
  Verworfenes, vorgeschlagene Deutungen, die Zahlen des Prüfstands und die Adresse einer privaten Quelle
  (`origin_url`) erfahren andere nicht. Wessen Eintrag geschlossen wurde, der liest das eigene freigegebene
  Dokument wie jedes andere Konto. Je Dokument wartet oder
  läuft höchstens ein Extraktionsjob (`job.unique_key`, Migration 0018): ein Start dabei gibt den laufenden
  zurück (200); ebenso ein neues Dokument desselben Eintrags und derselben Konvertierung, solange eines des
  Kontos daraus extrahiert wird – dann 200 mit diesem (`made: false`).
- Reparatur: `POST /api/v1/documents/{id}/repair` startet den Job `extract.repair` (X6, dann X5
  erneut) – nur durch den Eigentümer und solange er den Inhalt lesen darf, wie ein Neustart,
  sobald X5 das Dokument geprüft hat (409 `not_checked`) und Befunde eines Arbeitspakets eine
  Reparatur verlangen (409 `nothing_to_repair`), zugelassen als Modelljob. Er teilt den
  Schlüssel der Extraktion: Ein Start, während eine Extraktion oder Reparatur wartet oder läuft,
  gibt diese zurück (200), in beide Richtungen. Solange ein Schritt der Deutung wartet oder läuft, startet sie
  nicht (409 `job_open`). `findings` nennt dem Eigentümer nach X5 in
  `repairable` die Pakete, die eine Reparatur fragen würde; `extraction.kind` sagt jedem Leser,
  welcher Art der letzte Job ist.
- Deutung: `POST /api/v1/documents/{id}/interpretation` startet den Job `interpret.run` – nur durch den
  Eigentümer und solange er den Inhalt lesen darf, zugelassen als Modelljob, auch an einem festgeschriebenen
  Dokument. Wartet oder läuft schon ein Schritt der Folge, kommt dieser zurück (200). Sonst 409
  `interpretation_locked` (`INTERPRETATION_ENABLED` aus), `not_checked` (X5 hat das Dokument nicht so geprüft,
  wie es jetzt ist), `not_interpretable` (Import aus MEM-Schule) oder `job_open` (eine Reparatur wartet oder
  läuft). `GET /api/v1/documents/{id}/interpretation`
  nennt jedem Leser des Inhalts den Schalter (`enabled`), warum ein Start gerade nicht geht (`closed`), den
  offenen, sonst den letzten Schritt (`step`; `job_id` nur für Eigentümer und Admin, abgebrochen wird über
  `POST /api/v1/jobs/{id}/cancel`), Aussagen nach ihrem Stand (`decomposed`, `due`, `stale`, `unreviewed`;
  `cut` und `unformed`: woran das Modell scheiterte und was ein Start daher auslässt; `too_long`: was im letzten
  Lauf nicht in das Fenster des Modells passte), Titel mit Verknüpfungen ebenso (`titles`: `stale`, `unreviewed`) und
  je Teil den letzten Lauf mit seinen Zahlen (`runs`, darunter `cut`, `unformed`, `unanswered`, `too_long`).
  `GET /api/v1/documents/{id}/interpretation/next?kind=…` nennt in der Reihenfolge des Baums die nächste Aussage
  oder den nächsten Titel, der noch zu prüfen (`unreviewed`), überholt (`stale`) oder ausgelassen (`held`: `cut`,
  `unformed`, `too_long`) ist, mit Platz und Gesamtzahl: nach `after`, der ID einer Aussage oder eines Knotens
  (sonst 404 `no_statement`), mit `direction=back` davor; am Ende `null`, ohne von vorn zu beginnen.
  `GET /api/v1/documents/{id}/interpretation/statements/{statement_id}` liest die Zerlegungen einer Aussage
  mit ihren Verknüpfungen, Herkunft, Prüfstand, `stale`, `checks` und der Sicherheit als Stufe (`high`,
  `middle`, `low`); `GET /api/v1/documents/{id}/interpretation/nodes/{node_id}` liest die Verknüpfungen eines
  Knotentitels. `POST /api/v1/documents/{id}/interpretation/review` setzt den Prüfstand von bis zu 2.000
  Zerlegungen und Verknüpfungen, `PUT /api/v1/documents/{id}/interpretation/links` verknüpft eine Stelle mit
  einem Konzept, auch anstelle einer anderen Verknüpfung (`replaces`).
  `POST /api/v1/documents/{id}/interpretation/concepts` verknüpft eine Stelle mit dem Inhalt, den eine Bezeichnung
  (`label`) nennt, und schlägt ihn im Dokument vor, wo es ihn noch nicht gibt; ein Vorschlag bleibt er, bis die
  Redaktion ihn bestätigt. Benennt die Bezeichnung nicht eindeutig ein Konzept, 409 `label_taken` mit denen, die
  gemeint sein können (`details.concepts`); eine Klammer am Ende („Folge (Mathematik)“) gilt als Zusatz und
  unterscheidet davon. Hat die Redaktion das Konzept verworfen, 409 `concept_decided`.
  All das darf, wer das Dokument bearbeiten darf, auch bei ausgeschalteter Deutung; ist eine Zeile inzwischen
  anders, 409 `stale_revision`.
  `unreviewed` zählt Verknüpfungen nicht mit, deren Konzept die Redaktion verworfen hat: Dort ist ein anderes zu
  wählen. In der Oberfläche startet der Abschnitt „Deutung“ auf der Seite des Dokuments die Deutung und zeigt ihren
  Stand; geprüft wird im Baum, im Abschnitt „Deutung“ der gewählten Zeile.
- Berufe: `GET /api/v1/documents/{id}/occupations` nennt zu jeder Spezifikation eines Dokuments die Berufe, für die
  sie ausbildet, mit dem Code der KldB, den Worten des Dokuments, Prüfstand und den bestätigten Verknüpfungen mit
  ESCO, auch Vorschläge und verworfene; lesen darf das, wer das Dokument mit Inhalt lesen darf. Die Benennung der
  KldB (`occupation.name`) bekommen nur Redaktion/Admin, alle anderen `null`.
  Alles Weitere dürfen nur Redaktion/Admin (sonst 403 `not_editor`), auch am festgeschriebenen Dokument.
  `POST /api/v1/documents/{id}/occupations/{link_id}/review` bestätigt, verwirft oder nimmt zurück.
  `PUT /api/v1/documents/{id}/occupations` setzt einen Beruf aus dem Verzeichnis (`code` und `name`) und bestätigt
  ihn im selben Schritt; mit `replaces` verwirft das den bisherigen. `seen` nennt alle gezeigten Verknüpfungen der
  Spezifikation mit ihrer Revision. Verworfen ist immer nur dieser eine Beruf; ein anderer wird weiter
  vorgeschlagen. Abgelehnt wird mit 404 `no_specification`, 409 `stale_revision`, `no_such_target` (das Verzeichnis
  hat die Benennung nicht unter diesem Code) und `no_iri_base`.
  `GET /api/v1/occupations?q=` sucht Benennungen im Verzeichnis (höchstens 20).
  `GET /api/v1/documents/{id}/occupations/open` nennt die Spezifikationen, deren Text einen Beruf nennt, aber nicht
  eindeutig, mit den infrage kommenden Benennungen (höchstens zehn). Das wird jedes Mal neu verglichen, bei vielen
  Benennungen in einem Kindprozess, je Prozess der API höchstens zwei Vergleiche zugleich; reicht die Zeit nicht, 503
  `occupations_unavailable` mit `Retry-After`. In der Oberfläche steht das im Abschnitt „Beruf“ auf der Seite eines
  Dokuments der beruflichen Bildung.
  Wer den Dienst betreibt, prüft vor dem Laden der KldB die Nutzungsbedingungen der Bundesagentur für Arbeit: Das
  Verzeichnis wird nicht mitgeliefert. Wo Benennungen oder Codes daraus erscheinen, nennt der Dienst die Quelle:
  „© Statistik der Bundesagentur für Arbeit“.
- Konzepte: `GET /api/v1/concepts?q=` findet bestätigte Konzepte am Wortanfang und nach Wörtern (höchstens 500
  Zeichen), mit `document_id` auch die Vorschläge dieses Dokuments; `GET /api/v1/concepts/{id}` liest eines mit
  seinen Namen. Einen Vorschlag sieht nur, wer sein Dokument mit Inhalt bearbeiten darf (sonst 404 `no_concept`).
  Frühere Namen und die Namen zusammengeführter Vorschläge zeigt und findet nur die Redaktion, sonst nur, wer mit
  dem Dokument sucht, aus dem sie stammen.
  Beides fragt weder ein Modell noch das Netz. Nur Redaktion/Admin (sonst 403 `not_editor`):
  `GET /api/v1/concepts/review` nennt die offenen Vorschläge aller Dokumente nach Gruppen (weiter mit `after`;
  je Gruppe höchstens 500, `count` zählt alle),
  `POST /api/v1/concepts/confirm` macht aus einer Gruppe ein Konzept für alle, `POST /api/v1/concepts/reject`
  und `POST /api/v1/concepts/reopen` verwerfen Vorschläge und nehmen das zurück, `POST /api/v1/concepts/merge`
  und `POST /api/v1/concepts/undo-merge` führen zusammen und trennen wieder (`keeping`: bestätigte Kompetenzen,
  die beim Ziel bleiben), `PATCH /api/v1/concepts/{id}` ändert Namen, Oberbegriffe, Granularität und
  Definition. Jede Änderung nennt gelesene Revisionen und gilt ganz oder gar nicht. Abgelehnt wird mit 409, etwa
  `concept_exists`, `competency_exists`, `proposal_exists` oder `name_taken` (je mit `details.concept_id`),
  `content_not_confirmed`, `merge_ring` oder `no_iri_base`. Das Audit-Protokoll hält IDs fest, keine Wortlaute.
  In der Oberfläche prüft die Redaktion die Vorschläge auf der Seite „Konzepte prüfen“ (`/konzepte`); zurücknehmen
  lässt sich eine Entscheidung dort, bis die Seite verlassen wird.
- Verknüpfungen mit Normdaten: `GET /api/v1/concepts/{id}` nennt unter `alignments` die bestätigten Verknüpfungen
  eines Konzepts mit Wikidata, GND und ESCO; Redaktion/Admin sehen dort auch die Vorschläge und je
  Verknüpfung, ob der geladene Abzug den Eintrag nicht mehr kennt (`target_gone`, für andere `null`). Hat der Betrieb die Einleitungen der Wikipedia geladen, steht
  bei Wikidata-Einträgen der Anfang des Artikels dabei, immer mit Titel, Adresse, Stand und Lizenz und immer gekürzt, auch wo nichts im Text es zeigt: hier und bei
  `GET /api/v1/concepts/{id}/alignments` unter `introductions` je Verknüpfung, in der Prüfliste und der Suche als `introduction`, sonst `null`. Kein Export enthält ihn. Alles Weitere dürfen
  nur Redaktion/Admin (sonst 403 `not_editor`), und nichts davon fragt das Netz: Gelesen werden die geladenen
  Abzüge. `POST /api/v1/alignments/run` mit `{"model": false}` startet den Lauf nach Regeln über alle fälligen
  Konzepte (202), ohne Budget oder Zulassung eines Modells; mit `{"model": true}` wählt das Sprachmodell in den
  Fällen, die die Regeln offen ließen, als Modelljob auf Kosten dessen, der ihn startet (403 `no_budget`, 429
  `too_many_jobs`, `too_many_starts`). Wartet oder läuft schon ein Lauf der einen oder anderen Art, gleich
  wessen, kommt dieser zurück (200). Abgelehnt wird mit 409 `interpretation_locked`, `authority_not_loaded` (für
  das Modell zählen nur Wikidata und ESCO) oder, mit Modell, `nothing_to_ask`: Kein Fall ist offen, zu dem es
  nicht schon gefragt wurde.
  `GET /api/v1/alignments/run` nennt Schalter, offenen oder letzten Lauf und jede Quelle mit Fassung und Stand; die
  Nummer des Auftrags (`job_id`, auch in der Antwort auf den Start) erfährt nur, wer ihn gestartet hat, und Admins.
  `GET /api/v1/alignments/counts` zählt je System, was fällig (`due`), offen (`open`), ungeprüft (`unreviewed`),
  nicht mehr im Abzug (`target_gone`) und das Modell noch zu fragen (`to_ask`) ist; das liest alle Verknüpfungen und gehört nicht in eine laufende Abfrage.
  `GET /api/v1/alignments/review` listet, was zu entscheiden ist (`system`, weiter mit `after`),
  `GET /api/v1/authority/{system}?q=` sucht Einträge in `wikidata`, `gnd`, `esco` oder `kldb` (höchstens 20;
  in ESCO und KldB nach Wörtern, in Wikidata und GND nach dem ganzen Namen, der Kennung oder, ab drei Zeichen,
  nach dem Anfang eines Namens, die kürzesten zuerst;
  mit `kind` nur eine Art; bei ESCO lassen sich Kompetenzen nur mit `skill` verknüpfen, Berufe nur mit
  `occupation`).
  `GET /api/v1/concepts/{id}/alignments` liest zu einem Konzept oder einem Beruf, wie sie heißen und womit sie
  verknüpft sind (404 `no_concept`),
  `POST /api/v1/alignments/{id}/review` bestätigt, verwirft oder nimmt zurück,
  `POST /api/v1/concepts/{id}/alignments` verknüpft von Hand (201; 200, wenn es die Verknüpfung schon gab),
  `POST /api/v1/concepts/{id}/alignments/close` schließt einen offenen Fall, zu dem kein Eintrag passt (204).
  Bestätigen, Verknüpfen und Schließen nennen auch die gelesene Revision des Konzepts. Abgelehnt wird mit 409
  `stale_revision`, `concept_not_confirmed`, `no_such_target`, `no_open_case`, `proposal_waiting`
  (`details.alignment_id`) oder `exact_match_exists`: `details.alignment_id` ist die Verknüpfung, die schon als
  gleichwertig gilt, `details.concept_id` das Konzept, bei dem sie zu lesen ist, auch wenn sie nach einem
  Zusammenführen sonst verborgen ist.
  In der Oberfläche startet die Redaktion den Lauf auf der Seite „Verknüpfungen prüfen“ (`/verknuepfungen`) und
  entscheidet dort über Vorschläge und offene Fälle; zurücknehmen lässt sich das, bis die Seite verlassen wird,
  nur das Schließen eines Falls nicht, und nicht, was sie über denselben Eintrag schon neu entschieden hat. Danach lässt sich die Verknüpfung eines Konzepts noch auf dessen Seite
  verwerfen oder neu setzen, die eines Berufs nicht: Er hat keine Seite.
  Auf der Seite eines Konzepts (`/konzepte/{id}`, für jedes Konto lesbar)
  verknüpft sie jedes bestätigte Konzept von Hand, auch ohne Vorschlag, und bestätigt, ändert oder verwirft dort,
  was verknüpft oder vorgeschlagen ist, auch die Beziehung einer Verknüpfung allein.
- Baum: `GET /api/v1/documents/{id}/tree` liest die Knoten und Aussagen eines Dokuments, wie der Editor sie
  zeigt (wer das Dokument lesen darf, in einem Snapshot): je Zeile die Felder des Formulars unter dessen
  Schlüsseln, Herkunft, Prüfstand, Revision, `iri` (sobald das Dokument festgeschrieben wurde, sonst `null`;
  in einer Entwurfskopie tragen die übernommenen Zeilen ihre schon, neue erst nach dem Festschreiben) und
  Fundstellen (Seiten, gedruckte Seite, Zitat, Fundart, Wert, Blöcke in Dokumentreihenfolge), je Aussage
  `by_hand` (von Hand angelegt: `DELETE` löscht sie; aus einem Lauf: sie wird verworfen), je Knoten die
  Zahl der Befunde je Schwere an ihm, seinen Fundstellen, seinen Aussagen, deren Fundstellen und den Werten
  beider (nicht an
  seinen Kindern), dazu die Zahl der Knoten und Aussagen je Prüfstand. `editable`: Eigentümer und
  Redaktion/Admin dürfen jetzt bearbeiten, `reviewable`: Redaktion/Admin dürfen den Prüfstand setzen –
  beides nicht, solange ein Job des Dokuments wartet oder läuft, nicht, bevor X4 jedes Arbeitspaket gelesen
  hat (eine Entwurfskopie gilt als gelesen, ein Import nach seinem Lauf `IM`), und nicht, sobald es festgeschrieben ist; `closed` nennt dann den
  Grund für alle Leser (`frozen` vor `job_open` vor `not_extracted`, sonst `null`). Lesen darf den Baum, wer
  das Dokument lesen darf (sonst 404 `no_document`): ein freigegebenes jedes Konto, mit den Aussagen im
  Wortlaut nur bei `wording: full`; ein anderes nur, wer auch den Inhalt des Eintrags lesen darf (sonst 403
  `file_hidden`), denn die Aussagen sind dieser Inhalt in den Worten des Dokuments. In der Oberfläche
  zeigt die Seite „Baum“ des Dokuments (`/dokumente/{id}/baum`, verlinkt von der Dokumentseite) den Baum mit
  Filter nach Prüfstand, daneben die gewählte Zeile mit Feldern und Fundstellen und unter ihr die Seite der
  Quelle mit den genannten Blöcken als „Beleg“; Zeile und Seite stehen in der Adresse (`?zeile=…&seite=…`),
  und wer über eine solche Adresse kommt, findet die Tastatur auf der Zeile – oder den Satz, dass der Baum sie
  nicht mehr hält.
  Ist der Baum offen (`editable`), steht die gewählte Zeile im Formular ihres Bildungsbereichs: Speichern
  sendet nur geänderte Felder mit der gelesenen Revision und liest den Baum neu; hat inzwischen jemand die
  Zeile geändert, übernimmt es dessen Felder und legt die von beiden geänderten zur Wahl vor („Meins
  behalten“ / „Gespeichertes nehmen“); ein Fehler steht am Feld; schließt sich der Baum (Job, festgeschrieben,
  X4) beim Speichern oder beim Neulesen, bleibt der Entwurf zum Abschreiben stehen. Sonst sagt die Seite,
  warum sie nur liest. Ein ungespeicherter Entwurf fragt nach, bevor eine andere Zeile oder eine andere Seite
  der App ihn verdrängt (eine andere Seite der Quelle nicht); der Browser fragt vor dem Schließen. Bei einer
  Aussage im offenen Baum sind die Blöcke der gezeigten Quellenseite Schalter: „Gewählte Blöcke als Fundstelle
  übernehmen“ legt sie als eine Fundstelle in den Entwurf, „Seite N als ‚nicht gefunden‘ übernehmen“ die
  Seite; der Entwurf listet seine Fundstellen mit „Entfernen“, und Speichern sendet sie – alle – nur, wenn
  sie sich geändert haben. Ein gewählter Knoten bietet „Unterknoten anlegen“ und „Aussage anlegen“, der Baum
  „Knoten anlegen“ (oberste Ebene); eine neue Aussage braucht eine Fundstelle; ein offener Entwurf fragt vorher
  nach; angelegt, wird der Baum neu gelesen und die neue Zeile gewählt. „Löschen“ (Knoten, mit Zahl der
  Unterknoten und Aussagen; eine von Hand angelegte Aussage, mit ihren Fundstellen) und „Verwerfen“ (die
  Aussage eines Laufs, die verworfen im Baum bleibt; einer schon verworfenen bietet die Seite es nicht mehr an)
  fragen vorher nach. Die Redaktion setzt in der gewählten Zeile ihren „Prüfstand“ („Vorgeschlagen“,
  „Bestätigt“, „Verworfen“, der gesetzte gedrückt); danach wird der Baum neu gelesen, eine inzwischen
  geänderte Zeile gesagt. „Erneut prüfen“ neben „Knoten anlegen“ startet die Prüfung (X5) und folgt ihr bis
  zum Ende; folgen dürfen ihr Eigentümer und Admins – die übrige Redaktion liest den Baum neu, wenn sie fertig
  ist.
- Blöcke des Dokuments: `GET /api/v1/documents/{id}/blocks?page=N` liest eine Seite der Konvertierung, aus
  der das Dokument gelesen wurde (Blöcke, fortlaufende Tabellen, gedruckte Seite, `pages`) – die Blöcke, die
  seine Fundstellen nennen, auch wenn die Datei des Eintrags seither neu geholt oder anders umgewandelt
  wurde. Lesen darf sie, wer das Dokument lesen darf (sonst 404 `no_document`) und den Inhalt des Eintrags
  (sonst 403 `file_hidden`); die eines freigegebenen Dokuments andere Konten nur bei `wording: full` (sonst
  403 `wording_hidden`) und nur, wenn `THIRD_PARTY_MARKDOWN` nicht `hidden` ist (sonst 403 `file_hidden`);
  hinter der letzten Seite 404 `no_such_page`.
- Bearbeiten: `PATCH /api/v1/nodes/{id}` und `/statements/{id}` (`expected_revision`, `fields` unter
  den Schlüsseln des Formulars, ausgelassene bleiben; eine Aussage auch `anchors`, alle auf einmal:
  Blöcke der Konvertierung, die Seiten folgen aus ihnen, oder nur `page`, eine Seite der
  Konvertierung, wo kein Block sie hält),
  `POST /api/v1/documents/{id}/nodes` (`parent_id`, ans Ende der Geschwister) und
  `POST /api/v1/nodes/{id}/statements` (ans Ende des Knotens, mindestens eine Fundstelle, sonst 422
  `anchor_missing`), `DELETE /api/v1/nodes/{id}` (samt Unterbaum und den Befunden darauf und auf seinen Werten,
  dazu den Prüfungen an ihm und den Verwendungen anderer Knoten an ihm, deren Knoten ihre Revision hochzählen;
  Regeln und Prüfungen, die ihn oder eine Aussage darin nennen, verlieren die Verknüpfung, zählen ihre Revision
  hoch und sind wieder vorgeschlagen, eine verworfene bleibt verworfen; die Antwort zählt, was ging: `nodes`,
  `statements`, `assessments` samt ihren Teilen, `links` an dem, was bleibt) und
  `DELETE /api/v1/statements/{id}` (je `?expected_revision=`; die Aussage eines Laufs wird verworfen und bleibt,
  damit keine Reparatur sie neu vorschlägt, eine von Hand geschriebene gelöscht, mit den Verknüpfungen
  auf sie wie beim Knoten; die Antwort nennt
  `outcome` – `rejected` oder `deleted` – und die Revision danach, `null` nach dem Löschen) – durch
  Eigentümer und Redaktion/Admin. Eine Änderung macht die Zeile zum Vorschlag der Redaktion
  (`orig_human`, `rev_proposed`, Revision +1), ein neuer Titel oder Wortlaut lässt die Fundstellen mit Blöcken für
  X5 wieder ungeprüft, eine Änderung ohne geänderten Wert lässt die Zeile stehen; die Antwort ist die
  Zeile wie im Baum. Abgewiesen: 409 `stale_revision` (mit `details.current`, der Zeile, wie sie
  steht), `job_open` (solange ein Job des Dokuments wartet oder läuft; die Job-ID für Eigentümer und
  Admins), `not_extracted` (X4 hat noch nicht jedes Arbeitspaket gelesen: erst fortsetzen; ein Import: noch kein `IM`), `frozen`,
  `no_form`; 422 `invalid_field` (`details.field`, `details.problem`); 403 `file_hidden`, sobald der
  Inhalt des Eintrags nicht mehr der des Eigentümers ist – vor jeder anderen Prüfung, sodass auch eine
  veraltete Revision keine Zeile mehr zeigt (ebenso `GET …/findings`, deren Befunde Wortlaut und Titel
  nennen). Jede
  Änderung steht im Audit (`node.edit`, `node.add`, `node.drop`, `statement.edit`, `statement.add`,
  `statement.reject`, `statement.delete`).
- Werte: `PUT /api/v1/nodes/{id}/values` und `/statements/{id}/values` (`expected_revision` des Trägers,
  `level_assignments`, `time_spans`, `workloads` – jede Art genannt, je höchstens 20, ein Umfang mit
  `periods`) setzt Niveau, Zeitraum und Umfang eines Trägers als Ganzes; eine Aussage trägt nur Niveaus.
  Ein Wert mit `id` bleibt diese Zeile, ein ausgelassener geht, ein neuer oder geänderter ist ein Vorschlag
  der Redaktion; die Revision des Trägers zählt eins hoch, seine Herkunft bleibt. Die Antwort ist der
  Träger wie im Baum (dort je Knoten und Aussage `values`). Abgewiesen wie beim Bearbeiten (404, 403
  `file_hidden`, 409 `stale_revision` mit dem Träger, `job_open`, `frozen`, `not_extracted`), 422
  `invalid_field` mit dem Pfad des Felds (`workloads[1].unit`) und `problem` – `not_held`, `not_offered`
  (auch ein seither stillgelegter Begriff, außer er steht schon so am behaltenen Wert; ein Niveau, das der
  Träger nach `rules` nie trägt; ein Bereichsende aus einem anderen Niveausystem), `out_of_order`,
  `unknown_value`, `refused` (die Datenbank weist den Wert ab). Audit `node.values`, `statement.values` mit
  den Anzahlen, ohne Inhalte.
- Spezifikationen und Geltung: `GET /api/v1/documents/{id}/specifications` nennt, wer den Inhalt des
  Dokuments lesen darf (sonst 404 `no_document`, 403 `file_hidden`), die Spezifikationen nach Schlüssel mit
  Art (`spec_kind`, dazu die Klasse des Kerns als `type`), Titel, Fach (`field_text`), Revision, Varianten
  (nur lesbar), eigenen Werten (`values`) und Geltungskontexten (`contexts`: Bildungsbereich, Formalität,
  Einrichtung und Zielgruppe im Wortlaut, je mit eigenen `level_assignments` und `time_spans`), dazu
  `editable` und `closed` wie der Baum. `PATCH /api/v1/specifications/{id}` (`expected_revision`, `title`,
  `field_text`; ein leeres Fach leert es) setzt Titel und Fach; Art und Schlüssel – aus ihm ist die IRI
  gemacht – bleiben. `PUT /api/v1/specifications/{id}/values` setzt Niveau, Zeitraum, Umfang und die
  Geltungskontexte (`contexts`, je höchstens 20, ein Kontext mit `id` bleibt, ein ausgelassener geht mit
  seinen Werten) als Ganzes auf der Revision der Spezifikation; ein Fehler nennt den Pfad im Satz
  (`contexts[0].sector`, `contexts[0].level_assignments[1].level`). Weist die Datenbank einen Wert in einem
  Kontext ab (`refused`), nennt der Fehler den Kontext: `contexts[0].level_assignments`,
  `contexts[0].time_spans` oder `contexts[0]` – die Art ohne die Stelle des Werts. Abgewiesen wie die Werte, 404
  `no_specification`; Audit `specification.edit` mit den Feldnamen, `specification.values` mit den Anzahlen
  (`contexts`), ohne Inhalte. Der Kern-Graph nennt jeden Kontext an seiner Spezifikation
  (`cur:applicability`); eine Spezifikation ohne Kontexte nennt, was X1 las (Bereich, Formalität, Zeit und
  Niveau im Wortlaut), als einen Kontext. Einrichtung und Zielgruppe im Wortlaut haben im Kern noch keine
  Eigenschaft und bleiben in der Datenbank.
  Ebenso weist `PATCH /statements/{id}` eine neue Art (`statement_kind`) ab, die ein Niveau der Aussage
  nicht zulässt (eine Note außer am Standard): 422 `invalid_field` am Pfad des Niveaus
  (`level_assignments[1].level`, `not_offered`).
- Regeln: `GET /api/v1/documents/{id}/rules` nennt, wer den Inhalt des Dokuments lesen darf (sonst 404
  `no_document`, 403 `file_hidden`), die Regeln in der Reihenfolge des Dokuments – je Rahmenteil der Art
  `rules`, wie X3 ihn las oder die Redaktion ihn anlegte: Art (`kind`: `selection`, `prerequisite`,
  `completion`, `recognition`, `progression`), Wortlaut, geparste Werte (`min_count`, `max_count`,
  `min_amount`, `max_amount`, `amount_unit`, `requirement_kind`, `max_share`), Optionen im Wortlaut
  (`option_texts`), Verweise (`applies_to`, `options`, `requires`, je mit `kind` und `label`), Herkunft,
  Prüfstand, Revision, `by_hand` und Fundstellen –, dazu, worauf eine Regel verweisen kann (`targets`:
  Spezifikationen, Varianten, Knoten von oben), die Einheiten und Arten der Voraussetzung zur Wahl,
  `editable` und `closed` wie der Baum. `PATCH /api/v1/rules/{id}` (`expected_revision`, die Felder;
  ein Verweisfeld nennt alle seine Ziele, je höchstens 50) macht die Regel zum Vorschlag der Redaktion;
  Optionen trägt nur eine Auswahl-, verlangte Ziele nur eine Voraussetzungsregel (422 `not_held`), ein Ziel ist
  ein Knoten, eine nicht verworfene Aussage, eine Spezifikation oder Variante des Dokuments
  (`unknown_value`), Einheit und Art der Voraussetzung ein aktiver Begriff ihrer Liste (`not_offered`).
  `POST /api/v1/documents/{id}/rules` (`kind`, `verbatim`, `anchors` wie bei einer Aussage, sonst 422
  `anchor_missing`) legt eine Regel hinter den Rahmenteilen an, `DELETE /api/v1/rules/{id}?expected_revision=`
  verwirft die eines Laufs und löscht eine von Hand angelegte. Abgewiesen wie beim Bearbeiten (404
  `no_rule`, 403 `file_hidden`, 409 `stale_revision` mit der Regel, `job_open`, `frozen`, `not_extracted`);
  Audit `rule.edit` mit den Feldnamen, `rule.add`, `rule.reject`, `rule.delete`, ohne Wortlaut. Der
  Kern-Graph nennt jede nicht verworfene Regel als `cur:Rule` ihrer Art mit Wortlaut, Fundstelle, Werten
  und Verweisen, Optionen ohne Verweis als `cur:parsedExpression`; eine Auswahlregel mit weniger als zwei
  verknüpften Optionen bleibt `cur:Rule` ohne Art, bis die Redaktion zwei verknüpft hat. Ein zweites
  Verwerfen ändert nichts und steht nicht im Audit; `null` für ein Verweisfeld oder `option_texts` leert es.
  Festgeschrieben heißt eine Regel `<dokument>/rule-<n>`; eine kopierte Regel, die erst nachträglich benannt
  wird, heißt in jeder Revision gleich.
- Prüfungen: `GET /api/v1/documents/{id}/assessments` nennt, wer den Inhalt des Dokuments lesen darf (sonst
  404 `no_document`, 403 `file_hidden`), die Prüfungen des Dokuments – jeder Teil nach der Prüfung, deren Teil
  er ist – mit Elternteil (`parent_kind`: `assessment`, `specification` oder `node`, und `parent_id`), Art
  (`assessment_kind`, `cv:AssessmentKinds`), Name (`label`), Dauer in Minuten, Gewicht in Prozent, benotet
  (`graded`), IRI (beim Festschreiben vergeben: `<dokument>/assessment-<n>`, gezählt über die Revisionen),
  Herkunft, Prüfstand, Revision, was sie prüft (`targets`: Knoten und Aussagen des Dokuments) und den
  Niveaus an ihr (`values`); dazu `choices` (Spezifikationen und Knoten, an denen eine Prüfung hängen oder
  die sie prüfen kann) und `editable`, `closed` wie der Baum. `POST /api/v1/documents/{id}/assessments`
  (`parent_id`, `assessment_kind`, optional `label`, `duration_minutes`, `weight_percent` 0–100, `graded`,
  `targets`) legt eine Prüfung nach den Teilen ihres Elternteils an, als Vorschlag der Redaktion (201).
  `PATCH /api/v1/assessments/{id}` (`expected_revision`, die zu setzenden Felder; `targets` ersetzt alle)
  setzt sie auf ihrer Revision, ein neuer Elternteil nimmt sie ans Ende seiner Teile; `DELETE
  /api/v1/assessments/{id}?expected_revision=` nimmt sie mit ihren Teilen, deren Niveaus und den Befunden
  daran weg (Antwort: Zahl der Prüfungen). `PUT /api/v1/assessments/{id}/values` setzt die Niveaus an ihr
  wie an einem Knoten – eine Note ist hier erlaubt, Zeit und Umfang trägt sie nicht (`not_held`). Abgewiesen
  wie beim Bearbeiten, 404 `no_assessment`, 422 `invalid_field` am Feld: `not_offered` (eine Art, die die
  Liste nicht aktiv führt; ein Elternteil oder Prüfziel, das kein Teil des Dokuments ist, oder ein doppeltes),
  `cycle` (ein Elternteil unter den eigenen Teilen), `too_long`. Audit `assessment.add`, `assessment.edit`
  (Feldnamen), `assessment.drop`, `assessment.values` mit Anzahlen, ohne Inhalte. Der Kern-Graph nennt jede
  als `cur:Assessment` mit `cur:partOf`, `cur:assessmentKind`, `cur:assesses` und ihren Niveaus; X5 meldet
  Teile, deren Gewichte zusammen über 100 % liegen. Den Prüfstand einer Prüfung und ihrer Niveaus setzt die
  Redaktion (`review`); eine verworfene geht mit ihren Teilen und deren Niveaus nicht in den Graphen. In der Oberfläche stehen sie auf der Dokumentseite unter „Prüfungen“,
  jeder Teil unter seiner Prüfung; Eigentümer und Redaktion legen dort an, bearbeiten, legen Teile an,
  entfernen (nach Rückfrage) und setzen die Niveaus einer Prüfung, solange das Dokument offen ist; die
  Redaktion setzt dort den Prüfstand jeder Prüfung und ihrer Niveaus.
- Verwendungen: Der Baum (`GET /api/v1/documents/{id}/tree`) nennt an jedem Knoten seine Verwendungen
  (`placements`, in ihrer Reihenfolge) – Spezifikation (`specification_id`) und/oder Variante (`variant_id`)
  des Dokuments, Stelle (`in_node_id`, ein Knoten des Dokuments), Verbindlichkeit (`obligation`,
  `cv:Obligations`), Notengewicht (`grade_weight`), IRI (beim Festschreiben: `<dokument>/placement-<n>`,
  gezählt über die Revisionen), Herkunft, Prüfstand, Revision und Zeit und Umfang (`values`) –, dazu die
  Spezifikationen des Dokuments mit ihren Varianten (`specifications`). `PUT
  /api/v1/nodes/{id}/placements` (`expected_revision` des Knotens, `placements`: die ganze Liste, höchstens
  50; ein Eintrag mit `id` behält die Verwendung, eine weggelassene geht mit ihren Werten und Befunden)
  setzt sie, nur durch Eigentümer und Redaktion; eine neue oder geänderte ist ein Vorschlag der Redaktion.
  Eine Verwendung nur in einer Variante zählt `HsSemesterLoadShape` nicht mit: Nenne die Spezifikation dazu.
  Antwort: der Knoten wie im Baum; 409 `stale_revision` mit dem Knoten, wie er steht. `PUT
  /api/v1/placements/{id}/values` setzt Zeiträume (etwa das Fachsemester) und Umfänge (etwa ECTS) einer
  Verwendung auf ihrer Revision wie an einem Knoten; Niveaus trägt sie nicht (`not_held`), ihr Prüfstand
  und der ihrer Werte geht wie der eines Werts (`review`); eine verworfene geht nicht in den Graphen. Beides zählt die Revision der Verwendung und die ihres Knotens hoch; die
  Antwort nennt sie (`node_revision`), damit das nächste Setzen der Verwendungen nicht veraltet ist. Abgewiesen wie beim
  Bearbeiten, 404 `no_node` bzw. `no_placement`, 422 `invalid_field` am Pfad (`placements[1].variant_id`):
  `required` (weder Spezifikation noch Variante), `not_offered` (eine Zeile, die nicht zum Dokument gehört,
  eine Variante einer anderen Spezifikation, der Knoten selbst als Stelle, eine Verbindlichkeit, die die
  Liste nicht aktiv führt), `unknown_value` (eine `id`, die keine Verwendung des Knotens ist). Audit
  `node.placements` und `placement.values` mit Anzahlen, ohne Inhalte. Der Kern-Graph nennt jede als
  `cur:Placement` mit `cur:placedUnit`, `cur:inSpecification`, `cur:forVariant`, `cur:inNode`,
  `cur:obligation`, `cur:gradeWeight`, `cur:timeSpan` und `cur:workload`; X5 warnt, wo die verbindlichen
  Verwendungen eines Fachsemesters zusammen über 40 ECTS-Leistungspunkte tragen (`HsSemesterLoadShape`).
  `cur:appliesTo` am Knoten bleibt daneben bestehen. Eine Verwendung über Dokumente hinweg gibt es noch
  nicht. In der Oberfläche stehen sie im Baum am gewählten Knoten unter „Verwendungen“, die Zeit und der
  Umfang jeder Verwendung darunter; die Redaktion setzt dort den Prüfstand jeder Verwendung und ihrer Werte.
- Prüfstand: `POST /api/v1/documents/{id}/review` (`status`: `proposed`, `confirmed` oder
  `rejected`; `items`: je `kind` – `node`, `statement`, `assessment`, `placement` oder ein Wert:
  `level_assignment`, `time_span`, `workload`, `applicability_context` –, `id` und gelesene `revision`, 1 bis
  2.000) setzt den Prüfstand vieler Zeilen auf einmal, nur durch Redaktion/Admin (sonst 403
  `not_editor`): alles oder nichts – steht eine Zeile anders oder nicht mehr da, 409 `stale_revision`
  mit `details.stale` (je Zeile `current`, die Revision jetzt oder `null`). Die Herkunft bleibt, die
  Revision zählt eins hoch, eine Zeile mit diesem Prüfstand bleibt, wie sie ist; die Antwort nennt die
  Revisionen danach (`revisions`) und jeden Knoten, dessen Revision sie als Träger hochzählte (`nodes`). Ändert sich der Prüfstand eines Werts, zählt auch die Revision seines Trägers eins hoch
  (je Träger einmal, ein Zeitraum über seinen Umfang, ein Geltungskontext und seine Werte über ihre
  Spezifikation, ein Niveau einer Prüfung über die Prüfung); die einer Verwendung und ihrer Werte auch die ihres
  Knotens: Ein `PUT …/values` auf einer zuvor gelesenen Ansicht
  endet dann mit 409 `stale_revision`, statt die Entscheidung der Redaktion still zu überschreiben. Eine Aussage zu oder von „verworfen“ ändert, was der Lehrplan sagt (Export und X5
  lassen verworfene aus) und schuldet X5 eine Prüfung; ein Knoten verworfen bleibt in beiden. Ein verworfener
  Wert geht weder in den Graphen, den X5 prüft, noch in den Kern-Export – ein verworfener Umfang mit seinen
  Zeiträumen, eine verworfene Aussage mit all ihren Werten –; die Werte eines verworfenen Knotens folgen
  ihrem eigenen Prüfstand. Wie beim
  Bearbeiten nicht neben einem offenen Job, nicht vor X4 und nicht festgeschrieben; Audit `review.set`.
  Spezifikationen und Regeln haben hier keinen Prüfstand: Eine Regel eines Laufs verwirft
  `DELETE /api/v1/rules/{id}`.
- Erneut prüfen: `POST /api/v1/documents/{id}/check` startet den Job `extract.check` (X5 erneut, ohne
  Modell) – durch Eigentümer und Redaktion/Admin, sobald X5 das Dokument einmal geprüft hat (sonst 409
  `not_checked`: die Extraktion fortsetzen) – ein Import nach `IM`, auch wenn sein X5 scheiterte – eine Entwurfskopie sofort, sie bringt keine Läufe ihrer
  Vorlage mit –, nicht, sobald es festgeschrieben ist (409 `frozen`), und wie Extraktion und Reparatur nur,
  wer den Inhalt des Eintrags lesen darf (403 `file_hidden`). Kein Modelljob: weder Budget noch
  Startgrenzen lassen ihn zu. Er läuft in der Spur des Eigentümers wie jeder Job des Dokuments: folgen (`GET
  /api/v1/jobs/{id}`) und abbrechen dürfen Eigentümer und Admins, wer ihn startete, sieht ihn in der Antwort
  (202). Er teilt den Schlüssel der Extraktion; wartet oder läuft ein Job des Dokuments, kommt dieser zurück
  (200), wo der Aufrufer ihm folgen darf (Eigentümer, Admin), sonst 409 `job_open`. Audit `check.start`.
  Geschuldet ist die Prüfung, sobald eine Reparatur oder eine Bearbeitung (`document.edited_at`) nach dem
  Start des letzten fertigen X5 begann, und einem Entwurf, dessen letztes X5 einen älteren Kern-Graphen
  prüfte, als die API jetzt baut (oder keine Version nennt, Migration 0036).
- Werk: `PATCH /api/v1/documents/{id}/work` setzt das Werk des Dokuments – ein vorhandenes (`work_id`) oder
  ein neues (`title`, `region` wie `DE-NW`, `short_title` als Slug wie `lp-physik`) –, nur durch
  Redaktion/Admin (sonst 403 `not_editor`); 404 `no_work` für ein Werk, das es nicht gibt. Ein anderes Werk
  schuldet wie jede Bearbeitung eine neue X5-Prüfung. Metadaten: `PATCH /api/v1/documents/{id}` setzt
  `issuer`, `edition` und `title` (ausgelassene bleiben, `null` oder leerer Text leert), `regions`, die Länder,
  in denen der Bestand das Dokument zählt (`null` oder leer: das Land des Werks; auch unter einer IRI zu ändern,
  ein festgeschriebenes über seine Entwurfskopie), und `supersedes`, die
  Ausgabe, die das Dokument ersetzt (`cur:supersedes`, die ID eines Dokuments oder `null`):
  festgeschrieben, desselben Werks, unter einer anderen IRI, für den Aufrufer
  lesbar und ohne Kreis über die Revisionen, sonst 422 `invalid_field` (`details.field` `supersedes`,
  auch für ein Dokument, das er nicht sieht); die Antwort nennt sie als `supersedes` (`id`, `iri`,
  `edition`; ein Wechsel des Werks über `PATCH …/work` lässt sie fallen) jedem, der das Dokument lesen darf,
  auch wo er die ersetzte Ausgabe selbst nicht sieht – der Kern-Graph nennt ihre IRI ohnehin –, der
  Kern-Graph mit ihrer IRI, eine Entwurfskopie übernimmt sie –
  durch Eigentümer und Redaktion/Admin, 422 `invalid_field` wie beim Bearbeiten; eine Änderung
  schuldet X5 eine Prüfung; erst wenn X4 fertig ist, wie jede Bearbeitung des Baums (409 `not_extracted`;
  vor X1 überschriebe eine Extraktion sie mit dem, was X1 liest), ein neues Werk mit speicherbarem Titel und
  einem Land des Regionenvokabulars (422 `invalid_field`). Beide nicht neben einem offenen Job und nicht
  festgeschrieben; hat das Dokument schon seine IRI (festgeschrieben oder Entwurfskopie), bleiben Werk,
  Herausgeber und Ausgabe, aus denen sie besteht (409 `named`). Audit `document.work` bzw. `document.edit`;
  die Antwort ist das Dokument. Wer mitschickt, was er vor sich hatte (`instead_of`: beim Werk dessen ID oder
  `null`, bei den Metadaten ein Objekt mit `issuer`, `edition`, `title`, `regions` – diese in beliebiger
  Folge – und `supersedes`, der ID oder `null`), überschreibt nichts, was inzwischen jemand anders gesetzt hat: 409 `work_changed` (`details.work`, das Werk, das jetzt dort steht) bzw.
  `metadata_changed` (`details.now`); ein wiederholter Aufruf legt so kein zweites Werk an. Ein neues Werk mit
  Land und Kurztitel eines vorhandenen wird abgewiesen (409 `work_exists`), weil sich nur eines der beiden
  festschreiben ließe; `details.work` nennt das vorhandene – das mit IRI, sonst das älteste –, es fehlt, wo nur
  Dokumente es kennen, von denen der Aufrufer nichts erfährt. Das Werk, das ein Dokument dabei verlässt, geht mit
  ihm, wenn es keine IRI und kein anderes Dokument hat (im Audit `deleted`): So lässt sich ein Tippfehler im Titel
  berichtigen, indem man das Werk unter demselben Land und Kurztitel neu anlegt.
- Festschreiben: `POST /api/v1/documents/{id}/freeze` (`accept_violations`, Standard `false`; `checked_run`, freiwillig), nur
  Redaktion/Admin. Abgewiesen, der Reihe nach: festgeschrieben (409 `frozen`), offener Job (`job_open`), X4
  nicht fertig, keine Entwurfskopie und kein Import nach `IM` (`not_extracted`), es fehlt Werk, dessen Land oder Kurztitel,
  Herausgeber oder Ausgabe, oder diese tragen keinen lateinischen Buchstaben und keine Ziffer, aus denen die
  IRI würde (`incomplete`, `details.missing`), keine `IRI_BASE` (`no_iri_base`), `checked_run` nennt eine
  andere als die jetzt letzte fertige Prüfung (`changed_since`, `details.checked_run`: jemand hat seit der
  Anzeige neu geprüft), X5 lief nie (eine Kopie: vor ihrem Prüfjob), schuldet eine Prüfung oder eine
  Fundstelle ist ungeprüft (`check_owed`, `details.unchecked`; Fundstellen verworfener Aussagen zählen nicht),
  Verstöße unter den Befunden ohne
  `accept_violations` (`has_violations`, `details.violations`). Dann bekommen Werk
  (`…/work/<land>/<kurztitel>`), Dokument (`…/doc/<land des Werks>/<herausgeber>/<kurztitel des
  Werks>/<fassung>`), Spezifikationen und Varianten (`<dokument>/spec/<schlüssel>`,
  `…/variant/<schlüssel>`; ein Schlüssel nennt in jeder Revision, was er zuerst nannte), Knoten (Pfad
  ihrer Codes; ein Code wie „S 1“ zählt weiter, `s-<n>` gehört den
  Aussagen) und Aussagen (`<knoten>/s-<n>`, jede Nummer einmal, auch unter einem Knoten, der in einer Kopie
  neu am selben Pfad entstand) ihre IRIs; eine IRI, die ein anderes Werk oder Dokument hält – auch eines,
  das im selben Augenblick festgeschrieben wird –, weist ab (`iri_taken`, `details.iri`). Danach weist die
  Datenbank jede Änderung an den Zeilen des Dokuments ab, nur der Rechtestatus bleibt änderbar. Audit
  `document.freeze` mit Revision und angenommenen Verstößen; die Antwort ist das Dokument.
- Entwurfskopie: `POST /api/v1/documents/{id}/draft-copy` (nur Redaktion/Admin, 201 mit der Kopie)
  öffnet die nächste Revision eines festgeschriebenen Dokuments unter derselben IRI: alle Zeilen mit
  ihren IRIs, Herkunft, Prüfstand und Revisionen, ohne Läufe und Befunde – X5 schuldet ihr eine
  Prüfung (`POST …/check`). Bearbeiten und Festschreiben wie beim ersten Mal; die vorige Revision bleibt
  lesbar. Abgewiesen: kein festgeschriebenes Dokument (409 `not_frozen`), eine spätere Revision ist
  festgeschrieben (`not_latest`), ein Entwurf der IRI ist offen (`draft_open`, `details.document_id`),
  eine Zeile passt nicht mehr zum heutigen Vokabular, etwa ein Knotentyp, den eine spätere Ladung unter
  seiner Funktion herausnahm (`vocabulary_changed`, `details.check`: die Prüfung, an der sie scheitert).
  Audit `document.copy`.
  In der Oberfläche nennt die Dokumentseite unter „Werk und Ausgabe“ Herausgeber, Ausgabe, Werk, IRI,
  Revision und die ersetzte Ausgabe; bis zum Festschreiben ändern Eigentümer und Redaktion dort Titel, Herausgeber und Ausgabe (mit IRI
  nur noch den Titel) sowie die ersetzte Ausgabe – zur Wahl stehen die festgeschriebenen Ausgaben des
  Werks, die sie lesen dürfen (`GET …/documents?work_id=…`), je IRI die neueste Revision –, und die
  Redaktion setzt das Werk oder ändert es – ein bekanntes aus den
  Dokumenten, die sie sieht, oder ein neues mit Titel, Land und Kurztitel.
  Festgeschrieben wird, was gespeichert ist; ein ungespeicherter Eintrag geht verloren.
  „Festschreiben“ (Redaktion) fragt vorher, mit den Folgen; nennen die Befunde Verstöße, fragt es noch einmal
  mit ihrer Zahl. Was der IRI fehlt, nennt es einzeln, eine ausstehende Prüfung mit dem Weg zum Baum.
  Festgeschrieben steht oben, wann und als welche Revision, dazu für die Redaktion „Als Entwurf kopieren“, das
  die Seite der Kopie öffnet; eine Entwurfskopie nennt ihre Vorlage. Extraktion und Reparatur bietet die Seite
  dort nicht mehr an. Unter „Herkunft“ nennt die Seite Herkunft, Rechte, Lizenz und Quelltyp des Eintrags und wie
  seine Datei geholt wurde; unter „Werk und Ausgabe“ die übrigen Revisionen derselben IRI. Ein Befund an einem
  Knoten oder einer Aussage führt in den Baum zu dieser Zeile.
- Fach, Jahrgänge, Stufe, Schulform: Danach zählt die Landkarte einen Lehrplan. Regeln leiten sie ohne Modell je
  Spezifikation ab, jede Angabe für sich, in dieser Reihenfolge: von Hand, ein bestätigter Wert der zweiten
  Schicht, der Wortlaut der Spezifikation, das Register. Was im Zweifel steht, bleibt leer. Geschrieben werden
  sie beim Festschreiben. Greift eine Regel fehl, setzt `PUT
  /api/v1/documents/{id}/facets/{specification_id}` (nur Redaktion/Admin, sonst 403 `not_editor`; Entwurf wie
  festgeschriebenes Dokument) die Angabe von Hand: `subject`, `grades` (`grade_from`, `grade_to`), `stages`,
  `school_forms`. Was der Körper nennt, gilt von Hand, `"none"` bei Fach und Jahrgängen (bei den Listen `[]`)
  heißt: von Hand keins, `null` geht an die Regel zurück, der Rest bleibt. Das Fach kann feiner sein als die
  Zeile der Landkarte (`politik` steht bei `politik-wirtschaft`). Die Stufe folgt den Jahrgängen, auch denen
  von Hand; wo keine bekannt sind, sagen sie die Wörter („Sekundarstufe I“, „gymnasiale Oberstufe“) oder die
  Grundschule als einzige Schulform. `revision` ist die gelesene, `null`, wo es noch keine Zeile gibt; sonst 409 `stale_revision` mit
  dem heutigen Stand. Die Antwort sagt, was heute gilt; die Landkarte zählt, was gespeichert ist, und bei
  einem festgeschriebenen Dokument geht beides nach einem neuen Register oder einem neuen Regelstand
  auseinander, bis die Zeile neu geschrieben ist. Ein Wert, den unsere Listen nicht kennen, ist 422
  `invalid_field`. Eine Prüfung wird dadurch nicht fällig, eine Entwurfskopie nimmt Angaben von Hand mit; was
  danach am festgeschriebenen Dokument gesetzt oder an die Regel zurückgegeben wird, gilt auch in ihr und
  in deren Kopie, solange sie nicht freigegeben sind (auch festgeschrieben), wenn sie es nicht selbst von Hand
  anders sagen. Je Angabe sagt die Antwort, worauf sie steht (`…_basis`), und `disagrees` nennt, wo sich die Quellen
  widersprechen. Audit `facet.set` mit den Namen der Angaben, nie ihren Werten. `GET
  /api/v1/documents/{id}/facets` nennt sie jedem, der das Dokument lesen darf: bei einem festgeschriebenen, was
  die Landkarte zählt, bei einem Entwurf, was das Festschreiben schriebe; `disagrees` nur, wer es bearbeitet.
- Bestand: `GET /api/v1/coverage` sagt jedem Konto dasselbe: wie viele freigegebene Lehrpläne eines Bereichs
  hier liegen (`sector`, Standard `school`), in der Schule je Fach und Land, sonst je Land. Je Zelle nennt sie
  `here`, `older` (Ausgaben, die eine freigegebene neue abgelöst hat; sie zählen erst mit `superseded=true` in
  `here` mit) und `register`: `known`, wo das Register dort eine Adresse kennt, sonst `none`, nie eine Zahl.
  Eine Zelle, die fehlt, heißt: Hier liegt nichts, nicht: Es gibt nichts. Von einer Ausgabe zählt ihre höchste
  freigegebene Revision; ein Lehrplan für zwei Länder steht in beiden Zellen und zählt in der Zeile einmal.
  `stage` und `school_form` filtern (`none`: nicht bekannt), `without_stage` und `without_school_form` sagen, wie
  viele deshalb fehlen, weil niemand die Angabe kennt, `without_subject`, bei wie vielen das Fach ganz
  oder für einen Lehrplan darin fehlt. `not_counted`
  sind Dokumente des Bereichs, für die noch nichts geschrieben ist, `older_rules` solche nach einem früheren
  Regelstand (beides behebt `python -m app.db.map_rules`). Hinter einer Zahl steht `GET
  /api/v1/documents/page?mapped=true` mit `sector`, `region`, `subject` und denselben Filtern: dieselbe
  Bedingung, also gleich viele. Hinter `known` steht `GET /api/v1/coverage/register` mit denselben Filtern, jede
  Adresse einmal (`limit`, `offset`): nur Einträge ohne Konto, nie den Upload eines anderen, auch nicht für die
  Redaktion. Ein Eintrag der Länderrecherche hat sein Fach aus dem Titel, sonst steht er unter `none`.
- Freigeben: `PUT /api/v1/documents/{id}/publication` (`{"audience": "accounts"}`), nur Redaktion/Admin (sonst
  403 `not_editor`), gibt ein festgeschriebenes Dokument für alle Konten zum Lesen frei; `DELETE
  /api/v1/documents/{id}/publication` (204) nimmt die Freigabe zurück, ab der nächsten Antwort: jede Redaktion
  und, auch ohne diese Rolle, das Konto, dem der Eintrag gehört, wer immer das Dokument angelegt hat. Beide
  lassen sich wiederholen und ändern dann nichts. Abgewiesen mit 409: ein Entwurf (`not_frozen`), ein Import aus
  MEM-Schule (`mem_not_published`) und ein Dokument aus dem Eintrag eines anderen Kontos (`private_entry`) – das
  gibt nur frei, wem der Eintrag gehört, mit Redaktionsrolle. Nennt die Anfrage in `rights_status` den
  Rechtestatus, den die Redaktion vor sich hatte, und hat die Quelle inzwischen einen anderen, antwortet 409
  `rights_changed`. Eine spätere Revision ist nicht von selbst freigegeben, die frühere bleibt es, bis jemand
  sie zurücknimmt. In jeder Antwort zum Dokument nennt `published_at`, seit wann es freigegeben ist, und
  `may_withdraw`, ob der Aufrufer das zurücknehmen darf. Was andere vom Wortlaut lesen, folgt dem Rechtestatus
  der Quelle, auch wenn er sich danach ändert; wer was liest, steht als Tabelle in
  `docs/uebergabe/konfiguration.md`, „Wer was liest“, dazu die Reihenfolge beim Update (erst die API, dann das
  Web-Image). Audit `document.publish` und `document.withdraw` mit `audience` und dem Rechtestatus in dem Augenblick.
- Lehrpläne und Werke: `GET /api/v1/documents/page` nennt jedem Konto die Dokumente, die es lesen darf (eigene und
  freigegebene, der Redaktion alle), die neuesten zuerst: `q` (in Titel, Herausgeber und Titel des Werks, ohne
  Platzhalter, höchstens 200 Zeichen; weiche Trennstriche, geschützte Leerzeichen und zerlegte Umlaute im Titel
  stören nicht), `region` (wie `DE-NW`: ein Land des Dokuments oder, wo es keines nennt, das seines Werks), `sector`,
  `published`, `limit` (höchstens 200, Standard 50) und `offset`; `total` zählt nur, was der Aufrufer lesen darf.
  Jedes Dokument, hier wie einzeln, sagt, ob ein anderes seinen Platz hat, und zwar allein nach dem, was
  freigegeben ist: `superseded` (eine andere Ausgabe ersetzt es), `newer_revision` (die letzte freigegebene
  Revision seiner IRI, wenn sie später ist) und `current` (`id`, `iri`, `edition`, `revision`), das Dokument, das
  jetzt gilt, auch über mehrere Ausgaben hinweg; die Suche nennt die ersten beiden ebenso.
  Mit `mapped=true` ist es die Liste hinter einer Zelle des Bestands: `subject`, `stage`, `school_form`, `superseded` filtern wie dort (ohne `mapped` 422 `invalid_field`).
  `GET /api/v1/works` (`q` im Titel, `limit` höchstens 50) nennt die Werke dieser Dokumente nach Titel, der
  Redaktion alle, auch ohne Dokument; `truncated` sagt, dass es mehr gibt.
- Suche im Wortlaut: `POST /api/v1/search` (`q` höchstens 200 Zeichen; `sector`, `region`, `subject` (auch mit den
  Fächern, die im Bestand in seiner Zeile stehen), `stage`,
  `mine`, `limit` höchstens 50, Standard 20, `offset`) findet für jedes Konto die Abschnitte der freigegebenen und
  der eigenen Dokumente, in denen alle Wörter stehen: im Wortlaut, wo die Rechte ihn zeigen lassen
  (`wording_searched`), sonst nur in den Titeln der Abschnitte. Je Dokument kommen die Zahl der Abschnitte und die
  ersten drei mit Ausschnitt, als Textstücke mit `hit`, nie als HTML. `searched_whole`, `searched_titles`,
  `not_searchable` und `drafts_left_out` sagen, was durchsucht wurde: von den eigenen Entwürfen die zehn zuletzt
  geänderten, zusammen bis zu 3 MB Text. Ein Wort gilt mit seinem Wortstamm („Schüler“ findet auch „Schule“), das letzte ab drei Zeichen auch
  als Wortanfang; in zusammengesetzten Wörtern wird nicht gesucht. 422 `only_stop_words`, wenn kein Wort bleibt,
  nach dem sich suchen lässt; 429 `too_many_searches` nach 30 Suchen in der Minute;
  503 `search_too_long`, wenn eine Suche länger als 10 s braucht. Die Suchwörter stehen im Körper der
  Anfrage, in keiner Adresse, keinem Log der App und keinem Audit. Eine Ausnahme: Folgt jemand nach einer Suche ohne
  Treffer dem Link, der dieselben Wörter unter „Lehrpläne“ sucht, stehen sie wie bei der Suche dort in der Adresse,
  also im Verlauf des Browsers und im Zugriffslog des Webservers.
- Freigabe in Reihe: `GET /api/v1/documents/settling` (nur Redaktion/Admin, sonst 403 `not_editor`) nennt
  die einmal geprüften Entwürfe und die festgeschriebenen Dokumente ohne Freigabe, die neuesten zuerst, ohne
  Importe aus MEM-Schule und ohne Dokumente aus Einträgen anderer Konten; `region` (wie bei den Lehrplänen
  auch das Land des Werks), `sector`, `state`,
  `limit` (höchstens 200, Standard 50), `offset`, und `total` zählt, was dazu passt.
  `counts` zählt je Stand, was zu `region` und `sector` passt, gleich welcher `state` gefragt ist, und ist
  `null` mit `document` oder `proposals=false`. `document` (mehrfach,
  höchstens 200) nennt nur diese Zeilen, ohne `limit` alle davon; eine, die nicht oder nicht mehr auf der
  Liste steht, fehlt in der Antwort. `state` sagt, woran ein Festschreiben jetzt scheitert, nach denselben
  Regeln wie dieses: `checking` (ein Job läuft oder wartet), `gaps` (`missing` nennt, was fehlt),
  `check_owed`, `violations`, sonst `ready`; `frozen` fehlt nur die Freigabe. `iri_base` ist `false`, wo der
  Dienst mangels `IRI_BASE` nichts festschreibt; ob die IRI schon vergeben ist, zeigt erst das Festschreiben
  (409 `iri_taken`). `proposal` schlägt Werk, Herausgeber und Ausgabe vor, soweit sie sicher sind, und
  ändert nichts: Ein Werk entsteht aus Land, Fach, Schulform und Jahrgängen – wo keine bekannt sind, der
  Schulstufe („Sekundarstufe I“, `…-sek-i`) –, aber nur, wo die Titel von Dokument, Ausgabe und Lehrplan
  nichts sagen, was dieses Werk nicht sagt (Konfession, zweite Fremdsprache, Leistungskurs,
  Förderschwerpunkt, „Teil 2“ …: `unsure` `variant`; `unfinished_work` ist dann ein Titel mit Kurztitel zum
  Ergänzen, kein Vorschlag), und wo keine andere Ausgabe beteiligt ist; `unsure` sagt, warum keines
  vorgeschlagen ist, `similar_works` nennt Werke, die es sein könnten, `same_work` andere Entwürfe der Liste
  mit demselben neuen Werk. `disagrees` nennt, wo sich die Quellen zu Fach, Jahrgängen, Stufe oder Schulform
  widersprechen; `at_odds`, auch am einzelnen Dokument, nennt `work_region`, wo ein Dokument ohne IRI Länder
  angibt und das Land seines Werks nicht darunter ist: Die IRI nennte es für immer (mehrere Länder mit einem
  Werk für ganz Deutschland, `DE`, passen: Ein Werk nennt nur ein Land). Abgewiesen wird deshalb nichts, `proposal` schlägt ein
  Werk vor, als hätte es keines. `other_editions` nennt bei einem Entwurf die anderen Ausgaben seines Werks
  (`id`, `title`, `edition`, `frozen`), die neben ihm als geltend zählen würden: festgeschriebene und Entwürfe der
  Liste, von denen keine die andere ersetzt (`supersedes`); auch das sperrt nichts. `proposals=false` lässt die Vorschläge und
  `other_editions` weg (`null`), für eine Seite, die nur den Stand verfolgt.
  `checked_run` geht beim Festschreiben mit – wer ein Dokument bearbeitet, liest es auch unter `GET
  /api/v1/documents/{id}` –, `check_failed` ist der Fehlercode der zuletzt gestarteten Prüfung, wenn sie
  scheiterte, oder `cancelled`, wenn sie abgebrochen wurde, `statements` zählt, wie viele Aussagen (`all`)
  schon jemand entschieden hat (`looked_at`), ohne etwas zu sperren; `later_revision` und `withdrawn_at`
  nennen eine später festgeschriebene Revision und wann die Freigabe zurückgenommen wurde. Geändert,
  geprüft, festgeschrieben und freigegeben wird jede Zeile über die Routen des einzelnen Dokuments.
- Löschen: `DELETE /api/v1/documents/{id}` (Eigentümer, Redaktion, Admin; 204) nimmt einen Entwurf mit
  allem, was er hält – Baum, Läufe, Befunde, Einheiten, Goldstandard –, und die Rohantworten seiner Läufe aus
  dem Speicher; Eintrag, Konvertierung, Jobs und das Kostenbuch bleiben. Abgewiesen: ein festgeschriebenes
  Dokument (409 `frozen`), eines, dessen Job wartet oder läuft (`job_open`, auch ein Schritt seiner Deutung,
  neben der das Bearbeiten möglich bleibt); fremde 404 `no_document`.
  `DELETE /api/v1/sources/{id}` (Eigentümer; Redaktion und Admin bei Einträgen mit Konto; 204) nimmt einen
  Eintrag und, hält kein anderer sie, seine Datei mit ihren Konvertierungen; das Objekt geht beim nächsten
  Aufräumen. Abgewiesen: ein Eintrag ohne Konto (409 `seed_entry`), einer mit Dokumenten (`has_documents`,
  `details.documents`), einer, dessen Abruf oder eine Konvertierung seiner Datei wartet oder läuft
  (`job_open`). Eine falsche Datei nimmt die Redaktion von einem Eintrag ohne Konto (oben, „Datei eines
  Kandidaten“). Audit `document.delete` und `source.delete`, ohne Wortlaut. Was der Speicher nicht gleich
  nimmt, räumt `python -m app.retention` (`docs/uebergabe/sicherung.md`, „Aufbewahrung und Löschen“).
- Lexikon prüfen: `GET /api/v1/lexicon/review` nennt der Redaktion (Redaktion/Admin, sonst 403 `not_editor`)
  die Stichprobe der aktiven Recherche-Cues – je Bereich und Regionen ein Zehntel, aufgerundet; dieselben Cues
  ergeben dieselbe Stichprobe (fester Seed), mustert eine Ladung einen aus, rückt in seiner Schicht der nächste
  nach – und jeden anderen entschiedenen: `strata` (je Schicht Cues, Stichprobe, Entscheidungen), `items` (der
  Cue mit Fundstellen der Recherche und seiner Entscheidung, `sampled`), `retired` (Entscheidungen zu Cues, die
  eine Ladung ausmusterte), `labels` (jedes Konzept darin mit seinem deutschen Namen; Klassen und Properties
  des Kerns haben keinen). `POST /api/v1/lexicon/review` entscheidet über einen aktiven Recherche-Cue oder
  einen schon entschiedenen, auch ausgemusterten (`cue`, seine IRI, sonst 404 `no_cue`) – so kommt ein
  verworfener zurück –, eine frühere Entscheidung ersetzt: `decision` `confirmed` mit `strength` (0,5 bis 0,9,
  zwei Stellen) und `evidence` (wo die Redaktion ihn fand) – keine Hochstufung ohne Fundstelle – oder `rejected`
  ohne `strength`; dazu frei `note` (sonst 422). Stärken kommen als Dezimaltext zurück (`"0.7"`, `"0.90"`).
  Audit `lexicon.review`. `applied` sagt, ob die Vokabulare die Entscheidung schon tragen. Zurück in die
  Dateien, in Git Bash oder sh (PowerShell 5.1 schreibt ein BOM oder UTF-16):
  `docker compose exec -T api python -m app.lexicon.export_reviews > ontology/recherche-ergebnisse/entscheidungen.json`
  schreibt jede Entscheidung – auch zu ausgemusterten Cues, ohne Namen und Zeiten –, `python -I
  ontology/werkzeuge/importiere_recherche.py ontology` erzeugt daraus die Länderdateien neu (bestätigte Cues
  `verified` mit der Stärke der Redaktion und ihrer Fundstelle, verworfene nicht mehr; jeder andere bleibt
  bytegleich, außer wo ein neuer Hinweis – unten – denselben Cue gibt), committet lädt
  `python -m app.vocab.load` sie.
- Neue Begriffe prüfen: `GET /api/v1/lexicon/terms` nennt der Redaktion (sonst 403 `not_editor`) jeden
  Begriff, für den X1 im Profil keinen Typ fand (`newTerms`): einmal je Bereich, Regionen (ohne Regionen:
  `DE`) und Wort – gleich geschrieben ohne Rücksicht auf Groß/klein, Leerraum und einen schließenden
  Doppelpunkt –, in der Form, die die Dokumente am häufigsten schreiben, mit der Zahl der Dokumente, den
  vorgeschlagenen Funktionen, den ersten fünf Fundstellen und der Entscheidung (ein Wort, das verglichen mehr
  als 500 Zeichen hat, nennt keine Ebene und steht nicht darin); `held` nennt die aktiven Cues des Bereichs,
  die das Wort schon führen – als Wort oder mit einem Muster, das „<Wort> 1“ von vorn trifft (wie der
  Importer vergleicht), gleich für welche
  Regionen –, die des eigenen Lexikons zuerst (`own`; `by_word`: das Wort selbst, sonst nur ein Muster, das
  beim Importer bloß für seine Ziele zählt); `gone` hält Entscheidungen zu Begriffen, die
  kein Dokument mehr nennt; `labels` wie oben. `POST /api/v1/lexicon/terms` (`sector`, `regions`, `term`)
  entscheidet über einen Begriff, den ein Dokument nennt oder der schon entschieden ist (sonst 404
  `no_term`), eine frühere Entscheidung ersetzt: `decision` `cue` (neuer Hinweis, mit `maps_to` – einem
  Knotentyp des aktiven Profils des Bereichs, sonst 422 `not_a_node_type` – und `role` `pref`, `alt` oder
  `cue`; ein Wort unter vier Zeichen, wie die Dokumente es schreiben, gibt keinen: 422 `too_short`),
  `document` (Besonderheit des Dokuments) oder `error` (falsch erkannt), beide ohne Ziel und Rolle; dazu
  frei `note` – die eines neuen Hinweises geht mit ihm in Git, also kein Dokumenttitel und kein Name darin.
  Audit `lexicon.term`. `applied` sagt bei
  einem neuen Hinweis, ob ein aktiver Cue des Profils ihn mit Wort, Ziel, Rolle und genau diesen Regionen
  schon trägt. Der Export oben schreibt die neuen Hinweise mit (`new_terms`, ohne Dokument und Namen); der
  Importer legt jeden ungeprüft mit Stärke 0,7 in die Länderdatei seines Bereichs – außer einem Wort des
  eigenen Lexikons, einem unter vier Zeichen und einem mit unbekanntem Ziel oder Land, die er zählt.
  In der Oberfläche steht beides unter „Lexikon“ (`/lexikon`, nur für Redaktion und Admin): die Stichprobe mit
  ihren Schichten und die neuen Begriffe mit ihren Fundstellen, je Eintrag die Entscheidung und ein Formular
  dafür; ein neuer Hinweis wählt einen Knotentyp aus dem Formular des Bereichs (`/profiles/{sector}/form`),
  und die Seite sagt vorher, wo der Import ihn übergehen würde. Eine nicht gespeicherte Entscheidung wird vor
  dem Verlassen erfragt. Ins Lexikon kommt alles erst mit Export und Import oben.
- Abbrechen: `POST /api/v1/jobs/{id}/cancel` (Eigentümer des Jobs oder Admin, in der Oberfläche
  der Knopf „Abbrechen“ an jedem Auftrag). Ein wartender Job endet sofort, ein laufender beim
  nächsten Herzschlag seines Workers (alle `JOB_LEASE_S`/3); hält der Handler dann nicht an,
  endet der Job nach `CANCEL_WAIT_S` (5 s, bei kürzerer Lease einem Drittel von ihr) trotzdem
  `cancelled`. Was der Handler danach noch schreibt, findet seine Lease nicht mehr, und eine
  Modellanfrage – auch eine Wiederholung – reserviert er nicht mehr (`check_lease` im Zähler).
  Ein Worker, der gar nicht mehr schlägt,
  endet über die Prüfung abgelaufener Leases ebenso `cancelled`.
- Extraktion (X1–X5): Der Job `extract.run` (`{"document_id": …}`) bestimmt für ein Dokument per
  Sprachmodell das Dokumentprofil (Titel, Typ, Geltung,
  Spezifikationen, eigene Begriffe), baut das Gerüst ohne Modell aus Verzeichnis, Layout und
  Lexikon, lässt nur die Überschriften ohne starkes Muster vom Modell einordnen und teilt den
  Text in Arbeitspakete (X2). X3 liest mit einer Anfrage die Rahmenteile – Kompetenz- und
  Niveaumodelle, Operatoren, Querschnittslegende und Regeln (Tabelle `frame_part`, Migration 0015) –
  und die Ziele und Aufträge der Rahmenabschnitte als Aussagen an deren Knoten. X4 liest je
  Arbeitspaket mit Aussagen eine Anfrage, hinter demselben Präfix (Dokument, Profil, Auswahllisten
  aus X3, Cache-Haltepunkt danach), wo das Dokument ins Kontextfenster passt, sonst hinter dem
  Fenster um den Abschnitt des Pakets, bis zu
  `EXTRACT_CONCURRENCY` (Standard 4, 1–16; nie mehr als `DB_POOL_MAX_SIZE` − 1) zugleich. Jedes
  Paket wird für sich geschrieben, sobald es beantwortet ist (`extraction_unit`, Migration 0019):
  Wortlautfelder nur, wenn sie in den Blöcken der Aussage stehen, Herkunft Modell, Prüfstand
  vorgeschlagen. X5 prüft ohne Modell: jeden noch ungeprüften Wortlaut (Aussage, Überschrift
  eines Knotens) gegen den Text der Blöcke seines Ankers – wörtlich, über Leerraum hinweg,
  normalisiert, mit Auslassung oder unscharf, wie die Ankersuche der alten App; die Fundart, bei
  unscharfen Treffern ihr Wert, der Text an der Stelle (`quote`) und die Zeichenspanne stehen dann
  am Anker –, die Plausibilität (Überschrift als Aussage, Arbeitspaket ohne Aussagen, Regelgrenzen,
  zurückgezogene Werte) und den Kern-Graphen des Dokuments gegen die SHACL-Formen des
  Curriculum-Kerns und der Profile, in einem eigenen Prozess mit der Frist `SHACL_TIMEOUT_S`
  (Standard 300 s, 10–1800). Die Befunde stehen in `validation_finding` (Verstoß, Warnung,
  Hinweis): ein Wortlaut, den seine Blöcke nicht enthalten, ist ein Verstoß, eine überschrittene
  Frist der Verstoß `x5.shacl_timeout`; X5 endet in beiden Fällen fertig. Die Wortlaute prüft X5 in
  Stapeln innerhalb `X5_ANCHOR_BUDGET_S` (Standard 300 s); was die Frist nicht erreicht, bleibt
  ungeprüft, und X5 endet fertig mit dem Verstoß `x5.anchors_unchecked`. Ein neuer Start der
  Extraktion setzt diese Prüfung nicht fort, „Erneut prüfen“ (`POST /api/v1/documents/{id}/check`)
  prüft die übrigen Fundstellen. Ein neuer Start der
  Extraktion prüft ein Dokument, dessen X5 fertig ist, nur dann erneut, wenn seither eine Reparatur
  oder eine Bearbeitung eine Prüfung schuldet, dann mit der geltenden Frist; „Erneut prüfen“ prüft
  immer. Stirbt der Prüfprozess
  (Speichermangel) oder bricht
  er ab, scheitert der Lauf (`ShaclCrashed`), und der Job wird bis zu seiner Versuchsgrenze
  wiederholt (`handler_error`). Jede Stufe jedes Versuchs ist ein
  eigener Lauf (`extraction_run`); X1 bis X3 schreiben ihr Ergebnis auf einmal, X4 je Paket, X5
  erst die Anker, dann Befunde und Ende zusammen. Ein neuer Versuch oder ein neuer Job auf
  demselben Dokument macht nach der letzten fertigen Stufe weiter, in X4 mit den offenen Paketen;
  zwei gleichzeitige schreiben jede Stufe und jedes Paket einmal.
  Fortschritt: `extract_profile`, `extract_outline`, `extract_segments`, `extract_frame`,
  `extract_statements` (fertig/gesamt), `check_document`. Endet mit
  `budget_exhausted` (Budget aufgebraucht: in X4 beginnt kein Paket mehr, die laufenden werden
  fertig, Fertiges bleibt), `run_over_budget` (nach X2 reicht der Rest der Quote voraussichtlich
  nicht für X3 und X4; nichts davon wurde gefragt, siehe „Wacht nach X2“ unter „Kosten des
  Modells“), `answer_cut` (eine Antwort wurde an der Grenze `LLM_MAX_OUTPUT_TOKENS` abgeschnitten;
  in X4 bleibt die Einheit offen und wird erst unter einer höheren Grenze wieder gefragt),
  `model_refused` (der Anbieter hat eine Anfrage von X4 endgültig abgelehnt – ein 4xx außer 408 und 429,
  oder ein 429, nach dem das Guthaben beim Anbieter aufgebraucht ist: Schlüssel, Modellname oder
  Anfrage; ein neuer Start hilft nicht), `model_unanswered` (keine Antwort im Schema; in X4 bleiben nur solche
  Pakete offen), `model_not_configured` (kein `OPENAI_API_KEY` im Worker), `prefix_too_long`
  (nicht einmal ein Abschnitt passt neben Titelei und Rahmenteilen ins Kontextfenster; passt das
  Fenster eines Pakets von X4 nicht, endet der Job schon vor X3, der sonst umsonst bezahlt wäre),
  `document_gone` oder `document_has_tree` (Knoten oder Spezifikationen stehen schon, aber keine
  Extraktion schrieb sie). Der Worker startet auch ohne
  Schlüssel; das Modell entsteht beim ersten Job, der es braucht.
- Reparatur (X6): Der Job `extract.repair` (`{"document_id": …}`) fragt nur die Arbeitspakete
  erneut, deren Aussagen X5 oder das Lesen der Antwort beanstandet hat – ein Verstoß an einer
  Aussage, die X4 oder X6 schrieb und die seither niemand angefasst hat, oder eine Warnung oder ein
  Verstoß beim Lesen, der das Paket nennt (außer `*.pattern_timeout`) –, je Job einmal, je Paket
  höchstens zweimal (`extraction_unit.repairs`, Migration 0020). Hinweise, Warnungen der
  SHACL-Prüfung und die übrigen Befunde an Knoten oder am Dokument (etwa `x5.shacl_timeout`) sind
  kein Anlass. Die Frage ist die von X4 hinter demselben Präfix, dazu die Befunde in Worten – mit
  dem Block, Wert oder Schlüssel, der falsch war – und die Wortlaute, die die Redaktion hält oder
  verworfen hat (Promptversion `x6-repair/1`). Die Antwort ersetzt die unangetasteten Aussagen des
  Pakets; bestätigte, verworfene und von Hand geschriebene bleiben und kommen nicht doppelt, ebenso solche, deren
  Zerlegung oder Verknüpfung mit einem Konzept jemand bestätigt, verworfen oder gesetzt hat; ein
  Verweis auf Inhalt geht dann auf die gehaltene Aussage. Der Verweis einer gehaltenen Aussage folgt dem Inhalt,
  der neu geschrieben wird; kommt der nicht wieder, entfällt er (Hinweis `x6.target_lost` an der Aussage). Eine Antwort außerhalb des Schemas lässt
  das Paket, wie es war, zählt aber als Reparatur (Warnung `x6.unanswered`), ebenso eine Antwort
  ohne Aussage für ein Paket, das welche hat (Warnung `x6.empty_answer`). Danach prüft X5 das
  Dokument erneut, seine Befunde ersetzen die des letzten X5 – auch wenn das Budget X6 beendet hat,
  bevor der Job mit `budget_exhausted` endet. Ein neuer Versuch fragt kein Paket, das der Job schon
  gefragt hat. Endet eine Reparatur, bevor X5 geprüft hat, was sie schrieb (abgebrochen, Versuche
  aufgebraucht), prüft die nächste Extraktion („Extraktion fortsetzen“) oder Reparatur das
  Dokument erneut. Ist nichts mehr zu reparieren, fragt der Job kein Modell. Fortschritt `repair_units` (fertig/gesamt); endet
  mit `document_not_checked`, wo X5 noch aussteht (bei einem Import: wo `IM` aussteht). In der Oberfläche bietet der Abschnitt
  „Befunde“ des Dokuments dem Eigentümer den Knopf „Reparieren“ an; ihr Stand steht unter
  „Extraktion“.
- Prüfung nach der Redaktion (X5): Der Job `extract.check` (`{"document_id": …}`) prüft ein
  Dokument erneut, nachdem die Redaktion es geändert hat; seine Befunde ersetzen die des letzten
  X5. Verworfene Aussagen prüft X5 nicht und der Kern-Export enthält sie nicht. Fortschritt
  `check_document`; endet mit `document_not_checked`, wo X5 noch aussteht (ein Import: wo `IM` aussteht); ein neuer Versuch prüft
  nicht doppelt.
- Erster Admin: `python -m app.bootstrap NAME` gibt das Token einmal auf stdout aus. Interaktiv
  ausführen (`docker compose run`, `kubectl exec -it`), nicht als Job, dessen Ausgabe ein
  Log-System sammelt. Exit-Code 0: angelegt; 2: es gibt schon einen Admin, der sich anmelden
  kann; 1: Fehler. Weitere Konten legt ein Admin mit `POST /api/v1/accounts` an,
  Tokens mit `POST /api/v1/accounts/{id}/keys`; `PATCH /api/v1/accounts/{id}` sperrt ein Konto oder
  gibt es frei.
  Lesen darf sie nur ein Admin: `GET /api/v1/accounts?limit=50&offset=0` (nach Namen, mit
  `total`), `GET /api/v1/accounts/{id}` mit Rollen und Sperre, `GET /api/v1/accounts/{id}/keys`
  mit Bezeichnung, Anlage, letzter Nutzung und Widerruf – nie Token oder Hash; ein unbekanntes
  Konto ist 404 `no_account`. `DELETE /api/v1/keys/{id}` widerruft ein Token (nur Admin, 204; 409, wenn
  danach kein Admin sich mehr anmelden könnte). `GET /api/v1/me` nennt jedem Konto Name, Rollen und ID
  des Kontos, dem sein Token gehört.
- `PUBLIC_ACCESS` (`off` | `lookup` | `search`, Standard `off`): was Besucher ohne Token dürfen.
  Das Sprachmodell braucht immer ein Token.
- `MAX_UPLOAD_MB` (Standard 50, höchstens 500): die größte Datei, die ein Upload oder ein
  URL-Import annimmt; größere weist der Upload mit 413 `file_too_large` ab, einen Body über
  `MAX_UPLOAD_MB` + 1 MiB schon vor dem Lesen mit 413 `content_too_large`. Ein DOCX darf
  entpackt höchstens 256 MiB in 5.000 Teilen halten (`archive_too_large`). Was ein Upload in
  `/tmp` und im Arbeitsspeicher braucht, steht in `docs/uebergabe/konfiguration.md`.
- `UPLOADS_PER_MINUTE`, `URL_IMPORTS_PER_MINUTE` und `CONVERSIONS_PER_MINUTE` (Standard je 20):
  Uploads, URL-Importe (mit den Abrufen zu Kandidaten) bzw. gestartete Konvertierungen je Konto und Minute, gezählt in
  PostgreSQL für alle Replicas; darüber 429 mit `Retry-After`. Eine Konvertierung, die wartet
  oder fertig ist, noch einmal anzufragen, startet und zählt nichts.
- `MAX_CONCURRENT_UPLOADS` (Standard 2, höchstens 64): Uploads, die ein API-Prozess zugleich
  annimmt; ein weiterer wartet bis zu 10 s und bekommt dann 503 `uploads_busy` mit `Retry-After`.
- `UPLOAD_READ_TIMEOUT_S` (Standard 120, 5 bis 3600): so lange liest die API das Formular eines
  Uploads höchstens, während er einen dieser Plätze hält (das Warten auf den Platz zählt nicht
  mit). Wer langsamer sendet, bekommt von der API 408 `upload_too_slow`, und sie schließt die
  Verbindung. Wo der Browser diese Antwort zustellt, rät die Oberfläche zu einer schnelleren
  Verbindung oder einer kleineren Datei; da der Server die Verbindung beendet, während der Browser
  noch sendet, kann sie auch als Netzwerkfehler ankommen. Mit 120 s und `MAX_UPLOAD_MB` 50 braucht
  die größte Datei rund 3,5 Mbit/s im Upload (50 MiB × 8 / 120 s = 3,495 Mbit/s, auf eine
  Nachkommastelle gerundet). Die Frist ist die zweite Linie hinter dem Rand, der Bodies puffern
  muss: Hinter ihm kommt der Body auf einmal an, und sie greift nie
  (`docs/uebergabe/konfiguration.md`).
- `FETCH_USER_AGENT`: so stellen sich URL-Import und Prüfjob den Servern vor. Vorn steht das
  Produktkürzel, unter dem robots.txt uns kennt (`Curricarta`), dahinter, wo die
  Betreiber zu erreichen sind – hier den eigenen Kontakt eintragen (öffentliche Seite oder
  Postfach), denn der Standard nennt nur das Repository. Druckbares ASCII, ohne Leerzeichen am
  Ende. Der Prüfjob sendet fremden Hosts keine Trace-Header. `CHECK_HOST_INTERVAL_S`
  (Standard 2, mindestens 0,5): der kleinste Abstand zweier Anfragen des Prüfjobs und der Abrufe zu
  Kandidaten an einen Host, über alle Worker.
- `THIRD_PARTY_MARKDOWN` (`hidden` | `accounts` | `public`, Standard `hidden`): wer außer
  Redaktion und Admin die Datei eines Registereintrags ohne Eigentümer (Saat, Recherche)
  bekommt, dazu seine Blöcke: niemand, jedes Konto oder auch Besucher, diese nur bei
  `PUBLIC_ACCESS` ≠ `off`; immer nur bei Einträgen mit dem Rechtestatus `amtlich` oder
  `offen_lizenziert` und unter `THIRD_PARTY_VERBATIM=full`. Ein Upload bleibt bei seinem Konto. `hidden` hält auch die Blöcke
  freigegebener Dokumente zurück.
- `THIRD_PARTY_VERBATIM` (`full` | `quote` | `hidden`, Standard `full`): was andere Konten vom
  Wortlaut eines freigegebenen Dokuments höchstens lesen. Es gilt immer das Strengere aus dieser
  Einstellung und dem Rechtestatus der Quelle; `full` heißt: so weit der Status erlaubt. Kern- und
  Konzept-Export bekommen sie nur, wo der Wortlaut danach ganz frei ist. `quote` und `hidden` schließen auch
  Datei, Umwandlung und Blöcke jedes Eintrags ohne Eigentümer für alle außer Redaktion und Admin, was immer
  `THIRD_PARTY_MARKDOWN` sagt.
- `FORWARDED_ALLOW_IPS` (Standard `127.0.0.1,::1`): Adressen oder Netze der Proxys, deren
  `X-Forwarded-For` die Client-Adresse nennt; nie `*`, sonst wählt jeder Client seine Adresse
  selbst und umgeht das Limit. Aus demselben Grund wird ein Netz `/0` abgewiesen, und ein Netz
  mit gesetzten Hostbits (`10.42.1.5/16`) ebenso, statt still erweitert zu werden.
- `AUTH_FAILURE_LIMIT` (Standard 10) Fehlversuche je IPv4-Adresse oder IPv6-/64 innerhalb
  `AUTH_FAILURE_WINDOW_S` (Standard 900 s), danach 429. Gezählt wird nur ein Header in Tokenform;
  jeder andere bekommt 401, ungezählt. Ein gültiges Token kommt immer durch.
- `DB_POOL_TIMEOUT_S` (Standard 5 s): so lange wartet eine Anfrage auf eine Verbindung, dann
  antwortet sie 503 mit `Retry-After`.
- `DB_IDLE_IN_TRANSACTION_TIMEOUT_S` (Standard 300 s, 0 aus): eine Transaktion, die so lange nichts tut,
  beendet der Server, ihre Sperren werden frei (API: 500; Job: wiederholt).
- `DB_STATEMENT_TIMEOUT_S` (Standard aus; Compose und Helm setzen 60 s für die API, der Worker nimmt es
  nie): eine längere Anweisung bricht der Server ab, das Warten auf eine Sperre eingeschlossen (500).
  Beide auf 0 hinter einem Pooler, der `options` ablehnt (`docs/uebergabe/konfiguration.md`).

Worker: `JOB_LEASE_S` (Standard 60 s; ein Worker ohne Lebenszeichen verliert seinen Job danach),
`JOB_POLL_S` (Standard 1 s), `JOB_SHUTDOWN_GRACE_S` (Standard 20 s): Nach SIGTERM darf der
laufende Job so lange zu Ende laufen, dann geht er unverbraucht an den nächsten Worker zurück.
Mindestens 8 s unter der Frist des Deployments halten (Kubernetes: 30 s): Nach der Frist bekommt
der Handler noch bis zu 2 s zum Aufräumen, erst dann wird der Job zurückgegeben, und vor dem
Schließen seiner Datenbankverbindungen wartet der Worker noch bis zu 5 s auf Reservierungen, die
ein Abbruch zurückgibt.

Sprachmodell (OpenAI-kompatibel): `OPENAI_API_KEY` (auch `OPENAI_API_KEY_FILE`; nur sichtbare
ASCII-Zeichen), `OPENAI_BASE_URL` (Standard `https://api.openai.com/v1`; `http(s)://Host[:Port][/Pfad]`
ohne Nutzer, Query oder Fragment, `http` für ein Gateway im Cluster), `OPENAI_MODEL` (Standard
`gpt-6-luna`; für API und Worker derselbe Wert), `LLM_PROVIDER` (`openai` spricht die Responses-API, `openai-compatible` Chat
Completions), `OPENAI_REASONING_EFFORT` und `OPENAI_TEXT_VERBOSITY` (Standard `low`). Nimmt das
Modell den Aufwand laut seinem Profil nicht an (gpt-6-luna kein `minimal`), starten API und
Worker nicht. Ohne Schlüssel starten beide, nur Aufrufe des Modells scheitern.
`LLM_MAX_OUTPUT_TOKENS` (Standard 16.000, mindestens 1.000) begrenzt die Ausgabe jeder Anfrage,
Reasoning eingeschlossen. Lässt sie im Kontextfenster neben den 17.000 Token, die eine Anfrage
außer dem Dokument braucht, keinen Platz, starten API und Worker nicht. Wird eine Antwort an dieser
Grenze abgeschnitten, nennt der Befund `answer_cut` den Teil mit der Grenze. In der Extraktion (X4)
bleibt die Einheit offen, und der Auftrag endet mit `answer_cut`. In einer Reparatur (X6) bleibt das
Paket, wie es ist, und der Auftrag endet `done`; das Paket wird nicht mehr zur Reparatur angeboten.
Unter derselben oder einer kleineren Grenze fragt kein Auftrag diesen Teil noch einmal; erst nach
dem Anheben von `LLM_MAX_OUTPUT_TOKENS` wird er wieder gefragt (und wieder zur Reparatur
angeboten). API und Worker brauchen denselben Wert und nach dem Anheben beide einen Neustart: Sonst
bietet die Seite nichts an, oder sie bietet eine Reparatur an, die nichts fragt. Token zählt der Dienst
lokal mit tiktoken (`o200k_base`): Die Datei liegt mit ihrem SHA-256 in `backend/app/llm/` und
wird nie aus dem Netz geladen. Fehlt sie oder stimmt ihr Hash nicht, starten API und Worker nicht.

Kosten des Modells: Ein Konto ohne Quote darf nichts verbrauchen, auch ein Admin nicht.
- Ein Admin setzt die Quote mit `PUT /api/v1/accounts/{id}/quota`
  (`{"token_limit": …, "page_limit": …}`). Beide Grenzen müssen ausdrücklich genannt werden,
  `null` heißt unbegrenzt. Die Änderung wird als `account.quota` protokolliert.
- `GET /api/v1/me/usage` zeigt dem Konto Grenze, Verbrauch (davon geschätzt), Reserviertes und
  den Rest.
- Die Quote zählt Token nach ihrem Preis, gemessen an einer ungecachten Eingabe. Eine Eingabe aus
  dem Cache zählt `LLM_CACHED_INPUT_WEIGHT`, eine Ausgabe `LLM_OUTPUT_WEIGHT`. Ohne Einstellung
  gelten die Preise des Modells: für gpt-6-luna 0,1 und 5, für ein unbekanntes Modell 1 und 1.
  Jede Reservierung und Buchung speichert ihre Gewichte. Eine spätere Änderung bucht also nichts um;
  was vor den Gewichten gebucht wurde, zählt wie zuvor.
- Bestehende Quoten zählen ab jetzt gewichtete Token, und Betreiber sollten sie anpassen. Eine für
  rohe Token bemessene Grenze hält bei gpt-6-luna etwa zwei Drittel so viele gleichzeitige
  X4-Anfragen. Zugleich reicht sie für gut das Fünffache an Arbeit, weil der Großteil der Eingabe aus
  dem Cache kommt und zu 0,1 zählt (die Abnahme: 48,8 Mio. rohe, etwa 8,8 Mio. gewichtete Token).
- Während eines Updates summieren Worker des alten Release roh. Was ihr Aufräumen bucht, zählt jedes
  Token gleich. Das Fenster ist kurz.
- Vor jeder Anfrage reserviert der Aufruf die gezählte Eingabe (plus 10 %) ganz, denn vor dem Senden
  weiß niemand, was der Cache hält. Dazu kommt `LLM_MAX_OUTPUT_TOKENS` mal dem Ausgabegewicht. In der
  Abnahme hielt eine X4-Anfrage bei gpt-6-luna so im Mittel rund 110 000 + 80 000 Token (zuvor
  126 000), gebucht wurden rund 16 500 (zuvor 101 000). Wer nahe an der Grenze arbeitet, senkt
  `LLM_MAX_OUTPUT_TOKENS`. Danach ersetzt die gemeldete Nutzung die Reservierung. Als Verbrauch
  gebucht und als geschätzt gekennzeichnet wird die Reservierung einer gesendeten Anfrage ohne
  Antwort, einer Antwort ohne Nutzungsangabe und einer Antwort, die kein Modell lesen konnte. Die
  letzte lässt den Aufruf scheitern. Eine Anfrage, die nie hinausging (keine Verbindung), kostet
  nichts. In X4 hält ein Job bis zu `EXTRACT_CONCURRENCY` Reservierungen zugleich; reicht der Rest
  für die nächste nicht, beginnt kein Paket mehr.
- Bei 429, 5xx und einem nicht erreichten Anbieter wartet der Aufruf selbst, höchstens zweimal:
  so lange wie `Retry-After`, sonst 20 bzw. 40 s, nie länger als 60 s. Bei `insufficient_quota`
  wartet er nicht.
- Die Rohantworten legt er vor der Auswertung unter `runs/<Lauf>/<Stufe>/<n>.json` im
  Objektspeicher ab.
- Schätzung vor einem Lauf: `docker compose -f deploy/docker-compose.yml exec -T worker python -m
  app.pipeline.estimate <Dokument-ID>` zählt jede Anfrage, die die Stufen dem Dokument noch
  schulden, so wie der Aufruf sie vor dem Senden reserviert. Er fragt nichts und schreibt nichts.
  Ausgabe ist JSON: je Zweck (`x1.profile`, `x1.outline`, `x3.frame`, `x4.unit`) die Anfragen, die
  Eingabe mit dem Zuschlag von 10 %, ihr Anteil vor dem Cache-Haltepunkt (`shared_tokens`, ohne
  Zuschlag; welche Anfragen ihn aus dem Cache lesen, sagt `charged_expected`) und die Obergrenze der
  Antworten. Dazu kommen:
  - `reserved`: was der Aufruf für diese Anfragen reserviert, in rohen Token;
  - `charged_at_most`: das Höchste, was die Quote für sie halten muss, nach den Gewichten (`weights`).
  - `charged_expected`: was sie voraussichtlich buchen, in gewichteten Token. Je Anfrage:
    `(Eingabe − Cache) + ⌈Cache × Cache-Gewicht + Antwort × Ausgabegewicht⌉`. Eingabe ist die
    gezählte Eingabe mit Zuschlag; Cache ist ihr Teil vor dem Haltepunkt mit demselben Zuschlag
    (`⌈shared_tokens × 1,1⌉`, höchstens die Eingabe). Ohne Cache zählen die ersten Anfragen jedes
    Präfixes, die gleichzeitig beginnen, bevor der Cache steht (so viele, wie X4 gleichzeitig fragt:
    `EXTRACT_CONCURRENCY`, höchstens `DB_POOL_MAX_SIZE − 1`). Ein eigenes Präfix haben X3, X4 und bei
    einem Dokument, das in Fenstern gelesen wird, jedes Fenster. Die Antwort zählt mit 1.100 Token (in
    der Abnahme rund 1.050), höchstens mit ihrer Obergrenze. `null`, solange X3 oder X4 in
    `unreckoned` steht. Das ist keine Obergrenze: Wiederholungen und ein verlorener Cache kosten mehr.
  - `room`: was die Anfragen, die gleichzeitig laufen, über ihre Erwartung hinaus reserviert halten,
    während sie warten: so viele, wie X4 gleichzeitig fragt (höchstens die Zahl der Pakete, mindestens
    eine), mal dem Größten, was eine Anfrage über ihre Erwartung hinaus hält (Eingabe plus ganze
    Obergrenze mal Ausgabegewicht, abzüglich ihrer Erwartung). Ein Lauf braucht `charged_expected +
    room`: Scheitert eine Reservierung, beginnt X4 kein Paket mehr, und der Lauf endet mit
    `budget_exhausted`, teils bezahlt. `null` wie `charged_expected`.
  Für den ganzen Lauf gelten diese Zahlen nur, wo die Zählung genau ist und `unreckoned` leer ist.
  - Vor X1 rechnet er X1 und nennt das Präfix von X3 (`prefix_tokens`, noch ohne Profil und Baum,
    also zu niedrig). Die Gliederung zählt er ohne die Spezifikationen, die X1 findet, und nach dem
    Typ der Redaktion oder ohne Typ. Das kann höher oder niedriger liegen als der Lauf.
  - Vor X1 schätzt er die Pakete (`guessed_units`). Dazu schneidet er das Gerüst, das X1 liest, wie
    X2 einen Baum schneidet. X1 kann Teile zu Rahmen- oder Nebenteilen machen, deshalb ist das eine
    obere Richtgröße: In den Abnahme-Dokumenten schnitt X2 das 0,5- bis 1-Fache.
  - Ist X1 allein fertig, zählt er die Pakete, die X4 fragen wird (`units`).
  - Nach X2 rechnet er X3 und jedes offene Paket von X4, das der Lauf fragen wird. Ein Paket, dessen
    Antwort an der Grenze abgeschnitten wurde, fragt der Lauf unter derselben Grenze nicht noch
    einmal; es zählt nicht mit. Solange X3 offen ist, fehlen dem Präfix von
    X4 die Wahllisten von X3; das liegt etwas zu niedrig.
  - Was er nicht rechnen kann, nennt `unreckoned` mit Grund: `before_x2`; `prefix_too_long` oder
    `document_has_tree`, wo der Job endet, bevor die Stufe fragt. Passt ein Paket von X4 in kein
    Fenster, endet der Job vor X3; dann stehen X3 und X4 dort mit `prefix_too_long`.
  - Gerechnet wird mit dem Modell der Einstellungen, ohne dessen Schlüssel. Wiederholungen nach
    einer Antwort außer Form kommen hinzu.
  - Geldbeträge nennt die App nicht, nur die Gewichte. Exit-Code 1: kein solches Dokument oder ein
    anderer Fehler (die Meldung steht auf stderr); 2: falscher Aufruf.
- Wacht nach X2: Sind die Pakete geschnitten, rechnet der Job vor der ersten Anfrage von X3 oder X4,
  was der Rest braucht: was er voraussichtlich bucht und den Raum für die gleichzeitigen
  Reservierungen (wie `charged_expected` und `room`). Übersteigt die Summe den Rest der Quote
  (Grenze minus Verbrauch minus Reserviertes aller Jobs des Kontos), endet er mit `run_over_budget`.
  Dann ist nichts von X3 und X4 gefragt oder gebucht; X1 und X2 bleiben, und ein neuer Start mit
  mehr Budget setzt bei X3 fort. Eine Logzeile nennt Pakete, Präfix, Erwartung, Raum, Grenze und
  Rest; die Meldung des Jobs nennt dieselben Zahlen außer der Grenze.
  Die Wacht ist ein Blick in einem Moment, keine Reservierung: Andere Jobs des Kontos können
  inzwischen verbrauchen, und ein Lauf kann mehr buchen als erwartet (Wiederholungen, verlorener
  Cache, längere Antworten). Er kann also weiter mit `budget_exhausted` enden und behält dann seine
  fertigen Pakete. `EXTRACT_BUDGET_WATCH=false` schaltet die Wacht ab; ein Konto ohne Grenze wird
  nicht bewacht.
  Soll ein Lauf nach X2 anhalten (etwa für einen Piloten), geht der Betreiber in zwei Schritten vor.
  Den Verbrauch liest er als `tokens_spent` aus `GET /api/v1/me/usage` des Kontos, die Grenze setzt
  er mit `PUT /api/v1/accounts/{id}/quota` (beide Grenzen genannt). Schritt 1 setzt voraus, dass
  kein anderer Job des Kontos läuft.
  1. Grenze = bisheriger Verbrauch des Kontos + `charged_at_most` von X1 aus der Schätzung vor dem
     Lauf; dann starten. Der Job endet nach X2 mit `run_over_budget`, ohne eine Anfrage von X3 oder
     X4. Die Meldung nennt Erwartung, Raum, Rest, Pakete und Präfix.
  2. Schätzung erneut laufen lassen, die Grenze auf mindestens Verbrauch + `charged_expected` +
     `room` anheben und neu starten. X1 und X2 bleiben, der neue Start ist zugelassen (der Verbrauch
     liegt unter der Grenze).
  Einschränkung: Bei einem kleinen Dokument können die Reservierungen von X1 mehr übrig lassen, als
  der Rest samt Raum braucht. Dann läuft der Lauf über X2 hinaus weiter; das Konto verbraucht auch
  dann nicht mehr als seine Grenze.
  Eine Grenze genau auf dieser Kante reicht für einen Versuch, der wie erwartet bucht, aber nicht für
  einen neuen Versuch. Nach einem Fehler des Anbieters, einer verlorenen Lease oder einem gestoppten
  Worker rechnet der neue Versuch den Rest neu. Anfragen, die unterwegs abgebrochen wurden, sind dann
  mit ihrer ganzen Reservierung gebucht. Er kann deshalb wieder mit `run_over_budget` enden. Verloren
  ist nichts (fertige Pakete bleiben, keine Anfrage wird gesendet): Grenze anheben und neu starten.
- Einen Modelljob darf ein Konto nur starten, solange es seine Grenze nicht verbraucht hat, sonst
  403 `no_budget`; was laufende Aufrufe reserviert halten, zählt dabei nicht. Höchstens
  `MAX_JOBS_IN_FLIGHT` (Standard 20) dürfen warten oder laufen, sonst 429 `too_many_jobs` mit
  `Retry-After: 60`. Höchstens `MODEL_STARTS_PER_MINUTE` (Standard 10) Starts je Minute, sonst 429
  `too_many_starts`.
- Modelljobs sind `extract.run`, `batch.extract` (dieselbe Extraktion für eine Quelle eines Stapels),
  `extract.repair`, `interpret.run`, `interpret.link` und `align.choose`.
  Endet ein Versuch eines Jobs (fertig, gescheitert, abgebrochen, zurückgegeben), bucht dieselbe Transaktion seine offenen Reservierungen als geschätzten
  Verbrauch. Starb ein Worker oder verlor er die Lease, bucht sie die Prüfung abgelaufener Leases:
  die Reservierungen jedes Jobs, der gerade nicht läuft.
- Deutung: Aussagen in Handlungen und Gegenstände zerlegen und mit Konzepten verknüpfen, auch an einem
  festgeschriebenen Dokument. Sie steht neben dem Dokument und ändert weder dessen Inhalt noch den Kern-Export.
  - **Schalter:** `INTERPRETATION_ENABLED` (Standard `false`), für API und alle Worker gleich. Ist er aus,
    startet nichts, und ein schon wartender Job endet mit `interpretation_locked`, sobald ein Worker ihn nimmt;
    Lesen, Prüfen und Export gehen weiter. `EMBEDDING_MODELS` nennt das Einbettungsmodell; es gibt eines,
    `moz`. Leer (Standard) braucht die Deutung nur den Schalter: Kandidaten findet dann allein die Wortsuche.
    Mit dem Modell braucht sie den Einbetter, einen Worker des Konverter-Images für `embed.run`, und die
    Modelldateien („Compose“); ohne ihn wartet der Schritt, und das Dokument lässt
    sich nicht löschen, bis jemand den Job abbricht oder ein Einbetter läuft. Konzepte bestätigen lassen sich
    nur mit `IRI_BASE`.
  - **Kette:** `interpret.run` zerlegt, `embed.run` rechnet Vektoren, `interpret.link` verknüpft, ein letztes
    `embed.run` nimmt neue Konzepte auf. Jeder Schritt reiht den nächsten selbst ein; ohne
    Einbettungsmodell entfallen beide `embed.run`.
  - **Zerlegen:** höchstens 25 Aussagen je Anfrage, jedes Paket sofort geschrieben. Eine Aussage, deren
    Antwort auch allein an `LLM_MAX_OUTPUT_TOKENS` abgeschnitten wird, wird erst unter einer höheren Grenze
    wieder gefragt.
  - **Verknüpfen:** die Gegenstände der Zerlegungen, die Titel der Themenknoten und die Inhaltsaussagen.
    Benennt ein Text genau ein bekanntes Konzept, geschieht das ohne Sprachmodell. Sonst wählt das Modell aus
    höchstens 40 Kandidaten (bestätigte Konzepte und die Vorschläge desselben Dokuments; Wörter und Vektoren
    finden sie gemeinsam) oder schlägt ein
    neues Konzept vor: zehn Texte je Anfrage, eine Anfrage nach der anderen, jede Antwort sofort geschrieben.
    Aus dem Operator und dem Inhalt einer Zerlegung, die sich an Lernende richtet, entsteht per Regel eine
    Kompetenz, auch wenn ein Mensch den Inhalt gewählt hat. Setzt jemand einen anderen Inhalt, ersetzt der
    nächste Lauf die Verknüpfung mit der alten Kompetenz; deren Vorschlag bleibt zur Prüfung stehen.
    Ein Bereichsknoten, dessen Titel im Dokument mindestens zweimal steht oder einen bestätigten Bereich
    benennt, wird vorab und ohne Sprachmodell mit diesem Bereich verknüpft (`cur:inArea`); eine
    Abschnittsnummer vor dem Titel („2.1“) zählt nicht mit.
  - **Berufe:** In Dokumenten der beruflichen Bildung liest `interpret.link` aus Fach und Titel jeder Spezifikation
    den Beruf, ohne Sprachmodell und nur mit geladener KldB: die längste Berufsbenennung des Verzeichnisses, die
    dort als ganze Wörter steht, gleich in welcher Form (männlich, weiblich oder beides wie „…er/-in“, „…frau/…mann“). Nennt die
    Stelle mehrere Berufe oder steht neben der Benennung ein Feld oder Wort, das sie nicht hat („… für Geräte“), bleibt
    sie offen; Wörter wie „Rahmenlehrplan“, „Klasse“ oder „Hessen“ zählen dabei nicht. Die Zahl
    steht im Protokoll des Workers und als `occupations_open` im Ergebnis des Laufs. Der Bezug ist ein
    Vorschlag; mit der ersten Bestätigung bekommt der Beruf seine IRI und wird dann wie ein Konzept mit ESCO
    verknüpft: mit einem Beruf aus den ISCO-Gruppen, zu denen der Schlüssel der KldB führt.
  - **Neuer Start:** Er fragt nur, was noch offen ist. Was Menschen entschieden haben, bleibt; was sie
    abgelehnt haben, kommt nicht wieder. Ob ein Text noch derselbe ist, sagt ein Hash, der Schreibweisen
    zusammenfasst (Groß- und Kleinschreibung, Umbrüche, Nummern davor) und auch „Maße“ und „Masse“: Wer das eine
    in das andere berichtigt, prüft die Verknüpfung selbst. Ein Text ohne Konzept wird erst nach einer Änderung des Textes, des
    Modells oder der Frage wieder gefragt, einer mit abgelehntem Konzept auch, sobald dieses wieder offen ist.
  - **Ende ohne Ergebnis:** beide Modellschritte mit `budget_exhausted`, `run_over_budget`, `model_refused`,
    `model_unanswered`, `answer_cut`, `prefix_too_long`, `model_not_configured`, `document_gone` oder
    `not_interpretable` (Import aus MEM-Schule); `interpret.run` auch mit `document_not_checked`, wo X5
    aussteht oder seit einer Bearbeitung geschuldet ist.
  - **Kosten:** `interpret.run` und `interpret.link` buchen auf das Kontingent des Eigentümers wie die
    Extraktion, unter den Zwecken `n1.decompose` und `n1.link`; ihre Rohantworten liegen unter
    `runs/<Lauf>/n1/`. `embed.run` rechnet auf der CPU und kostet keine Token.
    Vorher rechnet `docker compose -f deploy/docker-compose.yml exec -T worker python -m app.pipeline.estimate
    <Dokument-ID> --interpretation`, was beide fragen werden, ohne zu fragen oder zu schreiben. Die Grenze
    des Kontos (`token_limit`) gilt für alles, was es je verbraucht hat: Zu setzen ist sein `tokens_spent`
    plus `total.left_needed`, beides gewichtete Token (oben, „Kosten des Modells“). Darin sind volle
    Kandidatenlisten; vor der Zerlegung ist `link` hochgerechnet, und `assumptions` nennt, was noch nicht
    gemessen ist. Nicht darin sind Antworten, die an `LLM_MAX_OUTPUT_TOKENS` abgeschnitten oder wegen ihrer
    Form wiederholt werden: Als Reserve `one_always_cut_adds.charged` beider Jobs dazurechnen, das deckt je
    Job eine einzige Aussage oder einen einzigen Text, dessen Antwort immer abgeschnitten wird. Reicht auch
    das nicht, hält die Grenze den Job an, und ein neuer Start macht weiter. Beide Jobs enden vor ihrer ersten Anfrage mit `run_over_budget`, wo der Rest
    voraussichtlich nicht reicht (`EXTRACT_BUDGET_WATCH`); volle Listen rechnet diese Wacht nicht ein.
  - **Vorschläge** des Modells sieht, wer ihr Dokument mit Inhalt bearbeiten darf, die Redaktion alle; für alle
    sichtbar wird ein Konzept erst mit der Bestätigung. Was die Deutung dem Modellanbieter schickt und was
    nie, steht in `docs/uebergabe/anforderungen.md`, „Deutung einschalten“.
- Offene Fälle der Normdaten: `align.choose` lässt das Sprachmodell dort wählen, wo die Regeln von `align.run`
  in Wikidata oder ESCO Kandidaten, aber keinen eindeutigen Eintrag fanden; jede Wahl ist ein Vorschlag. Er fragt je Fall, Modell und
  Fassung der Frage einmal, zehn Fälle je Anfrage, und bucht auf das Konto, das ihn startet (Zweck `n2.choose`,
  Rohantworten unter `runs/<Lauf>/n2/`). Vorher rechnet `docker compose -f deploy/docker-compose.yml exec -T
  worker python -m app.pipeline.n2_reckoned <Konto-ID>`, was er fragen wird: Das Konto braucht `left_needed`
  übrig, sonst endet der Job vor der ersten Anfrage mit `run_over_budget`. Nennt `OPENAI_MODEL` des Workers ein
  anderes Modell als das der API, endet er ungefragt mit `other_model`.
  **Einleitungen der Wikipedia zuerst laden, dann `align.choose` starten** („Einleitungen der Wikipedia“ unten): Das Modell
  sieht von jedem Wikidata-Kandidaten den Anfang, und ein schon gefragter Fall wird nicht noch einmal gefragt, wenn
  sie später kommen.
  **Nach dem Update auf die Frage `n2/2`** gilt jeder offene Fall als ungefragt, auch einer aus ESCO: Der nächste Start fragt
  alle noch einmal und kostet entsprechend Token. Von selbst startet nichts; `n2_reckoned` rechnet es vorher aus.
- Metriken: `curricarta_llm_requests_total`, `curricarta_llm_tokens_total`, `curricarta_usage_reservations_total`.

Objektspeicher: `STORAGE_BACKEND` (`fs` | `s3`, Standard `fs`). Mit `fs` braucht der Speicher
`STORAGE_DIR` (für Entwicklung und einen einzelnen Knoten); im Cluster `s3` mit `S3_BUCKET`,
`S3_ENDPOINT_URL` (leer für AWS selbst), `S3_REGION` (Standard `us-east-1`) und den Schlüsseln
`S3_ACCESS_KEY`/`S3_SECRET_KEY` (beide oder keiner, auch als `*_FILE`; ohne sie nimmt boto3
seine Standardkette: `AWS_*`-Variablen, Web-Identity, die Rolle der Instanz). Wohin der Dienst
geht, sagt nur `S3_ENDPOINT_URL`: `AWS_ENDPOINT_URL` und ein `endpoint_url` in `~/.aws/config`
übergeht er. Beim Öffnen (beim Start von API und Worker) fragt der
Speicher einmal nach dem Bucket und bricht ab, wenn es ihn nicht gibt.
`python -m app.core.storage_bucket` legt den Bucket an, wo die Umgebung keinen mitbringt
(Compose).

### Güte messen

Ein Abnahmelauf und seine Messung in der Reihenfolge, in der der Betreiber sie fährt. Jeder Befehl
läuft im Worker, vom Wurzelverzeichnis aus. `-T` gehört dazu: Ohne es bekommt der Befehl ein
Terminal, und seine Meldungen (stderr) landen in den Daten (stdout), ein umgeleiteter Bogen oder
Bericht hielte Logzeilen. Ohne Compose läuft der Teil ab `python -m` im Verzeichnis `backend/`
(dort liegt der Ordner unten unter `../data/gold-local/`). In spitzen Klammern steht, was der
Betreiber einsetzt: `<Kennung>` ist der Name des Dokuments im Bericht (`a-z`, `0-9`, `-`, nie sein
Titel), `<Konto>` das Konto, unter dem gezogen und geurteilt wird. Eine Generalprobe ohne Modell und
ohne Netz fährt jeden dieser Befehle ab `python -m` Wort für Wort (`backend/tests/quality/test_rehearsal.py`).
Gemessen wird, bevor `RETENTION_RAW_ANSWERS_DAYS` (Standard 30 Tage) nach dem Lauf verstrichen ist –
danach hat das Aufräumen die Rohantworten aus dem Speicher genommen –, oder man hebt den Wert für die Zeit
der Messung an.

1. Schätzung vor dem Lauf; sie fragt nichts und schreibt nichts (siehe „Kosten des Modells“):

   ```sh
   docker compose -f deploy/docker-compose.yml exec -T worker python -m app.pipeline.estimate <Dokument-ID>
   ```

2. Budget und Lauf in den zwei Schritten, die „Wacht nach X2“ unter „Kosten des Modells“ beschreibt
   (mit ihren Voraussetzungen): Grenze setzen, den Lauf mit `POST /api/v1/documents/{id}/extraction`
   starten, nach `run_over_budget` die Schätzung aus Schritt 1 erneut laufen lassen, die Grenze
   anheben, neu starten. Endet er anders (`budget_exhausted`, eine Buchung weit über der Erwartung),
   anhalten und nicht nachlegen.
3. Was der Lauf gekostet hat, je Zweck, und ob die abgelegten Rohantworten dieselben Token melden wie
   die Buchung (`ledger_equals_raw`):

   ```sh
   docker compose -f deploy/docker-compose.yml exec -T worker python -m app.quality.usage_report <Dokument-ID> --label <Kennung> --raw
   ```

4. Stichproben ziehen: Aussagen und Blöcke. Die Ausgabe nennt die Nummer der Stichprobe (`sample`),
   die die folgenden Befehle als `<Aussagen-Stichprobe>` und `<Block-Stichprobe>` brauchen. Derselbe
   Seed zieht dieselbe Stichprobe; ein zweiter Aufruf zieht nichts neu.

   ```sh
   docker compose -f deploy/docker-compose.yml exec -T worker python -m app.quality.sample <Dokument-ID> --kind statement --label <Kennung> --account <Konto>
   docker compose -f deploy/docker-compose.yml exec -T worker python -m app.quality.sample <Dokument-ID> --kind block --label <Kennung> --account <Konto>
   ```

5. Urteilsbögen schreiben. `<Adresse>` ist die Adresse der Oberfläche; jede Zeile verweist auf ihre
   Stelle im Baum oder in der Blockansicht. Der Ordner muss bestehen (`mkdir -p data/gold-local`):

   ```sh
   docker compose -f deploy/docker-compose.yml exec -T worker python -m app.quality.sheet --sample <Aussagen-Stichprobe> --base-url <Adresse> > data/gold-local/<Kennung>-aussagen.csv
   docker compose -f deploy/docker-compose.yml exec -T worker python -m app.quality.sheet --sample <Block-Stichprobe> --base-url <Adresse> > data/gold-local/<Kennung>-bloecke.csv
   ```

6. Urteilen in der Tabellenkalkulation: je Aussage `verdict` (`correct`, `imprecise`, `wrong`) mit
   `reasons` aus der festen Liste, je Block `expected` (wie viele Aussagen er hält), `note` frei.
   `item`, `mark` und `shown` bleiben, wie der Bogen sie schrieb; gespeichert wird als CSV.
7. Urteile einlesen, je Bogen ganz oder gar nicht:

   ```sh
   docker compose -f deploy/docker-compose.yml exec -T worker python -m app.quality.judge --sample <Aussagen-Stichprobe> --account <Konto> < data/gold-local/<Kennung>-aussagen.csv
   docker compose -f deploy/docker-compose.yml exec -T worker python -m app.quality.judge --sample <Block-Stichprobe> --account <Konto> < data/gold-local/<Kennung>-bloecke.csv
   ```

8. Bericht: Präzision streng und weit, Falsch-Quote und Vollständigkeit, je Schicht und gepoolt:

   ```sh
   docker compose -f deploy/docker-compose.yml exec -T worker python -m app.quality.report --sample <Aussagen-Stichprobe> --sample <Block-Stichprobe>
   ```

9. Nach einer Änderung am Lesen der Antworten: die abgelegten Antworten von X4 neu lesen, ohne das
   Modell zu fragen, und den Bericht mit dem, was das Nachspielen von den Urteilen behält. Gemessen
   wird der Unterschied zwischen einem `--replayed` vor und einem nach der Änderung:

   ```sh
   docker compose -f deploy/docker-compose.yml exec -T worker python -m app.pipeline.replay <Dokument-ID>
   docker compose -f deploy/docker-compose.yml exec -T worker python -m app.quality.report --sample <Aussagen-Stichprobe> --sample <Block-Stichprobe> --replayed
   ```

10. Für ein aus MEM-Schule importiertes Dokument: die Trefferquote der Ankersuche, mit und ohne
    Titelei, aus dem Lauf des Imports. Ohne den Schalter liest der Befehl nur Datenbank und
    Objektspeicher, und nichts geht über das Netz; `--endpoint-counts` schickt eine einzige
    zusammengefasste Anfrage an den Endpunkt von MEM-Schule (`MEM_SPARQL_URL`), nur nach Zusage:

    ```sh
    docker compose -f deploy/docker-compose.yml exec -T worker python -m app.quality.mem_report <Dokument-ID> --label <Kennung>
    docker compose -f deploy/docker-compose.yml exec -T worker python -m app.quality.mem_report <Dokument-ID> --label <Kennung> --endpoint-counts
    ```

Urteilsbögen halten Wortlaute des Dokuments. Sie und jede Arbeitsmappe, als die eine
Tabellenkalkulation sie speichert, liegen nur unter `data/gold-local/`: Git und die Images lassen
den Ordner aus, und `app.quality.sheet` schreibt nur nach stdout. Leitet man ohne Compose in einem
Arbeitsbaum direkt in eine Datei um, weist er jede außerhalb des Ordners ab; hinter
`docker compose … exec -T` ist stdout eine Leitung, dort schreibt die Shell, wohin sie soll. Das
Repository schützt der Baumwächter (`backend/tests/quality/test_instance_data_guard.py`): Er lässt
keinen Bogen und keine Arbeitsmappe im Repository zu. Alle anderen Befehle geben nur
Zahlen, Raten, Kennungen und Codes aus, nie einen Wortlaut, ein Zitat oder eine Notiz; Nutzung,
Bericht, Nachspielen und MEM-Bericht prüfen das vor der Ausgabe und verweigern sonst
(`report_not_closed`). Exit-Code 1 heißt abgewiesen (die Meldung steht auf stderr), 2 falscher
Aufruf.

### Kandidatensuche messen

Zur Deutung gehört die Suche nach Konzepten, die ein Text meinen könnte. Wie gut sie findet, was Menschen
gewählt haben, sagt ein Bericht über ein oder mehrere Dokumente:

```sh
docker compose -f deploy/docker-compose.yml exec -T worker python -m app.quality.retrieval_report <Dokument-ID>
```

Er liest nur und sucht jeden Text mit einem bestätigten oder von Hand gesetzten Bezug neu. Je Variante der
Suche nennt er Recall@40 und nDCG@10 mit Fallzahl; ohne Fall steht ein Strich. Aussagekräftig ist die Gruppe
`free search` (von Hand gewählt): Einen bestätigten Vorschlag (`proposal confirmed`) hatte die Suche selbst
gemacht, er schönt den Wert. Bezüge, deren Text wie das Konzept heißt (`same label`), stehen gesondert, denn
für sie braucht es keine Suche. Ein Konzept, das jemand selbst vorgeschlagen und zugeordnet hat, zählt in keiner
Gruppe: Keine Suche hatte es gefunden, und weil es nach dem Text benannt ist, schönte es den Wert. Der Bericht nennt
nur die Zahl solcher Bezüge (`to concepts proposed by hand`). Wer das Konzept später für einen anderen Text findet, hat
gesucht: Dieser Bezug zählt. In einer Entwurfskopie lässt sich das nicht trennen: Dort bleiben alle übernommenen, von
Hand gesetzten Bezüge zu Konzepten außen vor, die im Dokument erst vorgeschlagen sind und von einer Person stammen
oder geändert wurden. Die frei gewählten Konzepte hat jemand über die Wortsuche gefunden, sie begünstigen also die
Variante `text`: Die Zahlen taugen nicht dazu, Wörter gegen Vektoren zu gewichten. Gleich lautende
Texte eines Dokuments zählen einmal; ein Dokument zusammen mit seiner Entwurfskopie weist der Bericht
ab. Dazu kommen die Verben, zu denen kein Operator-Lemma bekannt ist, mit ihrer
Häufigkeit; anderen Wortlaut gibt er nicht aus.

Wie gut die Verknüpfungen mit Wikidata, GND und ESCO vor der Redaktion bestanden, wie oft die Suche die von Hand
gesetzten Ziele findet und wie viele Konzepte verknüpft sind, sagt über den ganzen Bestand
`python -m app.quality.alignment_report`, ebenso im Container `worker`. Er liest nur und gibt allein Zählwerte
und Raten aus.

Ob die Suche in ESCO Vektoren braucht, sagt erst eine Stichprobe, die jemand von Hand verknüpft; wann sie zu ziehen
ist, steht unter dem Bericht. `python -m app.quality.alignment_report --sample 80` zieht sie: 80 Kompetenzen, zufällig aus
denen, die in ESCO offen sind (`open`, auch mit wartendem Vorschlag; den zu bestätigen zählt nicht als von Hand
gesetzt) oder keinen Kandidaten haben (`without`), Berufe nicht. Ausgegeben werden
als JSON nur ihre Nummern (`concepts`), die Größe beider Gruppen (`frame`) und der Startwert (`seed`), kein
Wortlaut. Mit `--seed <Startwert>` kommt dieselbe Stichprobe wieder, solange die Gruppen dieselben sind, und eine
größere beginnt mit der kleineren.

Ein Konzept ohne Kandidaten steht nicht auf der Seite „Verknüpfungen prüfen“. Die Redaktion öffnet die Konzepte der
Stichprobe daher über ihre Nummer (`/konzepte/<Nummer>`) und verknüpft sie dort von Hand. Über die API geht es auch:
`GET /api/v1/concepts/{id}/alignments` nennt Bezeichnung und Revision des Konzepts,
`GET /api/v1/authority/esco?q=…&kind=skill` sucht den Eintrag, `POST /api/v1/concepts/{id}/alignments` setzt ihn.

Wie lange die Suche nach Konzepten dauert, misst ein weiterer Befehl mit erfundenen Konzepten, Texten und Vektoren. Er
braucht eine eigene, neue Datenbank auf einem Testserver, mit Migration (`python -m app.db.migrate`) und
Vokabular (`python -m app.vocab.load`), und weist jede ab, die Dokumente, Konzepte, Konten oder
Quellen hält oder anders heißt als genannt. Er räumt nicht auf: Die Datenbank wird danach gelöscht. Aus `backend/`,
`DATABASE_URL` auf diese Datenbank:

```sh
python -m app.db.measure_candidates <Datenbank> --concepts 50000
```

Ausgegeben werden p50 und p95 je Variante mit der Zahl der Suchen (`--searches`, Standard 20, für zehn Texte
ein Fünftel davon): für einen kurzen Text, einen von rund 30 und einen von rund 100 Wörtern, für zehn kurze und
zehn gemischte zugleich. Daneben liegen Vorschläge und Vektoren anderer Dokumente (`--proposals`, `--others`,
Standard je das Doppelte der Konzepte). `--hnsw` baut dort danach einen Näherungsindex und vergleicht ihn mit
der exakten Suche; der Dienst selbst hat keinen.

Dasselbe für den Bestand, die Listen dahinter, die Suche im Wortlaut und die Freigabe in Reihe, mit erfundenen
Lehrplänen und unter denselben Bedingungen (eigene, neue Datenbank mit Migration und Vokabular, danach löschen):

```sh
python -m app.db.measure_map <Datenbank> --statements 100000
```

Ein Lehrplan hat 612 Aussagen in 60 Abschnitten; ein Fünftel ist nicht freigegeben, die Hälfte mit gesperrtem Wortlaut.
Der erste Schub von rund 20.000 Aussagen sagt im Log, wie lange der Rest dauert. Ausgegeben werden p50 und p95
je Abfrage, mit einer und mit acht Verbindungen zugleich (`--searches`, Standard 200, je Zeile), und der Platz der
Tabellen für die Landkarte. Liest die Suche für ein häufiges Wort mehr oder weniger Abschnitte als für ein
unbekanntes, endet der Befehl mit Exit-Code 1: Die Dauer verriete sonst, dass ein Wort an einer Stelle steht, die
jemand nicht lesen darf. Gemessene Werte: `docs/uebergabe/anforderungen.md`, „Deployment und Betrieb“.

### Compose

`deploy/docker-compose.yml` startet alles auf einem Rechner: PostgreSQL mit pgvector, MinIO
(Chainguard-Build), die einmaligen Schritte Bucket, Migration und Vokabular, je zwei API- und
Worker-Replicas und den Webserver davor. Vom Wurzelverzeichnis aus:

```bash
python deploy/make-secrets.py
(cd frontend && npm ci && npm run build)
docker compose -f deploy/docker-compose.yml up -d --build
```

Die App antwortet unter `http://127.0.0.1:18080`; sonst ist nichts am Host veröffentlicht. Der
Webserver reicht `/api` und die Spec an die API weiter (`deploy/nginx-api.conf`, nur in Compose
eingebunden); das Web-Image selbst antwortet dort mit 404, im Cluster routet der Ingress.
`deploy/make-secrets.py` schreibt die Geheimnisse als Dateien nach `deploy/secrets/` (nicht im
Repository, für alle Nutzer des Rechners lesbar, weil die Container unter anderen Nutzern
laufen; nur für Entwicklung). Ein vorhandenes Geheimnis bleibt stehen. Der erste Admin:
`docker compose -f deploy/docker-compose.yml run --rm migrate python -m app.bootstrap NAME`.
`down` hält die Daten, `down -v` löscht Datenbank und Objekte dieses Projekts (`curricarta`).
Liegen im Volume `curricarta_authority` von Hand kopierte Dateien (ESCO, „Normdaten“ unten), diese vorher sichern.
`.github/workflows/release.yml` veröffentlicht die Images nach `ghcr.io/<owner>/curricarta`, `…-web` und
`…-convert`: je Versions-Tag `vX.Y.Z` eines Commits von main unter `X.Y.Z`, je Lauf unter
`sha-<12 Zeichen des Commits>`, nie unter `latest`.

Jeder Dienst hat Grenzen (`tests/deploy/test_compose_limits.py`): Arbeitsspeicher (`mem_limit`: API 768m,
Worker 1g, Konverter 6g, Einbetter 2g, PostgreSQL 1g, MinIO 512m, Webserver 256m, die einmaligen Schritte 512m, das Holen
der Modelle je 1g, das Laden der Normdaten 1g), Prozesse und Threads (`pids_limit` 256, Konverter und Einbetter 512), `/tmp` als tmpfs mit fester Größe
(API, Worker und Einbetter 256m, Webserver 192m, Konverter 1g, sonst 64m) und rotierte Logs (`json-file`, 10 MB × 3).
Das tmpfs zählt zum Arbeitsspeicher des Containers: Die API hält dort die Uploads, die sie gleichzeitig
annimmt (`MAX_CONCURRENT_UPLOADS` × (`MAX_UPLOAD_MB` + 1) MiB), der Webserver puffert dort jeden Body ganz,
bevor er ihn weitergibt, und legt dort auch ab, was eine Antwort schneller bringt, als der Client sie nimmt
(Download einer Datei, Export); ein dritter großer Upload oder ein großer Download neben zwei Uploads kann am
Webserver scheitern, mit dessen Antwort statt der JSON-Form der API. Die Werte sind nicht unter Last gemessen; die des Konverters stützen
sich auf die Spitzen des Konverter-Workflows an kleinen Testdateien (Texterkennung `rss` 3.308 MiB), echte
Lehrpläne können mehr brauchen. Der Webserver begrenzt Anfragen an `/api/` je Client-Adresse auf 50 je
Sekunde mit Spitzen bis 100 (`limit_req` in `deploy/nginx-api.conf`, die Zone in `deploy/nginx.conf`) und
antwortet darüber mit 429 im Format von nginx, nicht der API; hinter einer gemeinsamen NAT-Adresse teilen sich
alle Clients diese Grenze. Unter Compose kommt jeder Client von derselben Adresse (der Port liegt nur auf
`127.0.0.1`, ebenso hinter einem Proxy auf dem Host): Dort gilt die Grenze für die ganze Instanz. Im Cluster setzt das Helm-Beispiel dafür `nginx.ingress.kubernetes.io/limit-rps`.

Konverter-Image (Paket 3b): dasselbe Image mit Docling, EasyOCR und torch ohne CUDA (rund 2 GB),
`docker build -f deploy/api.Dockerfile --build-arg VENV=convert -t curricarta-convert:local .`. Ohne Argument
entsteht weiter das API-Image ohne diese Pakete. Die Modelle liegen nicht im Image, sondern in einem
Volume unter `/models`, zusammen rund 600 MB: Layout, TableFormer und EasyOCR mit Deutsch.
`python -m app.conversion.fetch_models /models` lädt sie einmal im Konverter-Image (Hugging Face,
GitHub) und prüft jede Datei an Größe und SHA-256 (`app/conversion/models.py`); Exit-Code 0, 1 bei
einer Datei, die nicht stimmt, 2 bei falschem Aufruf. Zur Laufzeit fragt kein Teil Hugging Face
(`HF_HUB_OFFLINE=1`). Docling liest je acht Seiten auf einmal (rund 4 s je Seite auf vier Kernen,
Spitze rund 1,8 GB; gemessen mit Docling 2.117. Mit 2.150.1 zeigt der Lauf des Konverter-Workflows für
eine Testdatei von wenigen Seiten 1,2 GB belegten Speicher, mit Texterkennung 3,3 GB; Tempo und Spitze
auf echten Lehrplänen sind für 2.150 nicht neu gemessen).

Texterkennung (Paket 3b-2): Seiten ohne Textebene liest Docling mit EasyOCR (Deutsch) in einer eigenen
Pipeline, die erst lädt, wenn eine Datei solche Seiten hat; sie liest die Bilder der Seite und lässt eine
vorhandene Textebene stehen. Rund 16 s je Seite auf vier Kernen (gemessen 14–30 s), Spitze bis rund 5 GB
(gemessen 2,5–4,9 GB). 200 solcher Seiten brauchen rund eine Stunde: Der Konverter braucht dafür
`CONVERT_TIMEOUT_S=3600` (die Compose-Datei setzt es); mit dem Standard von 900 s enden mehr als rund 50
gescannte Seiten mit `timed_out`, und die übrigen Seiten einer Datei kommen hinzu. EasyOCR liefert Zeilen ohne
Schrift und Größe: Die Wörter teilen die Zeile nach Zeichen, die Größe der Zeile ist der Median der x-Höhen
ihrer Wörter im Seitenbild (`app/conversion/ocr_words.py`; Wort für Wort, da ein leicht schräger Scan eine
ganze Zeile zu hoch misst), fett ist keines. Eine Zeile nur aus Großbuchstaben misst ihre Versalhöhe und gilt
so als größer gesetzt, wie eine Überschrift in Versalien; eine Zeile ohne Buchstaben oder ohne messbare Tinte
nimmt das Maß ihrer Box. Die Umwandlung meldet die so gelesenen Seiten als Befund `ocr_read` mit dem Mittel
der Zeilensicherheit auf der unsichersten Seite. EasyOCR legt beim Start
einen Ordner an; das Image setzt ihn auf das tmpfs (`EASYOCR_MODULE_PATH=/tmp/easyocr`), da der Dienstnutzer
kein Zuhause hat und die Wurzel schreibgeschützt ist.

DOCX und HTML (Paket 3b-3): Docling liest sie ohne Modell und ohne Seiten in Bruchteilen einer Sekunde
(`app/conversion/docling_flow.py`). Gelesen wird nur der Rumpf – Kopf- und Fußzeilen eines DOCX, Navigation,
Kopf und Fuß einer HTML-Seite nicht –: Titel, Überschriften mit Ebene, Absätze mit Fett und Kursiv (ein
Absatz, ein Listenpunkt oder eine Überschrift, die Docling an fett gesetzten Wörtern teilt, wird wieder einer),
Listenpunkte mit ihrem Zeichen (eine nummerierte HTML-Liste gezählt), Tabellen mit Kopfzeile; ein Bild nicht,
seine Bildunterschrift schon. Grenzen: Text einer HTML-Seite vor ihrer ersten Überschrift liest Docling als
Kopf der Seite, er fehlt in den Blöcken (in einem DOCX nicht); ein Wort, dessen Teile verschieden gesetzt sind
(`Schüler<i>innen</i>`), steht getrennt, da Docling die Teile ohne ihre Leerzeichen übergibt. Die
Blöcke haben keinen Platz auf einer Seite (`bbox` null) und eine Größe aus der Struktur: Titel 22, Überschriften
der Ebenen 1–4 20/18/16/14, tiefere 13, Text 11; Überschriften gelten als fett. Seiten macht die Umwandlung
selbst (`app/conversion/flow.py`): Abschnitte von rund 3000 Zeichen, ohne einen Absatz zu teilen, ohne
gedruckte Seitenzahl; das meldet der Befund `flow_pages`. Eine Tabelle läuft zeilenweise über die Seiten
wie eine über Seiten verbundene Tabelle eines PDFs, ihre Zellen auf ihren Seiten; eine Zelle wiegt ihre Zeichen
und eins, auch eine leere. Diese Seiten zählen wie die eines PDFs für `MAX_PDF_PAGES`, `too_dense` (ein Absatz
oder eine Tabellenzeile über 100.000 Zeichen) und das Seitenkontingent; ein Anker des Kern-Exports nennt sie
als `cur:pageStart` (offene Frage: die Form verlangt eine Seite, der Kern nennt sie „PDF-Seite“). Text, den die Datei
ihren Lesern verbirgt – der klassische Weg, ein Modell zu lenken –, kommt vorher heraus und wird gezählt
(`text_dropped` mit Grund `hidden` oder `tiny`, ohne Seiten): im DOCX ausgeblendete Läufe und solche unter 1 pt,
nach Lauf, Zeichen- und Absatzvorlage samt Erbe und Dokumentvorgabe, im Haupttext, in Fuß- und Endnoten, die
Teile so gefunden, wie Word sie über die Beziehungen des Pakets findet (`app/conversion/docx_hidden.py`); in
HTML Elemente mit `hidden` oder `aria-hidden`, `<template>`, ein nicht geöffneter `<dialog>` (ein Hinweis, den
erst ein Klick zeigt), ein eigener Stil mit `display:none`, `visibility:hidden`, Schriftgröße oder Deckkraft 0
und Klassen, die eine Regel eines `<style>`-Blocks für den Bildschirm so verbirgt – auch in `@media screen`,
nach dem letzten Wort und `!important` (`app/conversion/html_hidden.py`, `html_styles.py`; Docling überspringt
sie dann); eine Deckkraft unter 0,1 und eine Schrift unter 1 px oder 1 pt zählen wie 0. Ein Element mit
Schriftgröße 0 oder unsichtbar verbirgt seinen Text und den der Elemente darin, außer wo eines sich wieder
sichtbar setzt; eine relative Größe (`1em`, `100%`, `inherit`) erbt die 0. Doclings Parser (bs4 über
html.parser) baut eine Seite anders als ein Browser – ein `<div/>` schließt er sofort, offen gelassene Absätze,
Listenpunkte und Zellen beendet er nicht, ein Endtag außerhalb seines Bereichs schließt bei ihm doch, SVG und
MathML liest er wie HTML –, und darüber kam verborgener Text durch. Die Umwandlung baut die Seite deshalb mit
der Baumkonstruktion des HTML-Standards (html5rdf, die von rdflib schon mitgebrachte Fassung von html5lib;
`app/conversion/html_tree.py`), lässt das Verborgene weg – auch, was kein Browser darstellt: Ersatzinhalt von
Frames, Video, Audio und Canvas, `<datalist>`, `<rp>`, Titel und Definitionen von Zeichnungen, Annotationen von
Formeln – und schreibt den Rest neu, jedes Element mit seinem Endtag, jedes Attribut einmal, ohne Stile,
`aria-hidden`, Feldnamen und Passwörter, ohne Skripte, Kommentare und Angaben einer anderen Kodierung, in UTF-8
mit Byte-Order-Mark; Docling liest diesen Baum. Zwei Lücken von html5lib schließt die Umwandlung selbst:
Der Inhalt eines `<template>` fällt vor dem Bauen weg (gezählt), und die Seite wird wie im Browser mit
Skripten gebaut, ein `<noscript>` ist also Text, der wegfällt. Zeichen einer Zeichnung außerhalb ihrer
Textelemente und ein MathML-`<mphantom>` gelten als verborgen, `<xmp>` wird als `<pre>` geschrieben. Unter einem unsichtbaren Element fallen auch Bilder und
Felder weg, deren Alternativtext oder Wert Docling als Text läse. Eine Seite, die tiefer als 512 Ebenen schachtelt,
endet mit `unreadable` (Doclings Lesen scheitert wenig tiefer). Nicht erkannt werden Text in Hintergrundfarbe, aus dem Bild geschobener,
von einem verlinkten Stylesheet verborgener und für Screenreader gedachter (`sr-only`), im DOCX das Verbergen
durch eine Tabellenvorlage, und arabischer oder hebräischer Text ohne Markierung als komplexe Schrift wird
nach `w:sz` statt `w:szCs` bemessen. Ein DOCX in Strict Office Open XML endet mit `unreadable` (Docling liest
es mit umgeschriebenen Namensräumen, die die Bereinigung nicht sieht). Ein DOCX ohne Hauptteil, mit Dokumenttyp oder Entitäten, die Word nie schreibt, und
eine HTML-Seite, die Docling nicht ganz liest, enden mit `unreadable`. Eine HTML-Seite lädt nichts nach: keine Bilder,
Stylesheets oder Frames, von fern wie vom Datenträger, und sie wird nicht gerendert.
Eine per Adresse geholte Seite, deren Adresse keinen Dateityp nennt (`…/fachlehrplan/realschule/10/biologie`,
`index.php`), gilt als HTML-Seite, wo der Server `text/html` sagt und sie in UTF-8 steht (`answer_name` in
`app/sources/filetype.py`); Endungen von Seitenskripten (`.php`, `.aspx` …) nennen keinen Typ. Eine Adresse, die
einen anderen Typ nennt – eine PDF, ein `.doc` – und eine Seite liefert oder auf eine ohne Typ weiterleitet (eine
Anmeldung, eine Fehlerseite), bleibt `unsupported_type`; leitet sie auf eine `.html`-Adresse weiter, gilt diese.

Die Docling-Tests (`tests/conversion/test_docling_e2e.py`) laufen nur, wo Docling und die Modelle liegen,
und werden sonst übersprungen – mit `CURRICARTA_REQUIRE_DOCLING=1` scheitern sie stattdessen.
Der Workflow `.github/workflows/converter.yml` baut das Image, holt die Modelle und startet den Dienst mit
dem Konverter wie unten beschrieben (der Block wörtlich) und führt diese Tests im Image aus, ohne Netz und
mit schreibgeschützter Wurzel, dazu die des Einbettungsmodells (`tests/embedding/test_moz.py`) an einem
Zwergmodell, das sie selbst erzeugen. Er läuft auf main und in Pull Requests, wo sich ändert, woraus der Konverter
gebaut wird oder was er ausführt (Pfadfilter in der Datei), sonst von Hand; jeder Lauf lädt rund 2 GB
Pakete und 600 MB Modelle.

In Compose bringt `deploy/docker-compose.converter.yml`, über die Hauptdatei gelegt, den Dienst
`converter` (Worker des Konverter-Images mit `WORKER_KINDS=source.convert_docling`,
`CONVERT_TIMEOUT_S=3600`, Modelle schreibgeschützt aus dem Volume `models`) und lässt API und Worker Docling
zuerst anbieten (`CONVERSION_ENGINES=docling,pdfplumber`, bei beiden gleich: Der Worker beginnt die
Umwandlungen eines Stapels). Was ein Start sonst noch liest, die Grenzen je Minute etwa, gilt ebenso für beide
und gehört an eine Stelle, in Compose nach `x-app` (`docs/uebergabe/konfiguration.md`, „Für einen
Cluster“); wie viele Jobs alle Stapel zugleich haben, sagt `BATCH_JOBS_AT_ONCE`, höchstens die Zahl der Worker
weniger einen. Ohne die Datei bietet sie nur pdfplumber an,
und kein Docling-Job wartet auf einen Worker, den es nicht gibt. Die API startet erst, wenn der
Konverter gesund ist (`depends_on … service_healthy`): Fehlen seine Modelle, endet er beim Start, und `up`
bricht ab, statt eine API anzubieten, deren Docling-Aufträge niemand nimmt – ohne gesunden Konverter
startet so auch pdfplumber nicht, die Datei ist dann wegzulassen. Einmalig bauen und die Modelle holen,
dann starten:

```bash
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.converter.yml build converter
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.converter.yml run --rm models
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.converter.yml up -d
```

Der Dienst `models` (Profil `models`, startet nie mit `up`) ist der einzige, der Hugging Face fragen
darf (`HF_HUB_OFFLINE=0`); er schreibt dessen Verwaltungsdateien auf das tmpfs (`HF_HOME=/tmp/huggingface`,
ohne hf-xet), da die Wurzel schreibgeschützt ist und der Dienstnutzer kein Zuhause hat. Läuft er erneut,
prüft er nur (Größe und SHA-256) und lädt, was fehlt oder abweicht.

Der Einbetter (`embedder`, Profil `interpretation`) rechnet die Vektoren der Deutung: ein zweiter Worker des
Konverter-Images, nur für `embed.run`, ohne Pepper und ohne Schlüssel des Sprachmodells. Ohne das Profil startet
er nicht, und nichts ändert sich. Zum Einschalten:

1. Erst den Konverter einrichten wie oben, samt `run --rm models`: `up` startet auch ihn, und die API wartet auf ihn.
2. In `deploy/docker-compose.yml` unter `x-app` die beiden Zeilen `INTERPRETATION_ENABLED` und `EMBEDDING_MODELS`
   einkommentieren. Sie gelten für API und Worker; der Einbetter hat dieselben Werte in seiner Datei.
3. Das Konverter-Image neu bauen (ein älteres kennt die Einbettung nicht), einmal das Modell `moz` holen
   (rund 125 MB, nach `/models/embedding/moz` im selben Volume) und mit dem Profil starten:

```bash
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.converter.yml build converter
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.converter.yml run --rm embedding-models
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.converter.yml --profile interpretation up -d
```

`moz` ist [Mozilla/moz-embeddings-de-en](https://huggingface.co/Mozilla/moz-embeddings-de-en) (Lizenz MIT, rund
125 MB, 256 Dimensionen). Es kennt nur Deutsch und Englisch; für Texte in anderen Sprachen sagen seine Vektoren
wenig. Es liest von einem Text höchstens 256 Token, was darüber hinausgeht, wird abgeschnitten.

Von da an braucht jedes `up`, `stop` und `down` das Profil: Ein `up` ohne es lässt einen alten Einbetter
weiterlaufen. Wer es nicht jedes Mal nennen will, setzt `COMPOSE_PROFILES=interpretation` in der Shell oder in
`deploy/.env` (Compose liest die Datei neben der ersten `-f`-Datei, nicht die im Wurzelverzeichnis).

Beim Start liest der Einbetter alle Modelldateien und vergleicht ihre SHA-256, bevor `/health` antwortet; fehlt
eine oder weicht sie ab, endet er und nennt sie im Log. Der Ordner trägt keine Version, und verglichen wird nur
dann. Bringt ein neuer Stand ein anderes Modell, in dieser Reihenfolge – das alte Image bestätigte sonst die alten
Dateien, und `start` statt `up` nähme den alten Container mit dem alten Image:

```bash
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.converter.yml build converter
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.converter.yml --profile interpretation stop embedder
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.converter.yml run --rm embedding-models
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.converter.yml --profile interpretation up -d --build
```

Ein neues Modell heißt neue Vektoren: Verglichen wird nur innerhalb einer Version, die alten zählen nicht mehr.
Der nächste Start der Deutung eines Dokuments rechnet seine Texte und alle Konzepte neu, ohne das Sprachmodell
dafür zu fragen; bis dahin findet die Wortsuche die Kandidaten. Die Vektoren der alten Version nimmt
`python -m app.retention`, sobald der neue Einbetter gerechnet hat und der alte sieben Tage nichts mehr.

Ältere Stände hatten ein zweites Modell, `m2v`. Wer es noch in `EMBEDDING_MODELS` nennt, setzt zusammen mit dem
neuen Stand überall `moz` (API, Worker, Einbetter): Mit `m2v` startet dort keiner davon, und der alte Stand nimmt
`moz` allein nicht an. Fehlen die Dateien von `moz`, holt sie der Ablauf oben. Migration 0047 löscht die Vektoren
von `m2v`; Bezüge und Vorschläge bleiben. Wo noch keine von `moz` stehen, findet die Wortsuche die Kandidaten, bis
die Deutung des Dokuments wieder läuft. Den Ordner `/models/embedding/m2v` im Volume liest der neue Stand nicht mehr.
Von Hand löschen erst, wenn kein Weg zurück mehr gewünscht ist: Der Einbetter des alten Stands startet mit `m2v` nur,
wenn dessen Dateien da sind. Ohne sie bleibt `EMBEDDING_MODELS` auf dem Weg zurück leer
(`docs/uebergabe/sicherung.md`, „Rollback“).

Zum Ausschalten den Einbetter anhalten und die beiden Zeilen wieder auskommentieren, dann `up -d` ohne das Profil.
Ein wartender `embed.run` bleibt dabei offen, und sein Dokument lässt sich nicht löschen, bis jemand den Job
abbricht. Gemessen im Image mit zwei Kernen: 1.000 lange Texte
brauchen 296 s, 1.000 übliche 68 s; der Kindprozess belegt höchstens 778 MiB.

### Normdaten

Von den Abzügen bis zur bestätigten Verknüpfung, in dieser Reihenfolge:

1. `INTERPRETATION_ENABLED: "true"` und `IRI_BASE` setzen; ohne die Basis lassen sich Konzepte und Berufe nicht bestätigen.
2. Die Normdaten holen und laden (unten). Die KldB muss geladen sein, **bevor** ein Dokument der beruflichen Bildung
   gedeutet wird; sonst danach die Deutung noch einmal starten.
3. Das Dokument deuten: auf seiner Seite, Abschnitt „Deutung“.
4. Konzepte bestätigen („Konzepte prüfen“, `/konzepte`), den Beruf im Abschnitt „Beruf“ auf der Seite des Dokuments.
5. Unter „Verknüpfungen prüfen“ (`/verknuepfungen`) den Lauf nach Regeln starten und über die Vorschläge entscheiden. Was erst
   nach einem Lauf bestätigt wird, auch ein Beruf für ESCO, braucht einen weiteren. Ein einzelnes Konzept lässt sich auch
   ohne Lauf auf seiner Seite (`/konzepte/{id}`) von Hand verknüpfen; unter „Konzepte prüfen“ führt nach dem
   Bestätigen ein Link dorthin.

Wikidata, GND, ESCO und KldB liegen als geprüfte Abzüge in der eigenen Datenbank; zur Anfragezeit fragt der Dienst
keine der Quellen. Zwei Befehle bringen sie dorthin, beide vom Betreiber gestartet, nie von `up`:

- `python -m app.authority.fetch <Ordner> [wikidata] [gnd] [esco] [kldb] [wikipedia]` holt die Dateien, die
  `backend/app/authority/files.py` festlegt, und prüft Größe und SHA-256; mit Netz, ohne Datenbank und ohne
  Geheimnis. Was schon stimmt, holt er nicht noch einmal. Exit-Code 0, 1 bei einer Datei, die fehlt oder
  abweicht, 2 bei falschem Aufruf.
- `python -m app.authority.load <Ordner> [wikidata] [gnd] [esco] [kldb] [wikipedia]` liest sie in die Datenbank und tauscht den
  Stand je Quelle in einer Transaktion; ohne Netz. Scheitert eine Quelle, bleibt ihr alter Stand, und die übrigen
  laden. Ausgabe: eine JSON-Zeile mit Zählwerten; Exit-Code 0, 1 bei einem Fehler, 2 bei falschem Aufruf, 3, wenn
  schon ein Laden läuft.

Festgelegt sind Wikidata (Abzug der deutschen Wikipedia vom 01.12.2026), GND (13.10.2026) und KldB (Fassung 2020,
Berufsbenennungen vom 01.01.2026), zusammen rund 500 MB; ESCO noch nicht. Freiwillig und eigens zu nennen sind die
Einleitungen der Wikipedia (`wikipedia`, eigener Abschnitt unten). Die Adressen gelten nicht für immer:
Wikimedia hält einen Abzug rund acht Monate, DNB und BA nur die jeweils jüngste Fassung. Danach scheitert der Abruf,
mit 404 oder, wo die Adresse keine Fassung nennt (BA), weil die Datei dort eine andere ist als die festgelegte. Darum
die festgelegten Dateien aufheben (Volume `authority`), denn von Hand kopiert zählen nur genau diese. Wer sie nicht
mehr hat, nennt in beiden Befehlen nur die übrigen Quellen oder legt eine neuere Fassung selbst fest (`--pins`, unten).

Platz: neben den Dateien braucht PostgreSQL für diese drei Quellen 1,7 GB, ab dem ersten Tausch dauerhaft 3,4 GB, dazu
während des Ladens bis zu 1 GB WAL.

Beide nennen die Quellen, die man will, und dieselben; ohne Namen gelten alle, die `files.py` festlegt, außer
`wikipedia`. Eine genannte, aber nicht festgelegte Quelle endet mit 1, ohne Alarm; eine festgelegte, deren Dateien beim Laden fehlen,
gilt als gescheitert und schlägt Alarm. Wer etwa ohne ESCO auskommt, nennt es also nicht:

```bash
docker compose -f deploy/docker-compose.yml --profile authority run --rm -T authority-fetch python -m app.authority.fetch /authority wikidata gnd kldb
docker compose -f deploy/docker-compose.yml --profile authority run --rm -T authority-load python -m app.authority.load /authority wikidata gnd kldb
```

Das API-Image muss dafür aktuell sein (`build api`): Ein älteres kennt die Befehle nicht, und ein
Volume, das es zuerst einhängte, gehört root: Der Abruf darf dann nicht schreiben (`PermissionError`). Dann das
Image neu bauen, das leere Volume entfernen (`docker volume rm curricarta_authority`) und noch einmal abrufen.

ESCO gibt seine Dateien nur nach einer Anmeldung per E-Mail heraus; mit `esco` aufgerufen, nennt der Abruf sie und
endet mit 1, solange sie fehlen. Sie kommen von Hand in das Volume, unter den Namen aus `files.py`, danach läuft der Abruf
noch einmal und prüft sie (unter Git Bash vorher `export MSYS_NO_PATHCONV=1`):

```bash
docker compose -f deploy/docker-compose.yml --profile authority run --rm -T -v "<Ordner, absolut>:/mnt:ro" authority-fetch cp -r /mnt/. /authority/
```

Danach steht `esco` in beiden Befehlen mit. Ebenso kommen alle Dateien ohne Netz hinein.

**Eine andere Fassung festlegen, ohne ein neues Release:** Beide Befehle nehmen `--pins <Datei.json>`. Eine Quelle darin
ersetzt die aus `files.py` ganz, die übrigen bleiben. Das Beispiel ist erfunden:

```json
{
  "gnd": {
    "version": "20261117",
    "released_on": "2026-11-17",
    "files": [
      {
        "path": "gnd-20261117/sachbegriff.ttl.gz",
        "size": 1234567,
        "sha256": "0000000000000000000000000000000000000000000000000000000000000001",
        "url": "https://dumps.example.org/sachbegriff_20261117.ttl.gz"
      },
      {
        "path": "gnd-20261117/geografikum.ttl.gz",
        "size": 2345678,
        "sha256": "0000000000000000000000000000000000000000000000000000000000000002",
        "url": "https://dumps.example.org/geografikum_20261117.ttl.gz"
      }
    ]
  }
}
```

- Alle Felder sind Pflicht, nur `url` nicht: Ohne sie kommt die Datei von Hand. Größe in Bytes, SHA-256 klein geschrieben,
  Adresse mit `https://`, `released_on` kein Tag in der Zukunft. Stimmt etwas nicht, enden beide Befehle
  mit 2 und nennen das Feld, bevor etwas geholt oder gelesen wird.
- Am Dateinamen erkennt der Leser die Datei: Er enthält `-page_props.` und `-page.` (Wikidata), `sachbegriff` und
  `geografikum` (GND), oder er lautet `systematic.xlsx`, `names.xlsx`, `key-isco08.xlsx` (KldB). Ein eigener Ordner je
  Fassung lässt die alten Dateien stehen.
- Die Liste bestimmt, was das Laden für echt hält. Sie liegt darum außerhalb des Volumes, in das der Abruf schreibt, und
  wird nur lesend eingehängt. Beide Befehle bekommen dieselbe, auch bei jedem späteren Lauf, bis `files.py` eine
  neuere Fassung nennt. Fehlt sie dem Laden, bleibt der neuere Stand in der Datenbank: Warnung, Ausgang `kept`,
  Exit-Code 0; zurück zum älteren führt nur `--again` mit dem Namen der Quelle. Einen anderen Stand mit
  demselben Tag ersetzt das Laden ohne Warnung. Der Abruf kennt die Datenbank nicht: Er holt ohne die Liste die
  älteren Dateien, oder er endet mit 1, wenn es sie nicht mehr gibt. Unter Git Bash vorher
  `export MSYS_NO_PATHCONV=1`; in Helm: `deploy/helm-values.example.yaml`:

```bash
docker compose -f deploy/docker-compose.yml --profile authority run --rm -T -v "<Datei, absolut>:/pins.json:ro" authority-fetch python -m app.authority.fetch /authority wikidata gnd kldb --pins /pins.json
docker compose -f deploy/docker-compose.yml --profile authority run --rm -T -v "<Datei, absolut>:/pins.json:ro" authority-load python -m app.authority.load /authority wikidata gnd kldb --pins /pins.json
```

Woher Größe und Prüfsumme je Quelle kommen: `docs/uebergabe/anforderungen.md`, „Normdaten“. Nach dem Laden einer neuen KldB sagt
das Log, wie viele Blätter jeder Datei gelesen wurden: Weniger als gedacht heißt, dass ein Blatt einen anderen Tabellenkopf hat.

- **Zu ruhiger Zeit laden:** Je Quelle ist es eine lange Transaktion; bis sie endet, gibt VACUUM nichts frei,
  was inzwischen gelöscht oder überschrieben wurde. Es braucht eine direkte Verbindung zu PostgreSQL, keinen Pooler
  im Transaktionsmodus (`docs/uebergabe/konfiguration.md`).
- **Die Dateien behalten:** Auch ein Laden, das nichts ändert, vergleicht sie. Sind sie gelöscht, endet es mit
  `failed`, und `CurricartaAuthorityLoadFailed` schlägt an, obwohl der Stand gut ist. Wer den Platz braucht, löscht
  sie und startet das Laden bis zur nächsten Fassung nicht mehr.
- **Dieselben Dateien neu laden**, etwa nach einem Update mit verbessertem Leser: `--again` mit dem Namen der Quelle
  (`… python -m app.authority.load /authority --again gnd`); ohne einen Namen ist der Aufruf falsch. Eine geänderte
  Fassung oder ein geändertes Datum in `files.py` lädt von selbst neu, ein früheres
  Datum als das des geladenen Standes nicht.
- **Verschwindet der Rechner** eines Ladens, bleibt die Sperre rund 60 s, bis der Server es bemerkt; so lange endet
  jedes weitere mit 3. Bricht nur die Verbindung zur Datenbank ab, steht `failed` im Exit-Code und im Log, nicht
  in der Datenbank, und kein Alarm meldet es.

Alarme, Volumes und der CronJob für den Cluster: `docs/uebergabe/anforderungen.md`; was eine Sicherung auslassen darf:
`docs/uebergabe/sicherung.md`.

Quellen: „This service uses the ESCO classification of the European Commission.“ KldB: © Statistik der Bundesagentur
für Arbeit, <https://statistik.arbeitsagentur.de/>. GND (Deutsche Nationalbibliothek) und Wikidata: CC0 1.0. Keine
dieser Daten liegt im Repository oder in einem Image; Bedingungen und Adressen nennt [NOTICE](NOTICE).

#### Einleitungen der Wikipedia

Freiwillig: Neben einem Wikidata-Eintrag steht dann, wovon sein Artikel in der deutschsprachigen Wikipedia handelt, für die
Redaktion beim Entscheiden und für alle auf der Seite des Konzepts. Auch das Sprachmodell sieht bei `align.choose` den Anfang.
**Wer sie nicht will, lässt diesen Abschnitt aus.** Beide Befehle nehmen `wikipedia` nur, wo man es nennt oder eine eigene
Liste (`--pins`) es enthält; ohne Namen lassen sie es aus, auch nach einem Update, und kein Alarm meldet, dass es fehlt.

**Holen und laden.** Vorher das API-Image bauen (`docker compose -f deploy/docker-compose.yml build api`) und die Migration
laufen lassen (`run --rm migrate`). Laden zu ruhiger Zeit wie die anderen Quellen, und bevor `align.choose` läuft. Unter Git
Bash vorher `export MSYS_NO_PATHCONV=1`:

```bash
docker compose -f deploy/docker-compose.yml --profile authority run --rm -T authority-fetch python -m app.authority.fetch /authority wikipedia
docker compose -f deploy/docker-compose.yml --profile authority run --rm -T authority-load python -m app.authority.load /authority wikipedia
```

- Der erste Befehl holt rund 505 MB in 20 Teilen, ohne Konto und ohne Token, und prüft Größe und SHA-256. Es ist der fertige
  Auszug aus dem Suchabzug vom 20.12.2026, veröffentlicht unter
  <https://huggingface.co/datasets/JanSchachtschabel/wikipedia-de-einleitungen>; `files.py` nennt den genauen Commit.
  Bricht er ab, holt derselbe Aufruf nur, was noch fehlt.
- Firewall, alles Port 443: `huggingface.co` und der Host, zu dem es weiterleitet, am 25.12.2026 `us.aws.cdn.hf.co`.
  Hugging Face nennt daneben `us.gcp.cdn.hf.co`, `cdn-lfs-us-1.hf.co` und `cdn-lfs-eu-1.hf.co`, behält sich Änderungen vor und
  rät, `huggingface.co` und `hf.co` mit allen Subdomains freizugeben
  ([Liste](https://huggingface.co/docs/hub/models-downloading#downloading-behind-a-proxy-or-firewall)). Dem Abruf ist der
  Host gleich: Was gilt, entscheidet die Prüfsumme.
- Das Laden, gemessen am 25.12.2026: 6 bis 8 Minuten (unter fremder Last bis 22), 347 MB Spitze, 2,75 Mio. Einträge;
  PostgreSQL wuchs um 1,06 GB. Beim zweiten Laden liegen beide Stände nebeneinander, also noch einmal so viel.
- Liegt der Auszug schon im Volume, selbst hergestellt oder von Hand kopiert (Ordner `wikipedia/20261220`), prüft der erste
  Befehl ihn nur, ohne Netz. Weicht er ab, etwa weil eine andere Fassung der App ihn hergestellt hat, holt er die Dateien neu
  und überschreibt sie: Wer seinen eigenen behalten will, nennt `--pins` mit der eigenen Liste.
- Im Cluster kommt `wikipedia` in beide Befehle von `authorityLoad` (`deploy/helm-values.example.yaml`).

**Der andere Weg: selbst aus dem Abzug**, für einen neueren Tag oder ohne Hugging Face. Er liest 12 GB und braucht eine eigene
Liste (`--pins`), die den festgelegten Auszug ersetzt.

**1. Tag wählen.** Unter <https://dumps.wikimedia.org/other/cirrus_search_index/> liegt je Tag ein Ordner, rund vier Wochen
lang. Einen nehmen, dessen Ordner `index_name=dewiki_content` die Datei `_SUCCESS` enthält, und dort die Teile
`…-00000.json.bz2` bis zum letzten zählen (am 20.12.2026 waren es 20).

**2. Auszug herstellen.** Auch hier vorher Image und Migration wie oben: Ein älteres Image kennt den Befehl nicht und endet mit
1, was die Schleife fünfmal wiederholt.

12 GB laufen durch und werden nicht aufgehoben; im Volume bleiben rund 505 MB. Gemessen am
25.12.2026 mit dem Abzug vom 20.12.2026: 1 h 25 min an einem Hausanschluss, rund eine Stunde Rechenzeit eines Kerns, 82 MB
Spitze, 2,78 von 3,17 Mio. Artikeln mit Einleitung. Der Befehl braucht keinen Zugang zur Datenbank. Unter Git Bash vorher
`export MSYS_NO_PATHCONV=1`:

```bash
day=20261220   # der gewählte Tag, JJJJMMTT
for try in 1 2 3 4 5; do
  docker compose -f deploy/docker-compose.yml --profile authority run --rm -T authority-intros python -m app.authority.intros /authority "$day" > "wikipedia-$day.new"
  code=$?
  [ "$code" -eq 1 ] || break
  sleep 300
done
if [ "$code" -eq 0 ]; then mv "wikipedia-$day.new" "wikipedia-$day.json"; else echo "Exit-Code $code: keine Liste"; fi
```

- Exit-Code 0: Alle Teile sind da, und `wikipedia-<Tag>.json` ist die Liste für `--pins`. 1: Netz, Server oder ein beschädigter
  Teil; derselbe Aufruf macht hinter den fertigen Teilen weiter, darum die Schleife. 2: falscher Aufruf. 3: Noch
  ein Versuch hilft nicht (Abzug unfertig oder verschwunden, anderer Aufbau, Platte voll); das Log sagt, was es war. 137: Die Speichergrenze (512 MB) hat den Befehl beendet;
  Grenze in der Compose-Datei anheben, derselbe Aufruf macht weiter.
- Das Log nennt am Ende die Zahl der Teile: Sie muss die aus Schritt 1 sein.
- Die Liste gehört nie in das Volume, denn sie bestimmt, was das Laden für echt hält. Windows PowerShell 5.1 schreibt mit `>`
  UTF-16, das `--pins` ablehnt: dort Git Bash nehmen.
- Nicht zwei Aufrufe zugleich für denselben Ordner.
- Im Cluster ist es der Job `authorityIntros` (`deploy/helm-values.example.yaml`). Sein Log enthält auch die Liste:
  `kubectl logs -l job-name=<Job> --tail=-1 | sed -n '/^{$/,/^}$/p' > wikipedia-<Tag>.json`

**3. Laden** mit dieser Liste, sonst wie oben:

```bash
docker compose -f deploy/docker-compose.yml --profile authority run --rm -T -v "<Liste, absolut>:/pins.json:ro" authority-load python -m app.authority.load /authority wikipedia --pins /pins.json
```

Dieselbe Liste gehört zu jedem späteren Abruf und Laden, das `wikipedia` nennt: Ohne sie gilt der festgelegte Auszug. Einen
neueren geladenen Stand lässt das Laden dann stehen (`kept`), einen älteren oder einen vom
selben Tag ersetzt es. Wer die Quelle weglässt, berührt sie nicht.

**4. Selbst hergestellten Auszug und Liste aufheben**, zusammen und außerhalb des Rechners: Nach vier Wochen
kann niemand sie noch einmal herstellen, und ein Laden auf einem neuen Rechner braucht beide.

```bash
day=20261220   # der geholte Tag
docker compose -f deploy/docker-compose.yml --profile authority run --rm -T authority-intros tar -c -C /authority "wikipedia/$day" > "wikipedia-$day.tar"
tar -tf "wikipedia-$day.tar"
```

Die letzte Zeile muss jeden Teil zweimal nennen (`.json` und `.jsonl.gz`) und ohne Fehler enden, sonst ist das Archiv
abgebrochen. Unter Git Bash gilt auch hier und unten `export MSYS_NO_PATHCONV=1`.

Zurück in ein leeres Volume:

```bash
day=20261220
docker compose -f deploy/docker-compose.yml --profile authority run --rm -T authority-intros tar -x -C /authority < "wikipedia-$day.tar"
```

**Neuer Stand:** ein Release, das einen neueren Auszug festlegt, dann die beiden ersten Befehle noch einmal; oder selbst aus
einem neueren Abzug. `CurricartaAuthorityStale` erinnert nach 400 Tagen. Er ändert, was
angezeigt wird, und lässt keinen Fall noch einmal fragen. Der alte Auszug bleibt im Volume, je Tag rund 505 MB. Dieser Befehl
zeigt, welche älter sind als der geladene Tag, den er aus der Datenbank liest: Ein geholter, noch nicht geladener zählt nicht,
und ohne geladenen zeigt und löscht er nichts. Stimmt die Liste, denselben Befehl noch einmal mit `rm` dahinter, dann
löscht er sie. Vorher aufheben, was noch gebraucht wird (Schritt 4):

```bash
# der geladene Tag: Er und neuere bleiben
day=$(docker compose -f deploy/docker-compose.yml exec -T postgres psql -U curricarta -d curricarta -At -c "SELECT to_char(r.released_on, 'YYYYMMDD') FROM authority_source s JOIN authority_release r ON r.id = s.active_release_id WHERE s.source = 'wikipedia'")
docker compose -f deploy/docker-compose.yml --profile authority run --rm -T authority-intros sh -c 'cd /authority/wikipedia && for one in [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]; do if [ "$one" -lt "$0" ]; then du -sh "$one"; if [ "$1" = rm ]; then rm -r "$one"; fi; fi; done' "$day"
```

Im Cluster dieselbe Zeile ab `sh -c` hinter `kubectl exec <Pod> --`, in einem Hilfs-Pod, der den Claim beschreibbar einhängt
(`deploy/helm-values.example.yaml`, „helper pod“); die Abfrage läuft dort mit `psql` gegen die eigene Datenbank.

**Wieder entfernen**, während kein Laden läuft. Die Verknüpfungen bleiben, nur die Texte verschwinden, ohne Neustart. Es ist
eine Transaktion über 2,8 Mio. Zeilen: Sie dauert, und bis zu ihrem Ende bleiben die Texte zu sehen.

```bash
docker compose -f deploy/docker-compose.yml exec -T postgres psql -U curricarta -d curricarta -c "DELETE FROM authority_source WHERE source = 'wikipedia'; DELETE FROM authority_entry WHERE release_id IN (SELECT id FROM authority_release WHERE source = 'wikipedia'); DELETE FROM authority_release WHERE source = 'wikipedia'"
```

Im Cluster dieselbe Zeile ab `psql` hinter `kubectl exec <PostgreSQL-Pod> --`; bei einer Datenbank außerhalb die Anweisungen
hinter `-c` mit deren eigenem `psql`, in einem Aufruf. `wikipedia` dann aus beiden
Befehlen von `authorityLoad` nehmen.

Den Platz verwendet PostgreSQL danach selbst wieder; die Auszüge im Volume löscht der Befehl unter „Neuer Stand“ mit
`day=99999999` statt der Abfrage.

**Lizenz.** Die Texte stehen unter CC BY-SA 4.0. Oberfläche und API nennen zu jedem den Artikel mit Adresse, den Stand und die
Lizenz und zeigen höchstens die ersten 600 Zeichen; kein Export enthält sie. Wer sie über eine öffentliche Instanz zeigt oder
aus der API weitergibt, gibt fremde Texte weiter: Diese Angaben bleiben dabei stehen, und eine
Bearbeitung steht unter derselben Lizenz. Dazu gehört der Hinweis auf die Änderungen, denn dem Text selbst sieht man sie meist nicht
an: Er ist gekürzt; Reste von Vorlagen und leere Klammern sind entfernt. Ein „ …“ steht nur, wo die Kürzung mitten im Satz endet. Ob das für die eigene Instanz genügt, klärt der Betreiber.
