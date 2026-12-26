# Sicherung, Wiederherstellung, Rollback

[Antworten für das IT-Team](anforderungen.md) · Stand 26.12.2026

Curricarta hält keinen Zustand im Prozess: Was zählt, liegt in PostgreSQL und im Objektspeicher,
dazu in den Geheimnissen, mit denen der Dienst beides liest. Diese Seite sagt, was davon zu sichern
ist, in welcher Reihenfolge, wie es zurückkommt und wie ein Release zurückgenommen wird. Die Befehle
gelten für Compose (`deploy/docker-compose.yml`); im Cluster nimmt der Betrieb seine eigenen Mittel
(unten). Ein Test hält die Namen auf dieser Seite mit Compose und dem Code gleich
(`backend/tests/deploy/test_backup_doc.py`).

## Umfang

| Was | Warum |
|---|---|
| PostgreSQL, die ganze Datenbank | Konten, Tokens (als HMAC), Register, Dokumente, Läufe, Jobs, Kontingente, Audit-Log und der Stand der Migrationen (`schema_migration`). Ein Abzug mit `pg_dump -Fc` reicht; Rollen gehören nicht dazu, sie legt der Betrieb an |
| Objektspeicher, Präfix `sources/` | die hochgeladenen und abgerufenen Dateien, je Inhalt einmal (`sources/<SHA-256>`) |
| Objektspeicher, Präfix `runs/` | die Rohantworten des Sprachmodells und des MEM-Endpunkts je Lauf und Stufe |
| Objektspeicher, Präfix `exports/` | die Turtle-Ausgaben festgeschriebener Dokumente (MEM-Export und Kern-Export, je unter `exports/<Dokument>/`); wiedererzeugbar, ein fehlender entsteht beim nächsten Abruf neu |
| Geheimnis `API_KEY_PEPPER` | ohne es passt kein Token mehr (unten, „Pepper verloren“) |
| Geheimnis `DATABASE_URL` | Zugang zur Datenbank; in Compose dazu `db_password`, mit dem der Container die Rolle anlegt |
| Geheimnisse `S3_ACCESS_KEY`, `S3_SECRET_KEY` | Zugang zum Bucket (fehlen sie, gilt die Standardkette von boto3) |
| Geheimnis `OPENAI_API_KEY` | der Schlüssel des Sprachmodells, nur im Worker |

Im Abzug der Datenbank steckt auch die Deutung der Dokumente; für sie ist nichts eigens zu sichern oder
zurückzuspielen. Was davon verloren ginge, wiegt verschieden:

- **Nicht wiederherstellbar** sind die Entscheidungen der Redaktion: welche Konzepte sie bestätigt,
  umbenannt, abgelehnt oder zusammengelegt hat, mit den IRIs der bestätigten, und welche Zerlegungen und
  Bezüge sie geprüft hat. Ebenso, was Menschen in ihren Dokumenten von Hand gesetzt haben: Konzepte, die sie
  selbst vorgeschlagen, und Bezüge, die sie gesetzt haben. All das steht nur in der Datenbank; ein neuer Lauf
  ersetzt es nicht. Das gilt auch für Fach, Jahrgänge, Stufe und Schulform, die jemand von Hand gesetzt hat
  (`specification_facet`), und für die Freigaben (`publication`).
- **Was die Landkarte zählt und die Suche vergleicht** (`document_measure`, `section_words`, die übrigen Angaben in
  `specification_facet`), schreibt `python -m app.db.map_rules` jederzeit neu, ohne Sprachmodell.
- **Vorschläge des Sprachmodells** entstehen in einem neuen Lauf der Deutung neu. Er kostet Token und kann
  anders ausfallen.
- **Vektoren** (`embedding`) sind aus den Texten berechnet. Fehlen sie, rechnet der Job `embed.run`
  sie im nächsten Lauf der Deutung neu, selbst ohne Sprachmodell; bis dahin findet die Suche nach
  Konzepten nur über die Wörter. Ihr Verlust kostet Rechenzeit, kein Geld.

Entfallen dürfen die Normdaten (`authority_*`: Wikidata, GND, ESCO, KldB, Einleitungen der Wikipedia). Sie entstehen aus den Dateien neu,
und keine andere Tabelle zeigt auf sie. `pg_dump` lässt ihre Zeilen mit
`--exclude-table-data='authority_*'` weg, die leeren Tabellen kommen mit; das Skript unten nimmt sie mit, wer
sie auslassen will, ergänzt dort die Option. Nach dem Zurückspielen erst `python -m app.authority.fetch`,
dann `python -m app.authority.load` (README, „Normdaten“): Auf einem neuen Rechner ist das Volume mit den Dateien
leer, und die von ESCO kommen vorher wieder von Hand hinein. Bis dahin findet die Verknüpfung keine Ziele, und ihre Alarme schweigen. Eine
Basissicherung mit WAL-Archiv (unten, „Cluster“) enthält sie immer. Das Volume mit ihren Dateien (`authority`)
ist nicht zu sichern, solange die Quellen sie noch anbieten: Ältere Abzüge verschwinden dort nach Monaten, und
die Dateien von ESCO sind von Hand kopiert; wer sie nicht noch einmal holen will, hebt sie auf.

Die **Einleitungen der Wikipedia** holt `app.authority.fetch /authority wikipedia` noch einmal, solange Hugging Face den
festgelegten Auszug anbietet. Wer sie mit `app.authority.intros` selbst hergestellt hat,
sichert den Auszug (rund 505 MB, Ordner `wikipedia/<Tag>` im Volume `authority`) und die Liste dazu, die der Betrieb außerhalb des Volumes hält, am besten nebeneinander: Der
Suchabzug eines Tages verschwindet bei Wikimedia nach rund vier Wochen, und ohne ihn entsteht weder der Auszug noch die
Liste ein zweites Mal. Fehlt eines von beiden, bleibt nur ein neuerer Tag. Befehle: README, „Einleitungen der Wikipedia“.

Die Verknüpfungen selbst (`alignment`, mit `alignment_lookup` und `alignment_run`) gehören in **jede**
Sicherung: In ihnen stehen die Entscheidungen der Redaktion, und kein Laden bringt sie zurück.
Ebenso die Berufe (`occupation`) mit ihren IRIs und die Bezüge der Dokumente zu ihnen (`occupation_link`).

Nicht zu sichern: das Volume mit den Modellen des Konverters und des Einbetters (ein Lauf von
`app.conversion.fetch_models` und einer von `app.embedding.fetch_models` holen und prüfen sie neu) und `/tmp` der Container (ein `tmpfs`, das
nichts über eine Anfrage oder einen Job hinaus hält). In Compose liegen die Geheimnisse als Dateien
in `deploy/secrets/`; der ganze Ordner gehört in die Sicherung, getrennt von den Daten aufbewahrt.

## Reihenfolge

- **Sichern: erst die Datenbank, dann die Objekte.** Jede Zeile der Datenbank, die auf ein Objekt
  zeigt, findet es dann in der Sicherung der Objekte, die später entsteht – solange dazwischen nichts
  Objekte nimmt. Das tun der tägliche Lauf `python -m app.retention` (unten, „Aufbewahrung und
  Löschen“) und das Löschen über die API: `DELETE /api/v1/documents/{id}` leert die Rohantworten und
  Exporte des Dokuments noch in der Anfrage. Der Lauf startet daher nie zwischen dem Abzug der
  Datenbank und dem Archiv der Objekte: In Compose startet ihn der Zeitgeber nicht, während die
  Sicherung läuft; im Cluster liegt der Zeitplan des CronJobs außerhalb des Fensters der Sicherung,
  oder der CronJob steht für ihre Dauer auf `suspend: true`. Ein Löschen über die API hält nur ein
  angehaltener Dienst auf; das Fenster ist in Compose kurz (vom Abzug bis zum Stopp von MinIO).
- **Zurück: erst die Objekte, dann die Datenbank.** Sobald die Datenbank zurück ist, kann der Dienst
  starten, und jedes Objekt, das sie nennt, liegt schon da.

Eine ältere Datenbank mit neueren Objekten hinterlässt nur Waisen: Objekte, die keine Zeile mehr
nennt; sie kosten Platz und sonst nichts. Umgekehrt nennt die Datenbank Objekte, die fehlen: Der
Download einer solchen Datei antwortet 404 `file_gone`, Jobs, die sie lesen, scheitern.

Lief der Lauf oder ein Löschen doch zwischen Abzug und Archiv, nennt die zurückgespielte Datenbank
Objekte, die gewollt gingen und im Archiv fehlen. Das schadet nicht weiter: Fehlende Rohantworten
zählt das Nachspielen eines Dokuments als fehlende Antworten (`missing`), und sobald ihre Frist um ist,
nimmt der nächste Lauf den Schlüssel aus der Zeile des Laufs (ein fehlendes Objekt gilt ihm als
genommen); ein fehlender Export entsteht beim nächsten Abruf neu; ein Eintrag, dessen Datei der Lauf
genommen hatte, antwortet beim Download mit 404 `file_gone`, bis dieselben Bytes neu hochgeladen werden.

## Pepper verloren

Die Tokens sind als HMAC mit `API_KEY_PEPPER` gespeichert. Ist der Pepper weg, ist jedes Token
ungültig, auch das der Admins; ein neuer Pepper macht keines wieder gültig. Der Weg zurück:

1. Einen neuen Pepper setzen (in Compose die Datei `deploy/secrets/api_key_pepper`) und API und
   Worker neu starten.
2. Alle Schlüssel widerrufen, in der Datenbank:
   `UPDATE api_key SET revoked_at = now() WHERE revoked_at IS NULL`
3. `python -m app.bootstrap NAME` mit einem **neuen** Namen: Ohne gültigen Admin-Schlüssel nimmt der
   Befehl wieder an, der alte Name gehört aber noch dem alten Konto. Das Token geht einmal auf stdout.
4. Mit diesem Token über die API jedem Konto einen neuen Schlüssel ausgeben.

Die Übung unten spielt die Schritte 1 bis 3 durch.

## Rollback

- **Migrationen laufen nur vorwärts**; es gibt keine Rücknahme einer Migration. Jede Migration
  ergänzt erst und entfernt erst in einem späteren Release, was das Release davor noch las. Ausnahme
  ist 0047: Sie löscht die Vektoren von `m2v`, mit denen das Release davor noch sucht. Sie lassen sich
  neu rechnen, und ohne sie sucht es über die Wörter weiter; dafür entfällt ein zweites Release nur zum
  Aufräumen. Im Rolling Update beruhen neue Verknüpfungen so lange allein auf der Wortsuche, bis kein
  alter Worker mehr läuft; am besten läuft dabei keine Deutung.
- **Ein Image zurücknehmen** heißt: das vorige Image starten, die Datenbank bleibt. Das vorige Image
  läuft gegen das neuere Schema, denn `/ready` nimmt eine Datenbank, die voraus ist, als bereit an;
  nur ein fehlender Stand macht es unbereit. Im Rolling Update ist das ohnehin der Zustand, solange
  alte Pods noch bedienen.
- **Verknüpfungen mit Bereichen (Migration 0046) vor einem Rollback löschen.** Ein Image davor schreibt weiter, kann aber
  Verknüpfungen eines Knotens mit einem Bereich (`inArea`) nicht lesen: Der Abschnitt „Deutung“ eines solchen
  Knotens bleibt mit einem Fehler stehen, und der Export der Konzepte nennt einen bestätigten Bereich ohne
  Warnung als `cur:mentions`. Im Rolling Update geht das vorüber; bis kein alter Pod mehr bedient, die
  Konzepte nicht exportieren. Vor einem Rollback auf ein solches Image die Dienste `api` und `worker`
  stoppen, sichern (unten) und dann in der Datenbank `DELETE FROM concept_link WHERE relation = 'inArea'` ausführen.
  Damit gehen auch die Prüfentscheidungen an diesen Verknüpfungen; die Konzepte der Bereiche
  bleiben. Nach der Rückkehr zum neueren Image legt der nächste Lauf der Deutung die Verknüpfungen neu an,
  als Vorschläge.
- **Einbettungsmodell nach Migration 0047.** Sie löscht die Vektoren von `m2v`. Ein Image davor nimmt `moz` allein
  nicht an: Beim Rollback `EMBEDDING_MODELS` dort wieder auf `m2v,moz` setzen, wenn der Ordner
  `/models/embedding/m2v` noch da ist; ohne dessen Dateien startet sein Einbetter nicht, dann `EMBEDDING_MODELS`
  leer lassen und ohne das Profil `interpretation` starten (in Compose nennt der Dienst `embedder` die Modelle
  noch einmal selbst). Den Ordner deshalb erst löschen, wenn kein Weg zurück mehr gewünscht ist. Die Suche dieses Images
  findet Kandidaten über die Wörter, bis sein Einbetter die Vektoren von `m2v` neu gerechnet hat, je Dokument
  beim nächsten Lauf der Deutung; mit leerem `EMBEDDING_MODELS` bleibt es dabei.
  Was ein solches Image nach 0047 an Vektoren von `m2v` schreibt, bleibt stehen und stört nicht: Das neuere
  vergleicht sie nie, und kein Aufräumen nimmt sie. Läuft kein altes Image mehr, löscht sie
  `DELETE FROM embedding WHERE model = 'm2v'` in der Datenbank.
- **Berufe (Migration 0048)** stören ein Image davor nicht: Es liest und schreibt ihre Tabellen nicht. Ihre
  Verknüpfungen mit ESCO zählt es unter den Normdaten mit, zeigt sie aber nicht in der Liste; entscheiden lassen
  sie sich erst wieder mit dem neueren Image. Zu löschen ist nichts.
- **Einleitungen der Wikipedia (Migration 0049): nicht einspielen, während Normdaten geladen werden.** Sie sperrt
  deren Tabellen und liest die Einträge einmal durch; wer Normdaten liest, wartet so lange, und eine Anfrage kann
  dabei scheitern. Gemessen am 25.12.2026 mit 3,7 Mio. Einträgen: 14 s. Auf ein Laden wartet sie höchstens 10 s und gibt dann auf; danach noch einmal starten. Ein Image
  davor läuft daneben weiter, zu löschen ist nichts.
- **Freigaben (Migration 0050)** stören ein Image davor nicht: Es kennt ihre Tabelle nicht und zeigt ein
  freigegebenes Dokument wieder nur seinem Eigentümer und der Redaktion. Zu löschen ist nichts.
- **Stapel von Quellen (Migration 0051)** stören ein Image davor nicht: Es kennt ihre Tabellen nicht und führt keinen weiter. Sie
  stehen, bis wieder ein Worker des neueren Images läuft. Zu löschen ist nichts. Ihre Migration
  (`0051_batch.sql`) legt auch je einen Index auf das Kostenbuch (`llm_usage`) und auf die Dokumente (`document`) an: Bis beide
  stehen, warten die Buchungen laufender Auslesungen und jedes Anlegen, Ändern und Löschen eines Dokuments; gelesen wird
  weiter. Bei einem großen Kostenbuch oder vielen Dokumenten das Update in eine ruhige Zeit legen.
- **Bestand, Suche und Freigabe in Reihe (Migrationen 0052 bis 0056)** stören ein Image davor nicht: Es kennt ihre
  Tabellen nicht, und zu löschen ist nichts. Was es festschreibt, zählt nicht für die Landkarte, und nimmt es eine
  Freigabe zurück, nennt die Liste der Redaktion später den Zeitpunkt nicht. Nach der Rückkehr zum neueren Image, sobald keine
  ältere Replica mehr läuft, einmal `python -m app.db.map_rules`; was von Hand gesetzt war, ist noch da. 0053 und 0055 bauen je einen Index
  auf Fundstellen und Knoten; bis er steht, wartet dort, wer schreibt (Dauer: [konfiguration.md](konfiguration.md),
  „Reihenfolge beim Update“).
- **Datei von einem Eintrag ohne Konto genommen** (`DELETE /api/v1/sources/{id}/file`): Ein Image, das diese Route
  noch nicht kennt, räumt danach falsch auf. Sein täglicher Lauf `python -m app.retention` endet jede Nacht mit
  Exit-Code 1 (ForeignKeyViolation), denn die Zeile der Datei bleibt für den Vermerk des Erwerbs. Dabei vergisst
  er die Notiz zu ihrem Objekt, und die Datei bliebe für immer im Speicher, ohne dass es jemand meldet – auch
  eine, die ihrer Rechte wegen wegmusste. Verloren geht nichts, was ein Eintrag noch hält. Deshalb beim Rollback
  und im Rolling Update den Zeitgeber dieses Laufs anhalten, bis nur noch das neuere Image läuft (im Cluster
  `suspend: true` am CronJob). Lief er doch, oder löschte die ältere API einen Eintrag mit denselben Bytes, nach
  der Rückkehr zum neueren Image einmal in der Datenbank ausführen:
  `INSERT INTO storage_garbage (prefix) SELECT f.storage_key FROM source_file f
  WHERE NOT EXISTS (SELECT FROM source s WHERE s.file_id = f.id) ON CONFLICT DO NOTHING`.
  Der nächste Lauf nimmt die Objekte dann. Der Befehl schadet auch mehrmals nicht: Der Lauf prüft vor dem
  Löschen selbst, ob ein Eintrag oder eine wartende Konvertierung die Datei noch hält.
- **Daten zurück** gibt es nur per Wiederherstellung aus der Sicherung, mit allem, was seitdem
  geschrieben wurde, verloren.
- **Migrationen auf großen Tabellen:** Der Runner gibt jeder Datei eine Transaktion. Baut eine
  Migration einen Index auf einer großen Tabelle oder füllt sie Zeilen nach, hält sie die Sperre bis
  zum Commit; die Tabelle ist so lange für Lesen und Schreiben gesperrt, auch für die alten Pods
  (audit 2026-11-14). Solche Migrationen laufen in einem Wartungsfenster mit vorheriger Sicherung,
  bis der Runner Migrationen ohne Transaktion kennt (`CREATE INDEX CONCURRENTLY`, Nachfüllen in
  Stapeln getrennt vom Schema).

## Befehle für Compose

Vom Wurzelordner des Repositorys, mit Bash. Die Sicherung landet unter `data/backup/`, den weder git
noch die Images lesen (`.gitignore`, `.dockerignore`). Während das Archiv der Objekte entsteht, ist
MinIO gestoppt: Uploads und Jobs, die den Speicher brauchen, scheitern so lange. Das Archiv macht das
Postgres-Image, das Compose schon per Digest festlegt; kein weiteres Image kommt ins Spiel.

Sichern und Zurückspielen sind je ein eigenes Skript (etwa `bash sichern.sh`), nicht Zeilen für eine
offene Shell, die `set -e` beim ersten Fehler selbst beenden würde. Beide beginnen gleich: `set -eu`
hält beim ersten Fehler und bei einer nie gesetzten Variable an; ohne es folgten auf ein
gescheitertes Entpacken `pg_restore` und `up -d`, und der Dienst liefe mit einer Datenbank, der
Objekte fehlen. `MSYS_NO_PATHCONV=1` hält Git Bash unter Windows davon ab, `/data` in den Argumenten
an docker in einen Windows-Pfad umzuschreiben; unter Linux ändert es nichts. Beim Sichern entsteht
jede Datei erst als `.part` und bekommt ihren Namen erst, wenn sie ganz geschrieben ist: Ein
abgebrochenes Archiv hinterlässt kein `objects.tar`, das das Zurückspielen annähme. Scheitert ein
Schritt, startet `trap … EXIT` MinIO wieder; sonst startet das Skript es selbst, und „MinIO läuft
wieder“ erscheint nur, wenn Compose den Dienst danach als laufend meldet.

```bash
set -eu
export MSYS_NO_PATHCONV=1
# Sichern: erst die Datenbank, dann die Objekte
dir="data/backup/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$dir"
docker compose -f deploy/docker-compose.yml exec -T postgres pg_dump -U curricarta -Fc curricarta > "$dir/db.dump.part"
mv "$dir/db.dump.part" "$dir/db.dump"
docker compose -f deploy/docker-compose.yml stop minio
trap 'docker compose -f deploy/docker-compose.yml start minio' EXIT
docker run --rm -v curricarta_miniodata:/data:ro pgvector/pgvector:pg17@sha256:cf134a767f474095eeba57e0117be8e568e011a63f33fbf252f14c9b760f8e6f tar --numeric-owner -cf - -C /data . > "$dir/objects.tar.part"
mv "$dir/objects.tar.part" "$dir/objects.tar"
docker compose -f deploy/docker-compose.yml start minio
trap - EXIT
docker compose -f deploy/docker-compose.yml ps --status running --services | grep -qx minio
echo "MinIO läuft wieder"
```

Zum Zurückspielen in der dritten Zeile den Ordner der Sicherung eintragen. Die beiden `test -s`
brechen ab, bevor etwas gelöscht wird, wenn `db.dump` oder `objects.tar` fehlt oder leer ist; je
eine Zeile, denn `set -e` hält bei einem scheiternden Glied vor dem letzten einer `&&`-Kette nicht an.

```bash
set -eu
export MSYS_NO_PATHCONV=1
dir="data/backup/<Zeitstempel>"
test -s "$dir/db.dump"
test -s "$dir/objects.tar"
# Zurück: erst die Objekte, dann die Datenbank
docker compose -f deploy/docker-compose.yml down
docker volume rm curricarta_pgdata curricarta_miniodata
docker compose -f deploy/docker-compose.yml up -d --wait postgres
docker compose -f deploy/docker-compose.yml create minio
docker run --rm -i -v curricarta_miniodata:/data pgvector/pgvector:pg17@sha256:cf134a767f474095eeba57e0117be8e568e011a63f33fbf252f14c9b760f8e6f tar --numeric-owner -xf - -C /data < "$dir/objects.tar"
docker compose -f deploy/docker-compose.yml exec -T postgres pg_restore -U curricarta --clean --if-exists -d curricarta < "$dir/db.dump"
docker compose -f deploy/docker-compose.yml exec -T postgres psql -U curricarta -d curricarta -c "ANALYZE"
docker compose -f deploy/docker-compose.yml up -d
```

`docker volume rm` löscht die Daten des Projekts `curricarta`; die Sicherung unter `data/backup/`
bleibt. `create minio` legt das Volume von MinIO an, ohne
MinIO zu starten: Auf dem leeren Volume schriebe es sonst einen frischen Zustand, den das Archiv nur
teilweise überschreibt. `pg_restore` legt auch die Erweiterungen
(`vector`, `pg_trgm`, `unaccent`) an und braucht dafür die Rechte eines Superusers; in Compose hat
die Rolle `curricarta` sie. Die Datenbank, in die zurückgespielt wird, braucht pgvector mindestens in der
Version der gesicherten: Der Abzug nennt keine Version, angelegt wird die, die der Server mitbringt, und
eine ältere als 0.7.0 kennt den Typ der Vektoren (`halfvec`) nicht. Die Rolle selbst legt der Container beim ersten Start mit `db_password`
an, daher müssen die Geheimnisse aus `deploy/secrets/` dieselben sein wie bei der Sicherung.
`ANALYZE` erhebt die Statistiken der Tabellen neu, die der Abzug nicht enthält. Ohne sie liest PostgreSQL große
Tabellen womöglich ganz, bis es sie von selbst nachholt. Am ehesten trifft das den Job `align.choose`: 10.000
offene Fälle zu lesen dauerte ohne sie 108 s, mit ihnen unter 1 s.

## Cluster

Im Cluster sichert der Betrieb mit seinen eigenen Mitteln, in derselben Reihenfolge:

- PostgreSQL mit Point-in-Time-Recovery (Basissicherung und WAL-Archiv) oder dem Verfahren des
  Datenbankdienstes; `pg_restore` mit Erweiterungen braucht dort die Rechte des DBA, und pgvector muss
  mindestens so neu sein wie in der gesicherten Datenbank. Nach `pg_restore` einmal `ANALYZE` ausführen (oben),
  als Eigentümer der Tabellen oder als Superuser: Jede andere Rolle bekommt nur Warnungen, und der Befehl endet
  trotzdem mit 0. Eine Basissicherung bringt die Statistiken mit.
- Den Bucket mit Versionierung (und einer Lebenszeit für alte Versionen), sodass ein Stand zu einem
  Zeitpunkt zurückgeholt werden kann, der zu dem der Datenbank passt: Objekte zum selben oder einem
  späteren Zeitpunkt als die Datenbank, nie zu einem früheren.
- Die Geheimnisse dort, wo der Betrieb seine Secrets verwahrt.

## Übung

Eine Sicherung, die nie zurückgespielt wurde, ist eine Vermutung. `backend/tools/restore_drill.py`
spielt den Weg dieser Seite einmal ganz durch, in einem eigenen Compose-Projekt `curricarta-drill`
aus derselben Datei, mit eigenen Volumes:

1. startet es, legt einen Admin an (`app.bootstrap`; das Token bleibt im Speicher des Skripts) und
   lädt ein erzeugtes PDF hoch;
2. sichert erst die Datenbank, dann die Objekte nach `data/backup/<Zeitstempel>/` (`db.dump`,
   `objects.tar`) und entfernt das Projekt samt Volumes;
3. startet nur PostgreSQL, legt MinIOs Container und Volume an, ohne MinIO zu starten, spielt erst
   die Objekte, dann die Datenbank zurück, führt `ANALYZE` aus und startet alles;
4. prüft `/ready` an jeder API-Replica, dass das alte Token sich anmeldet, dass die Datei mit
   demselben SHA-256 zurückkommt und dass `source`, `source_file`, `audit_log` und
   `schema_migration` so viele Zeilen haben wie vor der Sicherung;
5. spielt „Pepper verloren“ durch: neuer Pepper (nur für das Übungsprojekt, `deploy/secrets/` bleibt
   unberührt), alle Schlüssel widerrufen, ein zweiter Bootstrap, dessen Token sich anmeldet, während
   das alte abgewiesen wird;
6. entfernt am Ende, bestanden oder nicht, das Übungsprojekt samt Volumes.

Es läuft nicht neben dem Projekt `curricarta` (beide bräuchten Port 18080 und dasselbe Subnetz) und
bricht mit Exit-Code 1 ab, bevor es etwas anfasst, wenn dessen Container laufen oder dessen Netz nach
einem `stop` noch besteht; `down -v` nennt immer `-p curricarta-drill`. Ausgegeben werden nur
Zählwerte, zuletzt `restore drill passed` (Exit-Code 0); ein Fehler nennt den Schritt (Exit-Code 1).
Lässt sich das Übungsprojekt am Ende nicht entfernen, sagt das Skript es mit dem Befehl, der es
entfernt, und endet mit 1. Die Images müssen gebaut, die Geheimnisse geschrieben sein:

```bash
python deploy/make-secrets.py
(cd frontend && npm ci && npm run build)
docker compose -f deploy/docker-compose.yml build
docker compose -f deploy/docker-compose.yml down
python backend/tools/restore_drill.py
```

Die Tests des Skripts (`backend/tests/deploy/test_restore_drill.py`) laufen ohne Docker gegen einen
Ersatz, der jedes Kommando nur liest. **Mit Docker ist die Übung noch nicht gelaufen**: Jeder ihrer
Schritte ist unbewiesen, auch das Anlegen von MinIOs Volume per `create minio` vor dem Entpacken. Ihr
erster Lauf und seine Zählwerte werden hier nachgetragen.

## Aufbewahrung und Löschen

Was wächst, geht auf einem von drei Wegen: durch den täglichen Lauf `python -m app.retention` (Fristen
in Tagen, 0 behält alles; `docs/uebergabe/konfiguration.md`), durch das Löschen eines Dokuments oder
eines Eintrags über die API, oder die Tabelle räumt sich beim Schreiben selbst auf. Jede Tabelle der
Datenbank steht in genau einer Zeile (ein Test hält das gegen die Migrationen).

| Was | Wann es geht | Weg | Einstellung |
|---|---|---|---|
| Jobs: `job` | beendet und älter als die Frist; nie der letzte Job eines Dokuments (er sagt, wie die Arbeit daran endete), einer, auf den eine Konvertierung wartet, oder einer mit offener Reservierung. Ein gelöschter Job antwortet unter `GET /api/v1/jobs/{id}` mit 404 | Lauf | `RETENTION_JOBS_DAYS` (90) |
| Audit-Log: `audit_log` | älter als die Frist | Lauf | `RETENTION_AUDIT_DAYS` (365) |
| Rohantworten eines Laufs unter `runs/<Lauf>/` (die Zeile des Laufs bleibt, ihr `raw_response_key` wird leer) | nach der Frist ab dem Ende des Laufs, auch bei festgeschriebenen Dokumenten (ihre Aussagen bleiben, wie sie festgeschrieben sind); sofort mit ihrem Dokument | Lauf; Löschen des Dokuments | `RETENTION_RAW_ANSWERS_DAYS` (30) |
| Kostenbuch: `llm_usage`, `conversion_usage` | nie: das Budget ist ihre Summe über die ganze Zeit; auch das Löschen eines Dokuments oder Eintrags lässt sie stehen | – | – |
| Reservierungen: `usage_reservation` | sobald gebucht oder zurückgegeben | Worker | – |
| Zähler: `rate_event`, `auth_failure` | beim Schreiben, was aus dem Zeitfenster gefallen ist | selbst | – |
| Dokument: `document` mit `document_profile`, `specification`, `variant`, `extraction_run`, `node`, `statement`, `statement_addressee`, `frame_part`, `anchor`, `anchor_block`, `validation_finding`, `extraction_unit`, `workload`, `time_span`, `level_assignment`, `applicability_context`, `rule_link`, `assessment`, `assessment_target`, `placement` | mit dem Dokument (Eigentümer, Redaktion, Admin); nie ein festgeschriebenes, nie neben seinem wartenden oder laufenden Job | `DELETE /api/v1/documents/{id}` | – |
| Deutung eines Dokuments: `decomposition`, `concept_link`, `occupation_link` | mit dem Dokument; ein neuer Lauf der Deutung ersetzt nur, was niemand geprüft hat | `DELETE /api/v1/documents/{id}`; Worker | – |
| Fach, Jahrgänge, Stufe, Schulform je Spezifikation: `specification_facet` | mit dem Dokument; ein neuer Regelstand ersetzt, was nicht von Hand gesetzt ist | `DELETE /api/v1/documents/{id}` | – |
| Zahlen eines festgeschriebenen Dokuments für die Landkarte: `document_measure` | mit dem Dokument; ein neuer Regelstand ersetzt sie (`python -m app.db.map_rules`), sie lassen sich jederzeit neu zählen | – | – |
| Wörter je Abschnitt eines festgeschriebenen Dokuments für die Suche: `section_words` | mit dem Dokument; ein neuer Regelstand ersetzt sie (`python -m app.db.map_rules`), sie lassen sich jederzeit neu schreiben. Sie sind aus dem Wortlaut gebildet und so zu schützen wie er | – | – |
| Freigabe eines Dokuments: `publication` | wenn die Redaktion oder das Konto, dem der Eintrag gehört, sie zurücknimmt; sonst bleibt sie, wie das festgeschriebene Dokument | Rücknahme der Freigabe | – |
| Zeitpunkt der letzten Rücknahme: `publication_withdrawn` | mit dem Dokument; sonst bleibt er, damit die Liste der Redaktion ihn auch nach der Frist des Audit-Logs nennt | – | – |
| Konzepte: `concept`, `concept_label`, `concept_broader` | ein Vorschlag mit dem Dokument, aus dem er stammt; ein bestätigtes Konzept bleibt, auch zusammengelegt | `DELETE /api/v1/documents/{id}` | – |
| Vektoren: `embedding` | die eines Dokuments und seiner Vorschläge mit ihm; die der bestätigten Konzepte bleiben. Beim Lauf die von Stellen, die es nicht mehr gibt, und die einer früheren Modellversion, sobald die jetzige gerechnet hat und die frühere sieben Tage nicht mehr. Jederzeit neu zu berechnen | `DELETE /api/v1/documents/{id}`; Lauf | – |
| Goldstandard: `gold_sample`, `gold_item`, `gold_judgement` | mit ihrem Dokument; keine eigene Frist | `DELETE /api/v1/documents/{id}` | – |
| Exporte unter `exports/<Dokument>/` (Kern und MEM) | mit ihrem Dokument, nie von selbst: Ein festgeschriebenes bleibt, und das Präfix wächst je exportierter Revision und Version des Erbauers (und je Änderung dessen, was der Schlüssel sonst hält, etwa des Rechtestatus) um eine Datei; ältere liest nichts mehr. Ein wiedererzeugbarer Zwischenspeicher: Das Präfix darf jederzeit von Hand geleert werden, ein Export entsteht beim nächsten Abruf neu | Löschen des Dokuments; Lauf; von Hand | – |
| Register: `source`, `acquisition` | mit dem Eintrag (Eigentümer; Redaktion und Admin bei Einträgen mit Konto); nie ein Eintrag ohne Konto (Saat), nie einer mit Dokumenten, nie neben seinem Abruf oder einer wartenden Konvertierung seiner Datei | `DELETE /api/v1/sources/{id}` | – |
| Dateien: `source_file`, `conversion`, `document_block` und das Objekt unter `sources/<SHA-256>` | wenn kein Eintrag die Datei mehr hält: die Zeilen in der Anfrage (sonst beim nächsten Lauf), das Objekt beim nächsten Lauf. Nahm die Redaktion die Datei von einem Eintrag ohne Konto, bleibt ihre Zeile mit dem Vermerk des Erwerbs (Größe und SHA-256), ohne Objekt | Löschen des Eintrags; `DELETE /api/v1/sources/{id}/file`; Lauf | – |
| Notizen für den Speicher: `storage_garbage` | sobald der Lauf (oder die Anfrage, die sie schrieb) den Ort geleert hat | Lauf | – |
| Stapel von Quellen: `batch`, `batch_item`, `batch_job` | bleiben, auch fertige und abgebrochene: Sie sagen, was aus jeder Quelle wurde und welche Jobs der Stapel bezahlt hat. Geht ein Eintrag, seine Konvertierung oder ein Dokument, wird nur der Verweis darauf leer | – | – |
| Saat und Prüfungen: `source_seed`, `access_note`, `url_check`, `host_throttle` | bleiben: je Eintrag, Adresse oder Host eine Zeile, ein neuer Import oder eine neue Prüfung überschreibt sie | – | – |
| Konten: `account`, `role_grant`, `api_key`, `quota` | bleiben; ein Admin sperrt Konten und widerruft Schlüssel | – | – |
| Vokabulare, Lexikon, Katalog: `vocab_release`, `vocab_scheme`, `vocab_concept`, `terminology_profile`, `lexical_cue`, `cue_review`, `term_review`, `mem_plan` | bleiben; ein neuer Stand ersetzt oder zieht zurück | – | – |
| Berufe: `occupation` | bleiben, auch ohne Dokument: Name und Code stammen aus dem öffentlichen Verzeichnis der KldB, und ein bestätigter behält seine IRI | – | – |
| Verknüpfungen der Konzepte und Berufe mit Normdaten: `alignment`, `alignment_lookup`, `alignment_run` | bleiben wie das bestätigte Konzept oder der Beruf, auch abgelehnte: Sie werden nicht wieder vorgeschlagen. Ein neuer Lauf ersetzt nur Vorschläge, die niemand geprüft hat: zu einer früheren Bezeichnung, und wo Regel oder Modell inzwischen anders entscheiden | Worker | – |
| Normdaten: `authority_release`, `authority_source`, `authority_entry`, `authority_label`, `authority_relation` | ein Stand, sobald ein neuer seinen Platz genommen hat; der jetzige bleibt. Jederzeit aus den Dateien neu zu laden | Laden | – |
| `entity`, `work`, `job_lane` | bleiben: klein und Ziel fremder Schlüssel; eine gelöschte Spur ließe das Einreihen ihres nächsten Jobs scheitern | – | – |

Der Lauf wird vom Zeitgeber des Betreibers gestartet, einmal am Tag: im Cluster als CronJob
(`retention` im [Helm-Beispiel](../../deploy/helm-values.example.yaml), `17 3 * * *`, nie zwei
zugleich), in Compose als eigener Dienst, der nur auf Anfrage läuft. Nie während einer Sicherung, zwischen
dem Abzug der Datenbank und dem Archiv der Objekte (oben, „Reihenfolge“):

```text
docker compose -f deploy/docker-compose.yml --profile retention run --rm -T retention
```

Nur zählen, ohne etwas zu ändern, geht mit `--dry-run` hinter demselben Befehl (`run --rm -T retention
python -m app.retention --dry-run`): mit den Fristen des Dienstes `retention`, die nur er liest. Die
Ausgabe ist eine JSON-Zeile mit Zählwerten: `jobs`, `audit_entries`, `runs` (Läufe, deren Rohantworten
gingen), `objects` (aus dem Speicher genommen), `refused`, `files` (Dateien ohne Eintrag, die
gingen) und `vectors`. Der Lauf braucht den Objektspeicher wie der Worker: Ein Dateispeicher, dessen
Ordner fehlt, lässt ihn mit Exit-Code 1 enden, solange Notizen warten, statt sie zu vergessen.

Erst notiert, dann geleert: Wer eine Zeile nimmt, die ein Objekt nennt, schreibt den Ort in derselben
Transaktion nach `storage_garbage`; geleert wird nach dem Commit, und erst dann geht die Notiz. War der
Speicher fort, bleibt die Notiz für den nächsten Lauf. Einen Ort, den der Speicher als Schlüssel für
immer ablehnt (etwa einen Gerätenamen unter Windows), lässt der Lauf liegen, zählt ihn unter `refused`
und endet mit Exit-Code 1, jede Nacht, bis jemand die Notiz entfernt. Die wartenden Notizen zeigt nach
einem solchen Lauf
`docker compose -f deploy/docker-compose.yml exec -T postgres psql -U curricarta -d curricarta -c "SELECT prefix FROM storage_garbage ORDER BY noted_at"`.

Ein Objekt, das keine Zeile nennt, findet der Lauf nicht: Er kennt nur die notierten Orte und die
Zeilen, er geht den Speicher nicht durch. So bleibt das Objekt eines Uploads oder Abrufs, der zwischen
dem Ablegen und dem Schreiben seiner Zeile abbrach. Es kostet nur seine Bytes. Wer solche Objekte
sucht, vergleicht die Liste des Speichers unter `sources/` mit `storage_key` in `source_file`.

Umgekehrt kann eine Zeile ein Objekt nennen, das fehlt. Gewollt ist das bei einer Datei, die die Redaktion von
einem Eintrag ohne Konto nahm: Kein Eintrag hält sie mehr, nur der Vermerk des Erwerbs nennt ihre Zeile.
Ungewollt entsteht es so: Ein Upload oder Abruf schaut nach dem Schreiben seiner Zeile noch einmal nach dem Objekt und legt es neu ab, falls der Lauf es gerade genommen hat;
scheitert der Speicher genau dabei, antwortet der Upload mit 5xx (der Abruf-Job scheitert), und der
Eintrag steht ohne Objekt. Sein Download antwortet 404 `file_gone`; ein neuer Upload derselben Bytes heilt
ihn.
