// All user-facing strings live here behind semantic keys. A single-locale
// catalogue with its own t() keeps the strings external, so a second locale is
// mechanical work; tests/i18n-catalogue.test.ts keeps every key in use.
// simplify: one locale and two plural slots (one/other); a locale with more
// plural categories - Polish has four - needs vue-i18n or a third slot.
export const messages = {
  app: {
    title: "Curricarta",
    // The way past the header for someone arriving by keyboard.
    skipToContent: "Zum Inhalt springen",
    nav: {
      // Names the landmark, so a screen reader can list it and jump to it by name.
      label: "Hauptnavigation",
      start: "Start",
      documents: "Lehrpläne",
      search: "Suche",
      holdings: "Bestand",
      sources: "Quellen",
      batches: "Stapel",
      settling: "Freigabe",
      concepts: "Konzepte",
      alignments: "Verknüpfungen",
      lexicon: "Lexikon",
    },
    // What each page is called in the browser's title bar, its tabs and
    // bookmarks - and what a screen reader announces on arrival.
    titles: {
      start: "Start",
      login: "Anmeldung",
      sources: "Quellen",
      source: "Registereintrag",
      conversion: "Blöcke",
      batches: "Stapel",
      batch: "Stapel von Quellen",
      settling: "Freigabe in Reihe",
      documents: "Lehrpläne",
      holdings: "Bestand",
      document: "Dokument",
      documentTree: "Baum des Dokuments",
      search: "Suche im Wortlaut",
      concepts: "Konzepte prüfen",
      concept: "Konzept",
      alignments: "Verknüpfungen prüfen",
      lexicon: "Lexikon prüfen",
    },
    roles: {
      admin: "Administration",
      redaktion: "Redaktion",
      nutzer: "Nutzung",
    },
    roleList: "Rollen: {roles}",
    signedInAs: "Angemeldet als",
    signIn: "Anmelden",
    signOut: "Abmelden",
    // in the shell, a token held whose account did not load (App.vue)
    accountFailed: "Dein Konto wurde nicht geladen.",
    // said once a retry in the shell loaded it
    accountLoaded: "Dein Konto ist geladen.",
  },
  // one convention in every form: a required field says so in its label, a free one says nothing (formWords.ts)
  forms: {
    required: "{label} (Pflichtfeld)",
    // a field's problem, said where the keyboard stayed elsewhere (ImportForm.vue, UploadForm.vue)
    fieldProblem: "{field}: {problem}",
  },
  login: {
    heading: "Anmeldung",
    intro: "Gib das Zugangstoken ein, das dir die Administration gegeben hat.",
    // reached while signed in (LoginView.vue)
    signedIn: "Du bist schon als {name} angemeldet. Mit einem anderen Zugangstoken meldest du dich als anderes Konto an.",
    toStart: "Zur Startseite",
    tokenLabel: "Zugangstoken",
    submit: "Anmelden",
    checking: "Wird geprüft …",
    errors: {
      empty: "Gib ein Zugangstoken ein.",
      malformed: "Das ist kein Zugangstoken: Es beginnt mit curricarta_ und hat danach 43 Zeichen.",
      invalid: "Dieses Zugangstoken gilt nicht. Prüfe es, oder bitte die Administration um ein neues.",
      network: "Der Server ist nicht erreichbar. Versuch es gleich noch einmal.",
      server: "Der Server hat unerwartet geantwortet. Versuch es später noch einmal.",
      locked:
        "Zu viele fehlgeschlagene Anmeldungen von dieser Adresse. " +
        "Versuch es in {count} {count|Minute|Minuten} noch einmal.",
      lockedLater: "Zu viele fehlgeschlagene Anmeldungen von dieser Adresse. Versuch es später noch einmal.",
    },
  },
  start: {
    welcome: "Willkommen, {name}",
    // where the navigation leads the account, by the destination's name, and what for
    ways: {
      documents: "Lies die freigegebenen Lehrpläne und deine eigenen.",
      search: "Finde, wo etwas in den Lehrplänen steht.",
      holdings: "Sieh nach, welche Lehrpläne hier liegen, nach Fach und Land.",
      sources:
        "Lade ein Lehrplandokument hoch oder gib seine Adresse an, und leg daraus einen Lehrplan an. Ihn sehen nur du " +
        "und die Redaktion.",
    },
    waysOfEditors: {
      documents: "Lies und bearbeite alle Lehrpläne, schreib sie fest und gib sie frei, wo du das darfst.",
      search: "Finde, wo etwas in den freigegebenen Lehrplänen und in deinen eigenen steht.",
      holdings: "Sieh nach, welche freigegebenen Lehrpläne hier liegen und wo das Register mehr kennt.",
      sources:
        "Bring Lehrplandokumente ein, leg daraus Lehrpläne an und setz den Rechtestatus: Er entscheidet, ob andere den " +
        "Wortlaut lesen.",
      batches: "Lies viele Quellen auf einmal aus. Vorher siehst du, was es kostet.",
      settling: "Bring viele Lehrpläne nacheinander bis zur Freigabe: ergänzen, prüfen, festschreiben, freigeben.",
      concepts: "Entscheide, welche vorgeschlagenen Konzepte für alle Lehrpläne gelten.",
      alignments: "Entscheide, welche Konzepte mit Wikidata, der GND und ESCO verknüpft sind.",
      lexicon: "Entscheide, welche Wörter im Text auf einen Typ hinweisen.",
    },
    about: "Curricarta erfasst Lehrpläne aller Bildungsbereiche und verbindet sie zu einer Wissenslandkarte.",
    // What PUBLIC_ACCESS opens to a visitor without an account.
    visitor: {
      off: "Ohne Konto ist noch nichts offen. Melde dich mit deinem Zugangstoken an.",
      lookup: "Nachschlagen ist auch ohne Konto offen. Für alles andere meldest du dich an.",
      search: "Nachschlagen und Suchen sind auch ohne Konto offen. Für alles andere meldest du dich an.",
    },
    signIn: "Zur Anmeldung",
    infoFailed: "Die Startseite konnte nicht geladen werden.",
    accountFailed: "Dein Konto konnte nicht geladen werden.",
    // A 429 on the account: only a refused token meets the address's lock.
    accountRejected:
      "Das gespeicherte Zugangstoken gilt nicht mehr. " +
      "Melde dich ab und mit einem gültigen Zugangstoken neu an.",
  },
  // The curricula an account may read (DocumentsView.vue, plan M4v A5)
  curricula: {
    heading: "Lehrpläne",
    intro: "Alle Lehrpläne, die du lesen kannst: die freigegebenen und deine eigenen.",
    introOfEditors: "Alle Lehrpläne, auch die noch nicht freigegebenen. Welche freigegeben sind, steht beim Stand.",
    listHeading: "Liste",
    // names the box that scrolls the table on a narrow screen, for whoever reaches it by keyboard
    scrollLabel: "Tabelle der Lehrpläne",
    columns: { title: "Titel", region: "Land", edition: "Ausgabe", state: "Stand" },
    none: "nicht angegeben",
    // it names no Land itself
    regionOfWork: "{region} (Land des Werks)",
    editionRevision: ", Revision {revision}",
    frozen: "festgeschrieben am {date}",
    draft: "Entwurf",
    published: "freigegeben",
    unpublished: "nicht freigegeben",
    shown: "{shown} von {total} {total|Lehrplan|Lehrplänen}",
    loadFailed: "Die Lehrpläne wurden nicht geladen.",
    moreFailed: "Weitere Lehrpläne wurden nicht geladen.",
    reloadFailed: "Die Liste wurde nicht neu geladen; sie zeigt den Stand von vorher.",
    emptyTitle: "Noch ist kein Lehrplan freigegeben.",
    emptyBody: "Sobald die Redaktion einen freigibt, steht er hier. Eigene legst du unter „Quellen“ an.",
    noMatchTitle: "Kein Lehrplan passt",
    noMatchBody: "Ändere die Suche oder den Filter, oder nimm sie zurück.",
    filter: {
      search: "Titel, Herausgeber oder Werk durchsuchen",
      // a Land does not find those of all Länder; {all}: the choice for them
      regionHint:
        "Lehrpläne, die für alle Länder gelten, findest du unter „{all}“. " +
        "Nennt ein Lehrplan kein Land, zählt das seines Werks.",
      anySector: "jeder Bildungsbereich",
      anyPublished: "alle",
      none: "Kein Lehrplan passt zu diesem Filter.",
    },
  },
  // Another took the place of a curriculum: in the lists, in the search, at the top of its page (outdatedWords.ts)
  outdated: {
    edition: "durch eine neuere Ausgabe ersetzt",
    revision: "durch die neuere Revision {revision} ersetzt",
    notice: "Dieser Lehrplan ist nicht mehr aktuell: Er ist {how}.",
    toCurrent: "Zum aktuellen Lehrplan ({which})",
    whichEdition: "Ausgabe {edition}, Revision {revision}",
    whichRevision: "Revision {revision}",
  },
  // The search in the wording of curricula (SearchView.vue, HitList.vue; plan M4 A5)
  wordingSearch: {
    heading: "Suche im Wortlaut",
    intro: "Finde die Abschnitte, in denen etwas steht: in den freigegebenen Lehrplänen und in deinen eigenen.",
    term: "Suchwörter",
    termHint: "Alle Wörter müssen im selben Abschnitt stehen.",
    submit: "Suchen",
    missing: "Gib ein, wonach du suchst.",
    mine: "Nur in meinen eigenen Lehrplänen suchen",
    anySubject: "jedes Fach",
    schoolHint: "Wählst du Fach oder Stufe, fehlen Lehrpläne, bei denen sie nicht bekannt sind. Entwürfe fehlen dann meist: Bei ihnen zählt nur, was von Hand gesetzt ist.",
    help: {
      heading: "So wird gesucht",
      wording: "Gesucht wird in dem, was in den Lehrplänen steht. Titel von Lehrplänen werden hier nicht durchsucht: Nach ihnen suchst du unter „Lehrpläne“.",
      toCurricula: "Zu den Lehrplänen",
      stems: "Ein Wort wird mit seinem Wortstamm gesucht: „Übungen“ findet auch „Übung“, „Schüler“ auch „Schule“.",
      begun: "Das letzte Wort darf ab drei Buchstaben unfertig sein: „Übun“ findet „Übungen“. Geht es über den Wortstamm hinaus, findet es nichts, etwa „Mathemati“.",
      compounds: "In zusammengesetzten Wörtern wird nicht gesucht: „Optik“ findet „Strahlenoptik“ nicht.",
    },
    resultsHeading: "Ergebnis für „{q}“",
    searching: "Es wird gesucht …",
    failed: "Die Suche ist gescheitert.",
    moreFailed: "Weitere Lehrpläne wurden nicht geladen.",
    more: "Weitere laden",
    found: "Gefunden in {total} {total|Lehrplan|Lehrplänen}.",
    shown: "{shown} von {total} {total|Lehrplan|Lehrplänen}",
    noneTitle: "Nichts gefunden",
    noneBody: "In dem, was durchsucht wurde, stehen in keinem Abschnitt alle Wörter. Such mit weniger oder anderen Wörtern, oder nimm einen Filter zurück.",
    // under that: a title is found among the curricula
    noneTitles: "Titel von Lehrplänen werden hier nicht durchsucht.",
    noneToCurricula: "Unter „Lehrpläne“ nach „{q}“ suchen",
    nothingToSearchTitle: "Hier gibt es noch nichts zu durchsuchen",
    nothingToSearchBody: "Es gibt keinen freigegebenen und keinen eigenen Lehrplan, der hier durchsucht werden kann. Hast du Filter gesetzt, nimm einen zurück.",
    // what was searched, whatever was found: {titles} „weiteren“ follows on the sentence before it
    searchedWhole: "Im Wortlaut durchsucht: {count} {count|Lehrplan|Lehrpläne}.",
    searchedTitles: "Von {count} weiteren nur die Überschriften, weil ihr Text hier nicht gezeigt werden darf.",
    notSearchable: "Noch nicht durchsuchbar: {count} {count|Lehrplan|Lehrpläne}.",
    draftsLeftOut: "Von deinen Entwürfen {count|ist|sind} {count} nicht durchsucht: Eine Suche liest höchstens die zehn zuletzt geänderten und nur eine begrenzte Menge Text.",
    hit: {
      untitled: "Lehrplan ohne Titel",
      untitledSection: "Abschnitt ohne Überschrift",
      sections: "{count} {count|Abschnitt|Abschnitte}",
      firstOf: "Die ersten {shown} von {count} {count|Abschnitt|Abschnitten}",
      titlesOnly: "nur Überschriften durchsucht",
      // of the second revision and later ones
      revision: "Revision {revision}",
      draft: "Entwurf",
      frozen: "festgeschrieben, nicht freigegeben",
    },
  },
  // A figure of the map (numbers.ts): a count, one nobody counted, a share of too few
  figures: {
    count: "{count}",
    uncounted: "– ({reason})",
    few: "zu wenig",
  },
  // What a curriculum is counted by: at the document, in the editors' list and in the holdings.
  facets: {
    heading: "Fach und Klassen",
    curriculum: "Lehrplan {number}",
    facts: { subject: "Fach", grades: "Klassen", school_forms: "Schulform", stages: "Bildungsstufen" },
    unknown: "nicht bekannt",
    // under the word "Klassen", and in a line without it
    grades: "{from} bis {to}",
    oneGrade: "{from}",
    inLine: "{count|Klasse|Klassen} {grades}",
    beforeSchool: "Vor Klasse 1",
    fromBeforeSchool: "Vor Klasse 1 bis Klasse {to}",
    disagrees: "Die Angaben widersprechen sich: {facts}.",
    none: "Zu Fach und Klassen ist nichts bekannt.",
    loadFailed: "Fach und Klassen wurden nicht geladen.",
    change: "Ändern",
    formLabel: "Fach und Klassen ändern",
    hint: "Danach ordnet der Bestand den Lehrplan ein. Der Lehrplan selbst ändert sich dadurch nicht.",
    from: "Von Klasse",
    to: "Bis Klasse",
    byHand: "Von Hand gesetzt: {facts}.",
    save: "Speichern",
    cancel: "Abbrechen",
    giveBack: "Von Hand gesetzte Angaben verwerfen",
    saved: "Fach und Klassen sind gespeichert.",
    saveFailed: "Fach und Klassen wurden nicht gespeichert.",
    wrongSpan: "„Bis Klasse“ darf nicht unter „Von Klasse“ liegen. Fülle beide aus oder keine.",
    nothing: "Du hast nichts geändert.",
    // by the ids the backend counts by (app/domain/subjects.py, school_forms.py, grades.py)
    subjects: {
      arbeitslehre: "Arbeitslehre",
      astronomie: "Astronomie",
      biologie: "Biologie",
      chemie: "Chemie",
      chinesisch: "Chinesisch",
      deutsch: "Deutsch",
      englisch: "Englisch",
      ethik: "Ethik",
      franzoesisch: "Französisch",
      geographie: "Erdkunde/Geographie",
      geschichte: "Geschichte",
      gesellschaftslehre: "Gesellschaftslehre",
      griechisch: "Griechisch",
      informatik: "Informatik",
      italienisch: "Italienisch",
      kunst: "Kunst",
      latein: "Latein",
      mathematik: "Mathematik",
      musik: "Musik",
      naturwissenschaften: "Naturwissenschaften",
      "naturwissenschaften-technik": "NaWi/Technik",
      "neuere-sprachen": "Neuere Sprachen",
      paedagogik: "Pädagogik",
      philosophie: "Philosophie",
      "philosophie-ethik": "Philosophie/Ethik",
      physik: "Physik",
      politik: "Politik/Sozialkunde",
      "politik-wirtschaft": "Wirtschaft/Politik/Sozialkunde",
      polnisch: "Polnisch",
      portugiesisch: "Portugiesisch",
      psychologie: "Psychologie",
      rechtskunde: "Rechtskunde",
      religion: "Religion",
      russisch: "Russisch",
      sachunterricht: "Sachunterricht",
      sorbisch: "Sorbisch",
      spanisch: "Spanisch",
      sport: "Sport",
      technik: "Technik",
      theater: "Theater/Darstellendes Spiel",
      tuerkisch: "Türkisch",
      werken: "Werken/Technik",
      wirtschaft: "Wirtschaft",
      wirtschaftslehre: "Wirtschaftslehre",
    },
    schoolForms: {
      grundschule: "Grundschule",
      hauptschule: "Hauptschule",
      realschule: "Realschule",
      "mehrere-bildungsgaenge": "Schule mit mehreren Bildungsgängen",
      gesamtschule: "Gesamtschule",
      gymnasium: "Gymnasium",
      foerderschule: "Förderschule",
      berufliche: "Berufliche Schule",
    },
    stages: {
      early: "Elementarbereich",
      primary: "Primarstufe",
      lower_secondary: "Sekundarstufe I",
      upper_secondary: "Sekundarstufe II",
      vocational: "Berufliche Bildung",
      higher: "Hochschule",
      continuing: "Weiterbildung",
    },
  },
  // What curricula are held here, by country and subject (HoldingsView.vue, plan M4 A4). No wording here says that
  // there is no curriculum: nothing lies here is all the table knows
  holdings: {
    heading: "Bestand",
    lead: "Im Bildungsbereich „{sector}“ {count|liegt|liegen} hier {count} {count|Lehrplan|Lehrpläne} (Stand {time}).",
    leadFiltered: "Zu deiner Auswahl im Bildungsbereich „{sector}“ {count|liegt|liegen} hier {count} {count|Lehrplan|Lehrpläne} (Stand {time}).",
    emptyCell: "„Hier nichts“ heißt nur: Hier liegt keiner, nicht: Es gibt keinen.",
    elsewhere: "Eigene Entwürfe und frühere Revisionen findest du unter „Lehrpläne“.",
    leftOut: "Fächer, zu denen hier nichts liegt und das Register nichts kennt, stehen nicht in der Tabelle.",
    loading: "Der Bestand wird geladen …",
    loadFailed: "Der Bestand wurde nicht geladen.",
    emptyTitle: "Hier liegt noch kein Lehrplan",
    emptySelection: "Zu deiner Auswahl liegt hier nichts",
    emptyBody: "Auch das Register kennt dazu keinen. Das heißt nur: Hier liegt nichts, nicht: Es gibt nichts.",
    caption: "Lehrpläne nach Fach und Land",
    // names the box that scrolls the table, for whoever reaches it by keyboard
    scrollLabel: "Tabelle des Bestands",
    // over the table while it is wider than its box
    goesOn: "Die Tabelle geht nach rechts weiter. Scrolle in ihr seitwärts, dann siehst du alle Länder.",
    columns: { subject: "Fach", total: "Alle Länder" },
    withoutSubject: "Ohne Fach",
    // under the list of a narrow screen, which leaves the empty cells out
    restNarrow: "In den Ländern, die bei einem Fach nicht genannt sind, liegt hier nichts.",
    // what a cell is of: "Physik, Bayern"
    place: "{line}, {country}",
    cellTitle: "{place} – Bestand",
    back: "Zum ganzen Bestand",
    cell: {
      plans: "{count} {count|Lehrplan|Lehrpläne}",
      withOlder: "{count} {count|Lehrplan|Lehrpläne}, ältere Ausgabe vorhanden",
      onlyOlder: "hier nur {count|eine ältere Ausgabe|ältere Ausgaben}",
      known: "hier nichts · im Register bekannt",
      nothing: "hier nichts",
      nothingHere: "Hier liegt nichts.",
      of: "{place}: {words}",
    },
    filter: {
      stage: "Stufe",
      anyStage: "jede Stufe",
      schoolForm: "Schulform",
      anySchoolForm: "jede Schulform",
      unknown: "nicht bekannt",
    },
    notes: {
      severalCountries: "Ein Lehrplan für mehrere Länder steht bei jedem davon. In der Summe zählt er einmal.",
      severalSubjects: "Ein Lehrplan mit mehreren Fächern steht bei jedem davon. Insgesamt zählt er einmal.",
      olderEditions: "{count} ältere {count|Ausgabe zählt|Ausgaben zählen} nicht mit, weil es hier eine neuere gibt.",
      withoutStage: "Bei {count} {count|Lehrplan|Lehrplänen} ist die Stufe nicht bekannt. {count|Er fehlt|Sie fehlen} in dieser Auswahl.",
      withoutSchoolForm: "Bei {count} {count|Lehrplan|Lehrplänen} ist die Schulform nicht bekannt. {count|Er fehlt|Sie fehlen} in dieser Auswahl.",
      withoutSubject: "Bei {count} {count|Lehrplan|Lehrplänen} fehlt das Fach ganz oder zum Teil.",
      // of the whole sector, whatever is chosen
      notCounted: "{count} {count|Lehrplan|Lehrpläne} dieses Bildungsbereichs {count|ist|sind} noch nicht vollständig eingeordnet.",
      olderRules: "{count} {count|Lehrplan|Lehrpläne} dieses Bildungsbereichs {count|ist|sind} noch nach früheren Regeln eingeordnet.",
    },
    plansHeading: "Lehrpläne hier",
    // where the table did not load, their number is not known
    showOlderAny: "Ältere Ausgaben zeigen",
    showOlder: "{count} ältere {count|Ausgabe|Ausgaben} zeigen",
    known: {
      heading: "Im Register bekannt",
      note: "Eine Adresse im Register ist noch kein Lehrplan hier. Deshalb zählt sie oben nicht mit.",
      filtered: "Einträge, deren {facts} das Register nicht nennt, fehlen in dieser Auswahl.",
      or: " oder ",
      shown: "{shown} von {total} {total|Adresse|Adressen}",
      none: "Das Register kennt hier keine Adresse.",
      loadFailed: "Die Einträge des Registers wurden nicht geladen.",
      moreFailed: "Weitere Einträge wurden nicht geladen.",
    },
  },
  // The source register: the curriculum documents and what may be done with them.
  sources: {
    heading: "Quellen",
    // an entry with neither title, address nor file (registerWords.ts entryName)
    untitled: "Eintrag ohne Titel",
    intro:
      "Das Register der Lehrplandokumente: was hochgeladen oder von einer Adresse abgerufen " +
      "wurde, wie weit es ist und unter welchen Rechten es steht.",
    addHeading: "Dokument hinzufügen",
    upload: {
      heading: "Datei hochladen",
      fileLabel: "Datei",
      fileHint: "PDF, Word (DOCX), RTF, HTML, Markdown, Text (UTF-8) oder Turtle, bis {limit} MB.",
      // where the limit did not load: the server still says it on a refusal
      fileHintNoLimit: "PDF, Word (DOCX), RTF, HTML, Markdown, Text (UTF-8) oder Turtle.",
      titleLabel: "Titel",
      titleHint: "Ohne Titel trägt der Eintrag den Namen der Datei.",
      submit: "Hochladen",
      busy: "Wird hochgeladen …",
      done: "„{title}“ steht jetzt im Register.",
      failed: "Die Datei wurde nicht hochgeladen.",
      errors: {
        missing: "Wähle eine Datei aus.",
        tooLarge: "Die Datei ist größer als {limit} MB. Verkleinere sie oder teile sie auf.",
      },
    },
    import: {
      heading: "Von einer Adresse abrufen",
      urlLabel: "Adresse (URL)",
      urlHint: "Der Server lädt das Dokument selbst herunter; das dauert meist nur einige Sekunden.",
      titleLabel: "Titel",
      titleHint: "Ohne Titel trägt der Eintrag den Namen der Datei unter der Adresse.",
      submit: "Abrufen",
      busy: "Wird gestartet …",
      started: "Der Abruf von „{title}“ läuft.",
      failed: "Der Abruf wurde nicht gestartet.",
      // a second start would make a second entry
      startUnknown:
        "Auf den Start kam keine brauchbare Antwort. Lade die Seite neu und sieh zuerst im Register nach, ob die Quelle " +
        "schon da ist.",
      errors: {
        missing: "Gib eine Adresse ein.",
        scheme: "Das ist keine Webadresse. Eine Webadresse beginnt mit https:// oder http://.",
        spaces: "Die Adresse enthält Leerzeichen. Kopiere sie noch einmal aus der Adresszeile des Browsers.",
        tooLong:
          "Die Adresse ist länger als {limit} {limit|Zeichen|Zeichen}. Nimm die Adresse des Dokuments selbst, oft ohne den Teil " +
          "nach dem Fragezeichen.",
        credentials:
          "Die Adresse enthält einen Namen oder ein Kennwort. Der Server ruft nur frei zugängliche Adressen ab: " +
          "Lade die Datei stattdessen hoch.",
      },
    },
    jobs: {
      // the fetches and checks started on the page
      heading: "Aufträge",
    },
    // The check of the seed, an admin's (CheckStart.vue)
    check: {
      heading: "Saat prüfen",
      intro:
        "Fragt die Adresse jedes Kandidaten einmal ab: ob sie erreichbar ist, was dort liegt und wie groß es ist. " +
        "Gespeichert wird nur das Ergebnis. Die Prüfung beachtet robots.txt, fragt jeden Server höchstens alle " +
        "paar Sekunden und umgeht keine Sperre; bei vielen Adressen dauert sie eine Stunde und länger.",
      start: "Prüfung starten",
      confirmTitle: "Prüfung der Saat starten?",
      confirmMessage:
        "Der Server fragt jetzt die Adressen aller Kandidaten bei fremden Servern ab. Die Prüfung läuft im " +
        "Hintergrund weiter, auch wenn du die Seite verlässt; eine spätere Prüfung fragt nur, was noch offen ist.",
      confirm: "Prüfung starten",
      // an event, not a state: the line stays once the check has ended
      started: "Die Prüfung wurde gestartet; wie weit sie ist, zeigt die Liste der Aufträge.",
      running: "Eine Prüfung lief schon; wie weit sie ist, zeigt die Liste der Aufträge.",
      failed: "Die Prüfung wurde nicht gestartet.",
      jobLabel: "Prüfung der Saat",
    },
    register: {
      heading: "Register",
      columns: {
        title: "Titel",
        provenance: "Herkunft",
        status: "Stand",
        rights: "Rechte",
        added: "Hinzugefügt",
      },
      // Names the box that scrolls the table on a narrow screen, for whoever reaches it by keyboard.
      scrollLabel: "Registertabelle",
      noFile: "noch keine Datei",
      mine: "von dir",
      emptyTitle: "Noch keine Quellen",
      emptyBody: "Lade oben eine Datei hoch oder gib eine Adresse an. Der Eintrag erscheint dann hier.",
      loadFailed: "Das Register wurde nicht geladen.",
      shown: "{shown} von {total} {total|Eintrag|Einträgen}",
      more: "Weitere laden",
      moreFailed: "Weitere Einträge wurden nicht geladen.",
      reloadFailed: "Das Register wurde nicht neu geladen; es zeigt den Stand von vorher.",
      // Beside the heading while what the register shows is read again (SourcesView.vue)
      reading: "Wird neu geladen …",
    },
    // What the register shows (RegisterFilter.vue)
    filter: {
      legend: "Anzeigen",
      candidates: "Nur Kandidaten",
      candidatesHint:
        "Einträge aus Vergleichsdatensatz und Länderrecherche, deren Datei noch fehlt – das, was die " +
        "Prüfung der Saat ansieht.",
      status: "Stand",
      anyStatus: "jeder Stand",
      // in the title or the address, sent with its button or Enter
      search: "Titel oder Adresse durchsuchen",
      searchButton: "Suchen",
      country: "Land",
      anyCountry: "jedes Land",
      none: "Kein Eintrag passt zu diesem Filter.",
      emptyTitle: "Kein Eintrag passt",
      // by what is set; {label} is the checkbox's own label, {any} the status list's first choice
      emptyBody: {
        candidates: "Nimm „{label}“ zurück, um alle Einträge zu sehen.",
        status: "Wähle einen anderen Stand oder „{any}“.",
        both: "Nimm „{label}“ zurück oder wähle einen anderen Stand.",
        search: "Ändere die Suche oder das Land, oder nimm sie zurück.",
      },
    },
    // Where an entry comes from (backend app/sources/register.py, Provenance). Read
    // as messages.sources.provenance[value], not by t(): a value holds a dot.
    provenance: {
      upload: "Upload",
      url: "Adresse",
      "vergleichsdatensatz-v62.493": "Vergleichsdatensatz",
      laenderrecherche: "Länderrecherche",
      ttl: "Turtle-Import",
      recherche: "Recherche",
      redaktion: "Redaktion",
    },
    // How far the register has come with it (RegisterStatus)
    status: {
      unchecked: "ungeprüft",
      reachable: "erreichbar",
      unreachable: "nicht erreichbar",
      acquired: "Datei liegt vor",
    },
    // On what terms it may be used (RightsStatus)
    rights: {
      amtlich: "amtliches Werk",
      offen_lizenziert: "offen lizenziert",
      geschuetzt: "geschützt",
      unklar: "ungeklärt",
    },
    // Whose curriculum it is, by the code of ISO 3166-2:DE the seeds give. Read as
    // messages.sources.countries[value], not by t(): a code holds a hyphen.
    countries: {
      DE: "Bund",
      "DE-BB": "Brandenburg",
      "DE-BE": "Berlin",
      "DE-BW": "Baden-Württemberg",
      "DE-BY": "Bayern",
      "DE-HB": "Bremen",
      "DE-HE": "Hessen",
      "DE-HH": "Hamburg",
      "DE-MV": "Mecklenburg-Vorpommern",
      "DE-NI": "Niedersachsen",
      "DE-NW": "Nordrhein-Westfalen",
      "DE-RP": "Rheinland-Pfalz",
      "DE-SH": "Schleswig-Holstein",
      "DE-SL": "Saarland",
      "DE-SN": "Sachsen",
      "DE-ST": "Sachsen-Anhalt",
      "DE-TH": "Thüringen",
    },
  },
  // One register entry's page (SourceDetailView.vue)
  entryPage: {
    // the page's heading until the entry names it
    heading: "Registereintrag",
    back: "Zurück zum Register",
    // a seed's candidate without its file, for a reader who cannot have it fetched, or one without an address
    candidateNext:
      "Zu diesem Kandidaten gibt es noch keine Datei. Hat er eine Adresse, kann die Redaktion sie hier abrufen " +
      "lassen. Willst du selbst mit dem Dokument arbeiten, lade es im Register hoch oder gib dort seine Adresse " +
      "an – daraus entsteht ein eigener Eintrag.",
    // an editor has a candidate's file fetched (CandidateFetch.vue)
    fetch: {
      heading: "Datei abrufen",
      intro:
        "Der Server ruft die Datei von der Adresse des Eintrags ab, danach kannst du sie umwandeln. Er beachtet " +
        "robots.txt, fragt den fremden Server höchstens alle paar Sekunden und umgeht keine Sperre.",
      start: "Datei abrufen",
      jobLabel: "Abruf der Datei",
      started: "Die Datei wird abgerufen.",
      notStarted: "Der Abruf wurde nicht gestartet.",
      // another editor's fetch: its job is theirs alone to read
      following: "Jemand aus der Redaktion lässt die Datei gerade abrufen. Die Seite zeigt es an, sobald sie da ist.",
      done: "Die Datei ist da.",
      stopped: "Der Abruf wurde abgebrochen.",
      failed: "Die Datei wurde nicht abgerufen.",
      // why, where the general words (jobs.failures) have the reader take another address: a candidate's stays
      failures: {
        url_not_allowed:
          "Die Adresse oder eine Weiterleitung lässt sich nicht auflösen, führt in ein internes Netz oder ist zu " +
          "lang; der Server ruft sie nicht ab. Findest du das Dokument im Browser, lade es im Register hoch.",
        unsupported_type:
          "Unter der Adresse liegt keine Datei, die Curricarta lesen kann. Findest du das Dokument im Browser, " +
          "lade es im Register hoch.",
        too_many_redirects:
          "Die Adresse leitet immer weiter, ohne bei einer Datei anzukommen. Findest du das Dokument im Browser, " +
          "lade es im Register hoch.",
      },
      restsUntil: "Der fremde Server hat um eine Pause gebeten. Ein neuer Abruf lohnt sich ab {moment}.",
    },
    // an editor takes a wrong file off an entry of no account (FileRemoval.vue)
    removal: {
      open: "Datei entfernen",
      title: "Datei entfernen?",
      message:
        "Die Datei „{name}“ wird vom Eintrag genommen und mit ihrer Umwandlung in Blöcke gelöscht, falls kein " +
        "anderer Eintrag dieselbe Datei hat. Der Eintrag ist danach wieder ein Kandidat, und du kannst die Datei neu " +
        "abrufen lassen. Die Rechte sind dann wieder ungeklärt, ohne Beleg und Lizenz; nur „geschützt“ bleibt. Der " +
        "Titel bleibt auch: Prüfe ihn, wenn die neue Datei ein anderes Werk ist. Vermerkt bleibt, wann und woher die " +
        "Datei kam. Rückgängig machen kannst du das nicht.",
      confirm: "Entfernen",
      done: "Die Datei ist entfernt. Der Eintrag ist wieder ein Kandidat.",
      failed: "Die Datei wurde nicht entfernt.",
      unknown: "Es kam keine Antwort. Lade die Seite neu und sieh nach, ob die Datei noch da ist.",
      jobOpen: "Der Abruf oder eine Umwandlung der Datei läuft noch. Das geht, sobald der Auftrag fertig ist.",
    },
    loadFailed: "Der Eintrag wurde nicht geladen.",
    notFoundTitle: "Diesen Eintrag gibt es nicht",
    notFoundBody: "Oder dein Konto sieht ihn nicht. Das Register zeigt alle Einträge, die du sehen darfst.",
    facts: {
      heading: "Eintrag",
      provenance: "Herkunft",
      status: "Stand",
      rights: "Rechte",
      license: "Lizenz",
      rightsEvidence: "Rechtebeleg",
      sourceType: "Art der Quelle",
      country: "Land",
      address: "Adresse",
      file: "Datei",
    },
    // the rights status with its evidence and licence, set by an editor (SourceRights.vue)
    rights: {
      heading: "Rechtestatus ändern",
      status: "Rechtestatus",
      seen: "Das sehen andere von einem freigegebenen Lehrplan aus dieser Quelle:",
      publishedNone: "Aus dieser Quelle ist noch kein Lehrplan freigegeben.",
      publishedSome:
        "Aus dieser Quelle {count|ist|sind} {count} {count|Lehrplan|Lehrpläne} freigegeben. Für {count|ihn|sie} gilt " +
        "ein neuer Status, sobald du ihn speicherst.",
      publishedUnknown:
        "Ob aus dieser Quelle schon Lehrpläne freigegeben sind, wurde nicht geladen. Für sie gilt ein neuer Status, " +
        "sobald du ihn speicherst.",
      evidenceHint:
        "Worauf sich der Status stützt, mit Fundstelle. Jeder neue Status außer „ungeklärt“ braucht seinen eigenen Beleg.",
      tooLong: "Kürze den Text auf höchstens {most} {most|Zeichen|Zeichen}.",
      // the server refuses the field's text, whatever was taken out of it before (plainText.ts)
      unfit: "Der Server nimmt diesen Text nicht an. Tippe ihn von Hand, statt ihn einzufügen.",
      evidenceMissing: "Gib an, worauf sich dieser Status stützt.",
      licenseHint: "So, wie die Quelle sie nennt. Bei „offen lizenziert“ ist sie nötig.",
      licenseMissing: "Nenne die Lizenz: „offen lizenziert“ geht nicht ohne sie.",
      save: "Rechtestatus speichern",
      saved: "Der Rechtestatus ist gespeichert.",
      unchanged: "Nichts geändert: Es gilt weiter „{rights}“.",
      // of the register's own file: an open status opens it to every account by itself
      fileOpen:
        "Auch ohne freigegebenen Lehrplan kann dann jedes Konto den vollständigen Text der Quelldatei lesen, falls die " +
        "Administration ihn nicht sperrt.",
      // asked once more before a status that opens the wording is saved; how many are published follows
      opensTitle: "Wortlaut für andere öffnen?",
      opens:
        "Andere können dann den Wortlaut lesen: den der freigegebenen Lehrpläne und den vollständigen Text der " +
        "Quelldatei, falls die Administration ihn nicht sperrt.",
      // of an account's own file with nothing published of it: that alone opens it
      opensLater:
        "Sobald ein Lehrplan daraus freigegeben ist, können andere seinen Wortlaut lesen und den vollständigen Text der " +
        "Quelldatei, falls die Administration ihn nicht sperrt.",
      // others changed the entry, or what is published of it, since the page showed it (rightsSaving.ts): what of this
      // is so, how it stands, how many are published, what to do
      changedMeanwhile: "Es wurde nichts gespeichert, denn die Quelle oder ihre Freigaben haben sich inzwischen geändert.",
      lostMeanwhile: "Ob deine Eingaben gespeichert wurden, ist nicht bekannt. Inzwischen hat jemand die Quelle geändert.",
      nowStands: "Der Rechtestatus ist jetzt „{rights}“.",
      checkAgain: "Prüfe deine Eingaben und speichere dann noch einmal.",
      leave: "Deine Eingaben zum Rechtestatus sind nicht gespeichert. Gehst du weiter, gehen sie verloren.",
      saveFailed: "Der Rechtestatus wurde nicht gespeichert.",
      // the answer did not come, nor the entry read again
      saveUnknown: "Ob der Rechtestatus gespeichert ist, ist nicht bekannt. Lade die Seite neu und sieh nach.",
    },
    // How the entry's file came into the register, each time it came (Acquisition)
    acquisitions: {
      heading: "Erwerb der Datei",
      method: "Art",
      acquiredAt: "Zeitpunkt",
      receivedName: "Angekommen als",
      // the address asked first, then each one it led on to
      chain: "Adressen des Abrufs",
    },
    acquisitionMethod: {
      upload: "hochgeladen",
      url: "von einer Adresse abgerufen",
    },
    // Who publishes the copy (SourceType)
    sourceType: {
      amtlich: "amtliche Stelle",
      archiv: "Archivkopie",
      spiegel: "Spiegel, gekennzeichnet",
      sekundaer: "Sekundärquelle",
    },
    seed: {
      heading: "Aus der Saat",
      dataset: "Datensatz",
      schoolForm: "Schulform",
      stage: "Bildungsstufe",
      subject: "Fach",
      grades: "Jahrgänge",
      gradeRange: "{from}–{to}",
      binding: "Verbindlichkeit",
      archive: "Archivkopie",
      archiveOpen: "Archivkopie öffnen",
      evidence: "Beleg",
    },
    // Where a land's research read the row (Evidence)
    evidence: {
      E: "im Dokument selbst gefunden",
      S: "aus einer zweiten Quelle",
    },
    check: {
      heading: "Prüfung der Adresse",
      none: "Die Adresse wurde noch nicht geprüft.",
      outcome: "Ergebnis",
      statusCode: "Antwort des Servers",
      kind: "Art der Datei",
      size: "Größe",
      checkedAt: "Geprüft",
    },
    // What the check found (CheckOutcome)
    outcome: {
      reachable: "erreichbar",
      too_large: "erreichbar, aber größer, als ein Upload sein darf",
      refused: "vom Server verweigert",
      throttled: "der Server bat um eine Pause; eine spätere Prüfung fragt noch einmal",
      server_error: "Fehler beim Server",
      unavailable: "gerade nicht erreichbar; eine spätere Prüfung fragt noch einmal",
      unreachable: "nicht erreichbar",
      robots: "laut robots.txt nicht abzurufen",
    },
    // What lies at the address (DetectedKind)
    kind: {
      pdf: "PDF",
      docx: "Word (DOCX)",
      rtf: "RTF",
      html: "Webseite (HTML)",
      other: "andere Datei",
    },
    notes: {
      heading: "Zugangsnotizen",
      intro: "Hinweise des Vergleichsdatensatzes zu Land, Schulform und Fach: gesperrte Portale und Umwege.",
      none: "Keine Zugangsnotiz für Land, Schulform und Fach dieses Eintrags.",
    },
  },
  // An entry's file converted into blocks (ConversionPanel.vue, conversionWords.ts). Not
  // "conversion": the guards read "conversion.status" in a template as a key of the group.
  conversions: {
    heading: "Umwandlung in Blöcke",
    // of an entry whose file is not the reader's: what is published of it stands below on the same page
    hidden:
      "Die Datei selbst und ihren umgewandelten Text sieht nur die Redaktion. Freigegebene Lehrpläne daraus stehen " +
      "unter „Dokumente“.",
    intro:
      "Die Umwandlung liest die Datei in Blöcke: Absätze, Überschriften, Tabellen, bei PDFs auch Kopf- und " +
      "Fußzeilen, " +
      "jeden mit einer ID, über die spätere Schritte ihn zitieren. Sie läuft im Hintergrund weiter, auch wenn du " +
      "die Seite verlässt.",
    start: "In Blöcke umwandeln",
    // an event, not a state: the line stays once the job has ended
    started: "Die Umwandlung wurde gestartet.",
    startFailed: "Die Umwandlung wurde nicht gestartet.",
    loadFailed: "Der Stand der Umwandlung wurde nicht geladen.",
    jobLabel: "Umwandlung in Blöcke",
    // waiting with no job this reader may follow (another account's, an editor's start)
    following: "Die Umwandlung wartet oder läuft; diese Seite fragt nach, bis sie fertig ist.",
    done: "Die Umwandlung ist fertig: {pages} {pages|Seite|Seiten} gelesen.",
    failed: "Die Umwandlung ist gescheitert.",
    facts: {
      pages: "Seiten",
      engine: "Werkzeug",
      finishedAt: "Abgeschlossen",
    },
    findingsHeading: "Befunde",
    noFindings: "Die Umwandlung fand nichts Auffälliges im Text.",
    showBlocks: "Blöcke ansehen",
    // the job was cancelled before it ended (a conversion's error_code "cancelled")
    cancelled: "Sie wurde abgebrochen. Starte sie neu, wenn du die Blöcke brauchst.",
    // the same, on the entry's page, where the cancel is the reader's own doing: no failure
    stopped: "Die Umwandlung wurde abgebrochen. Starte sie neu, wenn du die Blöcke brauchst.",
    // the same where no engine the service offers reads the file any more: no start (noRestart follows)
    cancelledNoStart: "Die Umwandlung wurde abgebrochen.",
    noRestart:
      "Neu starten lässt sie sich erst, wenn der Dienst wieder ein Werkzeug anbietet, das diese Datei liest; " +
      "frag dafür die Administration.",
    // its job failed again and again on the service, not on the file (a conversion's "handler_error")
    handlerError:
      "Sie ist mehrmals gescheitert, ohne dass sich die Datei als Ursache zeigte. Versuch es später noch " +
      "einmal; bleibt es dabei, melde es der Administration.",
    pageRange: "{from}–{to}",
    // a sign of the document, quoted in a sentence of the page
    quoted: "„{text}“",
    // what the conversion noticed in the text (backend FindingCode)
    findings: {
      unmapped_symbol:
        "{count} {count|Zeichen|Zeichen} einer Symbolschrift ({codepoint}) auf {pageCount|Seite|Seiten} {pages} " +
        "nicht zugeordnet; in den Blöcken {count|steht es|stehen sie} unverändert, oft als Aufzählungszeichen.",
      encoding_suspect:
        "Die Textebene wirkt beschädigt: {count} {count|verdächtiges Zeichen|verdächtige Zeichen} ({share} des Texts), " +
        "etwa {examples}. Prüfe die Blöcke, bevor du aus ihnen zitierst.",
      // text the conversion left out of the blocks, its signs counted, by why (backend DropReason)
      text_dropped: {
        vertical:
          "{count} {count|Zeichen|Zeichen} Text auf {pageCount|Seite|Seiten} {pages} {count|steht|stehen} " +
          "senkrecht oder gedreht, oft ein Vermerk am Rand; die Blöcke lassen {count|es|sie} aus.",
        off_page:
          "{count} {count|Zeichen|Zeichen} Text auf {pageCount|Seite|Seiten} {pages} {count|steht|stehen} " +
          "außerhalb der sichtbaren Seite; die Blöcke lassen {count|es|sie} aus, denn niemand sieht " +
          "{count|es|sie} beim Lesen.",
        tiny:
          "{count} {count|Zeichen|Zeichen} Text auf {pageCount|Seite|Seiten} {pages} {count|ist|sind} kleiner " +
          "als ein Punkt gesetzt und beim Lesen nicht zu sehen; die Blöcke lassen {count|es|sie} aus.",
        unplaced:
          "{count} {count|Zeichen|Zeichen} Text auf {pageCount|Seite|Seiten} {pages} {count|hat|haben} in der " +
          "Datei keinen gültigen Platz; die Blöcke lassen {count|es|sie} aus.",
        hidden:
          "{count} {count|Zeichen|Zeichen} Text auf {pageCount|Seite|Seiten} {pages} {count|ist|sind} in der " +
          "Datei verborgen und beim Lesen nicht zu sehen; die Blöcke lassen {count|es|sie} aus.",
      },
      // pages read by text recognition (OCR), the least sure page's confidence as a share
      ocr_read:
        "{pageCount|Seite|Seiten} {pages} {pageCount|ist|sind} eingescannt und {pageCount|wurde|wurden} per Texterkennung " +
        "gelesen; Wörter können falsch erkannt sein (Sicherheit auf der unsichersten Seite im Mittel {confidence}). " +
        "Prüfe Zitate von dort am Original.",
      // a DOCX or an HTML page has no pages: the conversion cuts it into pages of about so many signs
      flow_pages:
        "Die Datei hat keine festen Seiten wie ein PDF. Die Umwandlung teilt sie in Abschnitte von rund {signs} " +
        "{signs|Zeichen|Zeichen} und zählt jeden als Seite – in Zitaten und im Seitenkontingent; ein Absatz wird dabei nicht geteilt.",
      // a finding the page has no words for yet, or whose numbers did not come
      other: "Ein Befund, den diese Seite noch nicht beschreibt: {code}.",
    },
    // text a DOCX or an HTML page hides from its reader, left out before the file was cut into pages: on no
    // page (a text_dropped finding without pages, by its reason)
    unpagedDrops: {
      hidden:
        "{count} {count|Zeichen|Zeichen} Text {count|ist|sind} in der Datei als verborgen markiert oder " +
        "unsichtbar gesetzt – etwa ausgeblendet oder nur für Vorleseprogramme versteckt –; die Blöcke lassen " +
        "{count|es|sie} aus.",
      tiny:
        "{count} {count|Zeichen|Zeichen} Text {count|ist|sind} kleiner als ein Punkt gesetzt und beim Lesen " +
        "nicht zu sehen; die Blöcke lassen {count|es|sie} aus.",
    },
  },
  // The blocks of an entry's converted file, a page at a time (ConversionView.vue)
  conversionPage: {
    // a block the anchors of the row chosen in a document's tree name (BlockList.vue)
    cited: "Beleg",
    // the page's heading until the entry names it
    heading: "Blöcke",
    back: "Zurück zum Eintrag",
    intro:
      "Die Blöcke der Datei, Seite für Seite, so wie die Umwandlung sie gelesen hat. Mit der ID eines Blocks " +
      "oder einer Tabellenzelle zitieren spätere Schritte die Stelle.",
    // the browser's title: the entry, and the page shown
    tabTitle: "{title}, Seite {page}",
    loadFailed: "Die Blöcke wurden nicht geladen.",
    pageFailed: "Die Blöcke dieser Seite wurden nicht geladen.",
    hiddenTitle: "Nur für die Redaktion",
    notConvertedTitle: "Noch keine Blöcke",
    failedBody: "Die Umwandlung ist gescheitert. Warum, und wie du sie neu startest, zeigt die Seite des Eintrags.",
    toEntry: "Zur Seite des Eintrags",
    pageHeading: "Seite {page} von {pages}",
    printed: "Gedruckte Seitenzahl: {printed}",
    // what a screen reader hears once a page the reader moved to shows
    announce: "Seite {page} von {pages}: {count} {count|Block|Blöcke}.",
    emptyTitle: "Auf dieser Seite steht kein Text",
    emptyBody: "Die Umwandlung fand hier weder Text noch Tabelle, etwa weil die Seite nur ein Bild trägt.",
    noPageTitle: "Diese Seite gibt es nicht",
    noPageBody: "Die Datei hat {pages} {pages|Seite|Seiten}.",
    firstPage: "Zur ersten Seite",
    pager: {
      // names the landmark, so a screen reader can list it and jump to it by name
      label: "Seiten",
      previous: "Vorige Seite",
      next: "Nächste Seite",
      field: "Seite",
      of: "von {pages}",
      go: "Anzeigen",
      invalid: "Gib eine Seite von 1 bis {pages} an.",
    },
    // what a block is, where it is more than text (backend BlockKind). Read as
    // messages.conversionPage.kind[value]: a value holds an underscore.
    kind: {
      table: "Tabelle",
      page_header: "Kopfzeile",
      page_footer: "Fußzeile",
    },
    bold: "fett",
    italic: "kursiv",
    // a table begun on an earlier page, at the top of a page it runs on to
    continued: "Fortsetzung von Seite {page}",
    tableStart: "Zum Anfang auf Seite {page}",
    table: {
      caption: "Tabelle {table}",
      continuedCaption: "Tabelle {table}, Fortsetzung",
      // a cell of a table that runs on from the page before
      onPage: "auf Seite {page}",
    },
  },
  // A job the page follows (jobWatch.ts), and why one failed (jobMessages.ts).
  jobs: {
    status: {
      queued: "Wartet",
      running: "Läuft",
      done: "Fertig",
      failed: "Fehlgeschlagen",
      cancelled: "Abgebrochen",
    },
    // what a screen reader hears on each change
    announce: "{label}: {status}",
    // how long a job has run or waited, in whole minutes and hours (JobProgress.vue)
    runningFor: "läuft seit {minutes} {minutes|Minute|Minuten}",
    runningJustNow: "läuft seit weniger als einer Minute",
    runningForHours: "läuft seit {hours} {hours|Stunde|Stunden} und {minutes} {minutes|Minute|Minuten}",
    runningForHoursOnly: "läuft seit {hours} {hours|Stunde|Stunden}",
    waitingFor: "wartet seit {minutes} {minutes|Minute|Minuten}",
    waitingJustNow: "wartet seit weniger als einer Minute",
    waitingForHours: "wartet seit {hours} {hours|Stunde|Stunden} und {minutes} {minutes|Minute|Minuten}",
    waitingForHoursOnly: "wartet seit {hours} {hours|Stunde|Stunden}",
    // handed back to the queue after a try: it waits for the next
    waitingAgain: "wartet auf den nächsten Versuch",
    // a cancel from the page: asked first, then followed until the job has ended (JobProgress.vue)
    cancel: {
      button: "Abbrechen",
      name: "Auftrag „{label}“ abbrechen",
      title: "Auftrag abbrechen?",
      message:
        "„{label}“ wird beendet. Was schon fertig ist, bleibt erhalten; du kannst den Auftrag danach neu starten.",
      confirm: "Auftrag abbrechen",
      keep: "Weiterlaufen lassen",
      requested: "Abbruch angefordert – der Auftrag endet in Kürze.",
      ended: "Der Auftrag ist schon beendet.",
      gone: "Den Auftrag gibt es nicht mehr, oder er ist nicht deiner.",
      failed: "Der Abbruch hat nicht geklappt. Versuch es gleich noch einmal.",
    },
    // how far a job has come, as it reports it (JobProgress.vue, PROGRESS)
    progress: {
      checking: "{done} von {total} {total|Adresse|Adressen} angesehen",
      host_resting: "Der Server {host} möchte gerade nicht gefragt werden.",
      converting: "Die Datei wird in Blöcke umgewandelt; bei einer großen Datei dauert das einige Minuten.",
      // extract.run: the stages X1 to X5 of a document
      extract_profile: "Das Sprachmodell liest Titel, Geltung und Begriffe des Dokuments.",
      // a count of 0 too: the lexicon's patterns may type every heading
      extract_outline: "Die Gliederung wird gebaut. Überschriften, die das Sprachmodell einordnet: {headings}.",
      extract_segments: "Das Dokument wird in {units} {units|Arbeitspaket|Arbeitspakete} geteilt.",
      extract_frame:
        "Das Sprachmodell liest die Rahmenteile: Kompetenzmodelle, Operatoren, Legenden, Regeln und Ziele.",
      // a unit is done once written: those done stay when the job stops
      extract_statements:
        "Das Sprachmodell liest die Aussagen der Arbeitspakete: {done} von {total} {total|Paket|Paketen} fertig.",
      // X5 asks no model; its SHACL check of a long document may take minutes
      check_document:
        "Das Dokument wird geprüft: ob jeder Wortlaut in seinen Blöcken steht, ob die Angaben stimmig sind und ob sie den Regeln des Curriculum-Kerns genügen. Bei einem langen Dokument kann das einige Minuten dauern.",
      // X6: only the work packages with findings, each once a repair
      repair_units:
        "Das Sprachmodell liest die Arbeitspakete mit Befunden noch einmal: {done} von {total} {total|Paket|Paketen} fertig.",
      // the import of a MEM plan: its tree read at the endpoint, then its wordings looked for in the document
      mem_read: "Der Lehrplan wird bei MEM-Schule abgefragt.",
      mem_anchor:
        "Die Wortlaute des Lehrplans werden im Dokument gesucht. Bei einem langen Dokument kann das einige Minuten dauern.",
      // the interpretation: statements decomposed, texts embedded (no language model), concepts chosen
      interpret_decompose:
        "Das Sprachmodell zerlegt die Aussagen in Handlung und Gegenstand: {done} von {total} {total|Aussage|Aussagen} fertig.",
      interpret_embed:
        "Die Texte werden für die Suche nach ähnlichen Konzepten vorbereitet: {done} von {total} {total|Text|Texten} fertig.",
      interpret_link:
        "Den Texten des Dokuments werden Konzepte zugeordnet: {done} von {total} {total|Text|Texten} fertig.",
      // confirmed concepts looked up in Wikidata, the GND and ESCO by rule: one look-up a concept and source,
      // whose number is not known before (a new item has the GND looked up again)
      align_concepts:
        "Die bestätigten Konzepte werden in den Normdaten nachgeschlagen: bisher {done} {done|Abfrage|Abfragen}.",
      // the cases the rules left open: the model chooses among the entries found, or none
      align_choose:
        "Das Sprachmodell wählt für offene Fälle passende Einträge der Normdaten: {done} von {total} {total|Konzept|Konzepten} fertig.",
    },
    trouble: "Der Server antwortet gerade nicht; der Stand wird weiter abgefragt.",
    // why there is nothing left to ask (jobWatch.ts, JobGone); for a fetch and the seed's check alike
    goneReasons: {
      unauthorized: "Deine Anmeldung ist abgelaufen. Melde dich neu an; was der Auftrag erreicht hat, zeigt danach das Register.",
      forbidden: "Diesen Auftrag darf dein Konto nicht verfolgen. Rollen vergibt die Administration.",
      not_found: "Dieser Auftrag ist nicht mehr zu finden. Was er erreicht hat, zeigt das Register unten.",
    },
    failedUnknown: "Der Auftrag ist fehlgeschlagen. Versuch es noch einmal; scheitert er wieder, melde es der Administration.",
    failures: {
      // also a host that does not resolve: an internal name and a misspelt one answer alike
      url_not_allowed:
        "Die Adresse ließ sich nicht auflösen oder führt in ein internes Netz; der Server ruft sie nicht ab. " +
        "Prüfe sie im Browser; stimmt sie, lade die Datei stattdessen hoch.",
      download_refused:
        "Der fremde Server hat die Datei verweigert, etwa weil es sie dort nicht gibt. Prüfe die Adresse im Browser.",
      unsupported_type:
        "Unter der Adresse liegt keine Datei, die Curricarta lesen kann. Oft ist es eine Webseite, " +
        "die erst zum Dokument verlinkt: Nimm dann die Adresse des Dokuments selbst.",
      archive_too_large:
        "Die Datei unter der Adresse ist ein Archiv, das ausgepackt zu groß wird. Prüfe, ob es wirklich ein " +
        "Word-Dokument ist.",
      source_missing: "Der Registereintrag hat keine Adresse, die abgerufen werden könnte. Lege ihn mit der Adresse neu an.",
      file_too_large:
        "Die Datei unter der Adresse ist größer, als ein Upload sein darf. Lade eine kleinere Fassung herunter " +
        "und lade sie hoch, oder teile sie auf.",
      too_many_redirects:
        "Die Adresse leitet immer weiter, ohne bei einer Datei anzukommen. Öffne sie im Browser und nimm die " +
        "Adresse, bei der das Dokument erscheint.",
      bad_answer:
        "Der fremde Server hat so geantwortet, dass sich keine Datei daraus lesen ließ. Lade das Dokument im " +
        "Browser herunter und lade es hoch.",
      download_throttled:
        "Der fremde Server bittet, ihn seltener anzufragen. Versuch es später noch einmal, oder lade das " +
        "Dokument im Browser herunter und lade es hoch.",
      robots_forbidden:
        "Der fremde Server erlaubt den automatischen Abruf dieser Adresse nicht (robots.txt). Lade das Dokument im " +
        "Browser herunter und lade es im Register hoch.",
      host_resting:
        "Der fremde Server möchte gerade nicht gefragt werden oder antwortet nicht. Versuch es später noch einmal.",
      // a conversion into blocks (source.convert)
      conversion_gone: "Diese Umwandlung steht nicht mehr im Register, etwa weil ihre Datei entfernt wurde.",
      unreadable:
        "Die Datei lässt sich nicht lesen; sie ist vielleicht beschädigt. Öffnet sie sich in ihrem Programm, " +
        "speichere sie dort neu und lade sie noch einmal hoch.",
      too_many_pages:
        "Die Datei hat mehr Seiten, als Curricarta umwandelt; bei DOCX und HTML zählt ein Abschnitt " +
        "von rund 3000 Zeichen als Seite. Teile sie auf und lade die Teile einzeln hoch.",
      too_dense:
        "Eine Seite der Datei – bei DOCX und HTML ein einzelner Absatz oder eine Tabellenzeile – trägt weit mehr " +
        "Text, als eine Seite " +
        "fassen kann, oder eine Tabelle gibt weit mehr Zellen an, als eine Seite fasst; die Datei wurde nicht " +
        "umgewandelt. Prüfe, ob sie das Dokument selbst ist, und lade sonst " +
        "eine andere Fassung hoch.",
      needs_ocr:
        "Zu wenige Seiten der PDF-Datei tragen Text; sie ist wohl eingescannt, und diese Umwandlung liest keine " +
        "Scans. Starte sie neu: Bietet der Dienst eine Texterkennung an, liest er die Datei damit (das kostet Seiten " +
        "deines Kontingents). Sonst nimm eine Fassung mit Text.",
      empty:
        "Die Umwandlung fand außer Kopf- und Fußzeilen keinen Text. Prüfe, ob die Datei das Dokument selbst ist " +
        "und nicht nur sein Deckblatt.",
      timed_out:
        "Die Umwandlung hat länger gedauert, als sie darf. Versuch es später noch einmal; eine sehr große Datei " +
        "teile auf.",
      died:
        "Die Umwandlung wurde beendet, wohl weil sie zu viel Speicher brauchte. Teile die Datei auf, oder melde " +
        "es der Administration.",
      crashed:
        "Die Umwandlung ist an dieser Datei gescheitert; ein neuer Versuch ginge ebenso aus. Speichere die Datei " +
        "in ihrem Programm neu und lade sie noch einmal hoch, oder melde es der Administration.",
      not_pdf:
        "Die gespeicherte Datei ist nicht von der Art, die ihr Eintrag angibt, oder das gewählte Werkzeug liest " +
        "diese Art nicht. Lade sie neu hoch.",
      file_gone: "Die Datei fehlt im Speicher des Servers. Melde das bitte der Administration.",
      no_pages:
        "Das Konto, das diese Umwandlung mit Docling gestartet hat, hatte weniger Seiten übrig, als die Datei hat. " +
        "Ohne Docling umgewandelt kostet sie keine Seiten – eine eingescannte Datei, DOCX und HTML liest aber nur Docling; mehr " +
        "Seiten vergibt die Administration.",
      too_many_ocr_pages:
        "Mehr Seiten der PDF-Datei sind eingescannt, als eine Umwandlung per Texterkennung liest. Teile die Datei " +
        "auf und lade die Teile einzeln hoch.",
      handler_error:
        "Der Auftrag ist mehrmals gescheitert, etwa weil ein fremder Server nicht antwortete. " +
        "Versuch es später noch einmal.",
      result_not_storable: "Das Ergebnis ließ sich nicht speichern. Melde das bitte der Administration.",
      lease_lost: "Der Auftrag wurde unterbrochen, weil sein Dienst ausfiel. Versuch es noch einmal.",
      // extract.run, interpret.run and interpret.link (backend app/pipeline/run.py, asking.py, unit_question.py)
      // charged to the document's owner, whoever started it, and align.choose to who starts it (backend
      // app/pipeline/n2_choose.py); a new start goes on from the last stage done
      budget_exhausted:
        "Das Token-Budget des Kontos, auf das der Auftrag gebucht wird (bei einem Dokument das seines " +
        "Eigentümers), ist aufgebraucht; der Auftrag ist beendet. " +
        "Was schon fertig war, bleibt erhalten: Mit mehr Budget setzt ein neuer Start dort fort, wo er endete. " +
        "Bitte die Administration um mehr Budget.",
      // the watch after X2 and before the interpretation asks (backend app/pipeline/watch.py, n1_reckoned.py):
      // nothing of the rest was asked or charged
      run_over_budget:
        "Das restliche Token-Budget des Kontos, auf das der Auftrag gebucht wird (bei einem Dokument das seines " +
        "Eigentümers), reicht voraussichtlich nicht für den " +
        "Rest des Auftrags. Er wurde deshalb beendet, bevor das Sprachmodell weiter gefragt wurde. Was " +
        "schon fertig war, bleibt erhalten: Mit mehr Budget setzt ein neuer Start dort fort, wo er endete. " +
        "Bitte die Administration um mehr Budget, oder warte, bis laufende Aufträge fertig sind.",
      // a batch's cap holds no further request (backend app/db/batch_budget.py); what is done is not paid again
      batch_cap:
        "Die Obergrenze an Tokens, bis zu der die Kosten des Stapels freigegeben sind, reicht nicht für den Rest des Auftrags. " +
        "Er wurde deshalb beendet. Was schon fertig war, bleibt erhalten: Mit einer höheren Obergrenze geht es " +
        "dort weiter, wo er endete.",
      // the worker's model or its price is another than the batch was released for: nothing more was asked
      price_changed:
        "Das Sprachmodell oder sein Preis hat sich geändert, seit die Kosten des Stapels freigegeben wurden. Der " +
        "Auftrag wurde deshalb beendet, bevor das neue Modell gefragt wurde. Was schon fertig war, bleibt erhalten: " +
        "Sind die Kosten neu freigegeben, geht es dort weiter, wo er endete.",
      model_unanswered:
        "Das Sprachmodell hat auch nach mehreren Versuchen keine verwertbare Antwort geliefert. Starte den " +
        "Auftrag später noch einmal; scheitert er wieder, melde es der Administration.",
      // an answer cut at the output cap (backend app/pipeline/asking.py); the operator raises the limit
      answer_cut:
        "Eine Antwort des Sprachmodells wurde an der Längengrenze für Antworten abgeschnitten; dieser Teil " +
        "bleibt offen. Die Administration kann die Längengrenze für Antworten anheben.",
      model_not_configured: "Für das Sprachmodell ist kein Zugang eingerichtet. Melde das bitte der Administration.",
      // the provider refused a request for good: a 4xx but 408 and 429, or a 429 saying the credit at the
      // provider is spent (backend app/pipeline/side_by_side.py)
      model_refused:
        "Der Anbieter des Sprachmodells hat die Anfrage abgelehnt (Schlüssel, Modellname, Anfrage oder " +
        "aufgebrauchtes Guthaben beim Anbieter). Das kann nur die Administration beheben; ein neuer Start " +
        "hilft nicht.",
      // not even one section beside the title pages and the frame fits the model's context (extract.run), nor
      // any statement or text due beside the question (interpret.run, interpret.link), nor any concept
      // (align.choose, a job without a document)
      prefix_too_long:
        "Ein Text ist zu lang, als dass ihn das Sprachmodell zusammen mit dem Rest der Anfrage lesen könnte. " +
        "Melde es der Administration; geht es um ein Dokument, hilft es auch, das Dokument aufzuteilen.",
      document_gone: "Das Dokument gibt es nicht mehr; der Auftrag ist entfallen.",
      // a repair needs the extraction to have come to its check (X5), the interpretation a check of the
      // document as it stands
      document_not_checked:
        "Das Dokument ist noch nicht auf dem jetzigen Stand geprüft. Setze die Extraktion fort, oder prüfe das " +
        "Dokument nach einer Bearbeitung erneut; danach starte den Auftrag noch einmal.",
      // the editors took away a node a stage still wrote to, while it waited for the tree
      node_gone:
        "Ein Knoten wurde gelöscht, an dem die Stufe noch schreiben wollte. Eine neue Reparatur " +
        "lässt ihn aus; bleibt die Extraktion daran hängen, melde es der Administration.",
      // a step of the interpretation that still waited when the operators switched it off
      interpretation_locked:
        "Die Deutung ist auf diesem Server ausgeschaltet; der Auftrag wurde nicht ausgeführt. Einschalten kann sie " +
        "nur die Administration.",
      // an import from MEM-Schule: its wording is not handed to the model's provider
      not_interpretable:
        "Ein aus MEM-Schule übernommener Lehrplan wird nicht gedeutet: Sein Wortlaut geht nicht an den Anbieter " +
        "des Sprachmodells.",
      // no release of Wikidata, the GND or ESCO: the operators load them (backend app/authority/load.py)
      authority_not_loaded:
        "Auf diesem Server sind noch keine Normdaten geladen (Wikidata, GND, ESCO); es wurde nichts verknüpft. " +
        "Laden kann sie nur die Administration.",
      // the worker's model is not the one the API counted the open cases for (backend app/pipeline/n2_choose.py)
      other_model:
        "Für API und Worker sind verschiedene Sprachmodelle eingestellt; es wurde nichts gefragt und nichts gebucht. " +
        "Die Administration muss OPENAI_MODEL für beide auf denselben Wert setzen und beide neu starten; danach " +
        "starte den Auftrag noch einmal.",
      // the catalogue of MEM-Schule's plans: the other graphs were read, the job names the refused ones
      mem_refused:
        "Der MEM-Endpunkt hat eine Antwort gegeben, die sich nicht lesen ließ; Näheres steht in der " +
        "Fehlermeldung des Auftrags. Versuch es später noch einmal; bleibt es dabei, melde es der Administration.",
      // the import of a MEM plan whose plan is gone from the endpoint or the catalogue
      mem_unknown_plan:
        "Der Lehrplan steht nicht mehr bei MEM-Schule oder nicht mehr im Katalog; der Import wurde nicht " +
        "ausgeführt. Bitte die Administration, den Katalog neu einzulesen, und wähle den Lehrplan dann erneut.",
      // the import of a MEM plan whose tree the document's profile does not take
      mem_unwritable:
        "Der Lehrplan ließ sich nicht in das Dokument übernehmen: Ein Wert des Lehrplans passt nicht zu den " +
        "Regeln dieser Installation. Bitte die Administration, den Fehler im Protokoll nachzusehen.",
      // the catalogue or an import: the endpoint answered no attempt
      mem_unavailable:
        "MEM-Schule war bei keinem Versuch erreichbar; es wurde nichts übernommen. Versuch es später noch " +
        "einmal; bleibt es dabei, melde es der Administration.",
      // a document the extraction wrote ends done: this one holds what no extraction wrote
      document_has_tree:
        "Am Dokument stehen schon Knoten oder Spezifikationen, die keine Extraktion angelegt hat; die " +
        "Extraktion schreibt nur in ein Dokument ohne sie. Lege dafür aus der Quelle ein neues Dokument an.",
    },
  },
  dialog: {
    // The confirm dialog's default: it asks before something is removed.
    confirm: "Löschen",
    cancel: "Abbrechen",
  },
  states: {
    loading: "Wird geladen …",
    retry: "Erneut versuchen",
    // A sentence, with its full stop: a failure's reason may follow it.
    errorTitle: "Etwas ist schiefgelaufen.",
    offline: "Der Server ist nicht erreichbar. Prüfe die Verbindung und versuch es noch einmal.",
    // only where a second start gives back or names the open job, and none pays again for what is done (startNotice.ts)
    startUnknown:
      "Auf den Start kam keine brauchbare Antwort. Wird hier kein laufender Auftrag gezeigt, starte ihn einfach noch " +
      "einmal: Doppelt läuft er nicht.",
    tooManyRequests:
      "Zu viele Anfragen in kurzer Zeit. Versuch es in {count} {count|Sekunde|Sekunden} noch einmal.",
  },
  // The page's own words for the refusals the server names by a code
  // (REFUSAL_CODES in refusals.ts), each saying why and what to do next.
  // the editors' review of concepts (plan M3b H2; ConceptReviewView.vue)
  conceptReview: {
    heading: "Konzepte prüfen",
    intro:
      "Ein Konzept steht für einen Inhalt, eine Kompetenz oder einen Bereich in Lehrplänen. Die Deutung der Dokumente " +
      "schlägt Konzepte vor, und wer ein Dokument bearbeitet, kann das auch; hier entscheidest du darüber.",
    means:
      "Bestätigst du einen Vorschlag, gilt das Konzept für alle Dokumente und bekommt eine dauerhafte Adresse. " +
      "Das bleibt. Ein bestätigtes Konzept umbenennen, ein verworfenes wieder öffnen oder zusammengeführte trennen kannst " +
      "du hier nur, bis du die Seite verlässt.",
    leave: {
      title: "Seite verlassen?",
      message: "Du hast etwas eingegeben, das noch nicht gespeichert ist. Gehst du weiter, geht es verloren.",
      confirm: "Ohne Speichern gehen",
      cancel: "Hier bleiben",
      // something was rejected or merged, and could still be taken back
      decided:
        "Was du hier verworfen oder zusammengeführt hast, gilt. Zurücknehmen kannst du es nur, solange du auf dieser Seite bist.",
      merge:
        "Das Zusammenführen läuft noch: {done} von {total} {total|Vorschlag ist|Vorschlägen sind} fertig. Gehst du jetzt, hört es nach dem " +
        "nächsten auf. Was zusammengeführt ist, bleibt es, und zurücknehmen kannst du es dann hier nicht mehr.",
      undo:
        "Das Zurücknehmen läuft noch: {done} von {total} {total|Vorschlag ist|Vorschlägen sind} fertig. Gehst du jetzt, hört es nach dem " +
        "nächsten auf. Was dann noch aussteht, kannst du hier nicht mehr zurücknehmen.",
      ended: "Es läuft nicht mehr. Gehst du jetzt, siehst du hier nicht mehr, was du entschieden hast, und kannst es nicht mehr zurücknehmen.",
      anyway: "Trotzdem gehen",
    },
    // how far a merge or its undoing is (ConceptProgress.vue)
    progress: {
      merge: "{done} von {total} {total|Vorschlag|Vorschlägen} zusammengeführt …",
      undo: "{done} von {total} {total|Vorschlag|Vorschlägen} zurückgenommen …",
    },
    list: {
      heading: "Offene Vorschläge",
      loading: "Die Vorschläge werden geladen …",
      loadFailed: "Die Vorschläge wurden nicht geladen.",
      reloadFailed: "Die Liste wurde nicht neu geladen und ist vielleicht veraltet.",
      moreFailed: "Weitere Vorschläge wurden nicht geladen.",
      noneTitle: "Nichts zu prüfen",
      noneBody:
        "Zurzeit ist kein Vorschlag offen. Neue kommen dazu, wenn jemand in einem Dokument ein Konzept vorschlägt, und, " +
        "sofern die Deutung eingeschaltet ist, sobald sie in einem Dokument eines findet, das es noch nicht gibt.",
      // read from where the reader was, not from the start
      fromPlace: "Die Liste beginnt dort, wo du zuletzt warst. Davor können noch offene Vorschläge stehen.",
      noneFromPlace: "Ab hier ist kein Vorschlag mehr offen.",
      fromStart: "Von vorn anzeigen",
      more: "Weitere laden",
      shown: "{count} {count|Konzept|Konzepte} angezeigt, die ältesten Vorschläge zuerst.",
    },
    // one concept proposed (ConceptGroupItem.vue)
    item: {
      operator: "Operator",
      content: "Inhalt",
      granularity: "Granularität: {name}",
      contentState: { proposed: "noch nicht bestätigt", confirmed: "bestätigt", rejected: "verworfen", merged: "zusammengeführt" },
      count: "{count} {count|Vorschlag|Vorschläge}",
      most:
        "Es gibt {count} {count|Vorschlag|Vorschläge} dafür. Hier stehen die {shown} ältesten, und nur für sie gilt, was du " +
        "jetzt entscheidest. Die übrigen stehen danach weiter hinten in der Liste.",
      exists: "Als bestätigtes Konzept gibt es das schon:",
      existsOther: "Meinst du hier etwas anderes, gib einen Zusatz ein und bestätige es als eigenes Konzept.",
      contentOpen: "Bestätigen lässt sich diese Kompetenz erst, wenn ihr Inhalt bestätigt ist.",
      toContent: "Zum Inhalt",
      contentRejected: "Der Inhalt dieser Kompetenz ist verworfen. Solange das gilt, lässt sie sich nicht bestätigen.",
      reopenContent: "Verwerfen des Inhalts zurücknehmen",
      confirm: "Bestätigen",
      confirmApart: "Als eigenes Konzept bestätigen",
      reject: "Verwerfen",
      merge: "Mit vorhandenem zusammenführen",
      mergeOther: "Mit einem anderen zusammenführen",
      mergeInto: "Mit „{name}“ zusammenführen",
      // what others brought in while the page was open
      added: "Seit du die Seite geöffnet hast, {count|ist|sind} hier {count} {count|neuer Vorschlag|neue Vorschläge} dazugekommen.",
      changed: "Inzwischen {count|wurde|wurden} hier {count} {count|geänderter Vorschlag|geänderte Vorschläge} geladen.",
      look: "Sie sind bei den Fundstellen markiert. Entschieden ist noch nichts: Sieh sie dir an und entscheide dann.",
    },
    fields: {
      label: "Bezeichnung",
      qualifier: "Zusatz",
      qualifierHint: "Nur nötig, wenn dasselbe Wort Verschiedenes meint, etwa „Elektrik“ bei „Spannung“.",
      granularity: "Granularität",
      granularityHint:
        "Wie weit der Inhalt gefasst ist. Thema: ein ganzes Gebiet. Begriff: ein Fachbegriff, Gesetz oder Verfahren. " +
        "Entität: ein einzelnes Ding, eine Person, ein Ort, ein Werk.",
      granularityNone: "nicht festgelegt",
      // the button that shows these fields, and what stands beside it while they are closed
      open: "Vor dem Bestätigen ändern",
      typed: "Geändert, noch nicht gespeichert",
      // where the proposals differ
      granularityChoose: "Bitte wählen",
      granularityOpen: "Die Vorschläge nennen Verschiedenes. Wähle, was gelten soll.",
    },
    // where a concept is proposed (ConceptPassages.vue)
    passages: {
      heading: "Fundstellen",
      untitled: "Dokument ohne Titel",
      place: "Fundstelle {place}: {words}",
      newTab: "(neuer Tab)",
      action: "{action} – {object}",
      node: "Titel eines Abschnitts",
      statement: "Aussage",
      further: "und {count} weitere {count|Fundstelle|Fundstellen}",
      none: "Keine Fundstelle mehr im Dokument.",
      spelled: "dort „{name}“",
      added: "neu",
      changed: "geändert",
      all: "Alle {count} {count|Dokument|Dokumente} zeigen",
      fewer: "Weniger zeigen",
      edit: "Einzeln ändern",
      editNamed: "Einzeln ändern: Vorschlag aus „{title}“",
    },
    // the concept to merge into (ConceptMergeForm.vue)
    merge: {
      hint: "Wo jetzt dieses Konzept steht, gilt danach das andere. Gesucht wird unter den bestätigten.",
      chosen: "Gewählt:",
      submit: "Zusammenführen",
      again: "Anderes wählen",
      cancel: "Abbrechen",
    },
    // the concept a refusal names (ConceptExisting.vue)
    existing: {
      loading: "Das genannte Konzept wird geladen …",
      loadFailed: "Das genannte Konzept wurde nicht geladen.",
      facts: "{kind}, {state}",
      states: {
        proposed: "Vorschlag",
        confirmed: "bestätigt",
        rejected: "verworfen",
        merged: "mit einem anderen zusammengeführt",
      },
      qualify: "Zusatz eingeben",
      open: "Ansehen und ändern",
    },
    // one concept read and changed (ConceptEditor.vue)
    editor: {
      loading: "Das Konzept wird geladen …",
      loadFailed: "Das Konzept wurde nicht geladen.",
      proposed:
        "Die Änderung gilt nur für den Vorschlag aus diesem einen Dokument und bestätigt ihn nicht. Heißt er danach anders, " +
        "steht er für sich in der Liste.",
      confirmed: "Die Änderung gilt für alle Dokumente. Die Adresse bleibt, und der alte Name führt weiter hierher.",
      rejected: "Dieses Konzept ist verworfen. Ändern lässt es sich erst, wenn du das zurücknimmst.",
      reopen: "Verwerfen zurücknehmen",
      merged: "Dieses Konzept ist zusammengeführt mit:",
      split: "Wieder trennen",
      address: "Adresse",
      former: "Frühere Namen",
      save: "Speichern",
      close: "Schließen",
      unchanged: "Du hast nichts geändert.",
    },
    // what was decided on this visit, each with the way back (ConceptDecisions.vue)
    decisions: {
      heading: "Deine Entscheidungen",
      intro: "Was du entschieden hast, seit du auf dieser Seite bist. Verlässt du sie, ist die Liste weg.",
      confirmed: "bestätigt",
      rejected: "verworfen",
      merged: "zusammengeführt mit",
      undone: "zurückgenommen",
      elsewhere: "inzwischen von jemand anderem geändert",
      elsewherePart: "{count} von {total} {total|Vorschlag|Vorschlägen} hat inzwischen jemand anderes geändert; {count|er bleibt, wie er|sie bleiben, wie sie} jetzt {count|ist|sind}.",
      undo: "Zurücknehmen",
      edit: "Ansehen und ändern",
      // to what the concept is linked to, and where that is done
      toPage: "Zur Seite des Konzepts",
      newTab: "(neuer Tab)",
      mergeHint:
        "Nimmst du es zurück, stehen beide wieder für sich. Hatte ein drittes Konzept diesen Namen früher, bekommt es ihn " +
        "dadurch nicht zurück.",
      keeping: "Diese bestätigten Kompetenzen gehören weiter zu „{name}“:",
    },
    // said once something is done, and why something was not
    said: {
      confirmed: "Bestätigt: „{name}“ gilt jetzt für alle Dokumente.",
      rejected: "Verworfen: „{name}“.",
      merged: "Zusammengeführt: „{name}“ mit „{target}“.",
      reopened: "Wieder offen: „{name}“.",
      split: "Getrennt: „{name}“ und „{target}“ stehen wieder für sich.",
      changed: "Gespeichert: „{name}“.",
      gone: "Nicht mehr in der Liste: „{name}“. Jemand anderes hat inzwischen darüber entschieden.",
      contentGone: "Der Inhalt steht nicht mehr in der Liste. Die Liste ist neu geladen.",
      mergeStopped: "{done} von {total} {total|Vorschlag|Vorschlägen} zusammengeführt. Die übrigen stehen weiter in der Liste.",
      toDecisions: "Deine Entscheidungen ansehen",
      whole: "Ganz zeigen",
      less: "Kürzer zeigen",
    },
    failed: {
      confirm: "Das Konzept wurde nicht bestätigt.",
      reject: "Der Vorschlag wurde nicht verworfen.",
      merge: "Es wurde nicht zusammengeführt.",
      target: "Mit „{name}“ lässt sich nichts mehr zusammenführen: Das Konzept ist verworfen, selbst zusammengeführt oder gelöscht. Wähle ein anderes.",
      // no answer came, and none to the question either
      unknown: "Ob das gespeichert wurde, ist nicht bekannt: Es kam keine Antwort, und nachsehen ließ es sich auch nicht.",
      lookAgain: "Noch einmal nachsehen",
      mergePart: "Nur {done} von {total} {total|Vorschlag|Vorschlägen} zusammengeführt.",
      undo: "Das wurde nicht zurückgenommen.",
      // what a refusal's code means of an undo, where it means another thing than elsewhere
      undoRefused: {
        competency_exists:
          "Inzwischen gibt es eine andere bestätigte Kompetenz mit demselben Operator und Inhalt. Getrennt gäbe es sie zweimal; die " +
          "Zusammenführung bleibt deshalb, solange es die andere gibt.",
      },
      undoPart: "Nur ein Teil wurde zurückgenommen; {count} {count|Vorschlag steht|Vorschläge stehen} noch aus.",
      change: "Das Konzept wurde nicht geändert.",
      meanwhile:
        "Jemand hat das inzwischen geändert. Der neue Stand ist geladen, deine Eingaben stehen noch da. Sieh ihn dir an " +
        "und entscheide dann noch einmal.",
    },
  },
  // one concept, for every account (plan M3d A1; ConceptView.vue, ConceptAlignments.vue)
  conceptPage: {
    loading: "Das Konzept wird geladen …",
    loadFailed: "Das Konzept wurde nicht geladen.",
    // one that is not there and one the account may not read: the server tells them alike, and so does the page
    missingTitle: "Kein Konzept gefunden",
    missingBody: "Ein Konzept mit dieser Adresse gibt es nicht, oder es ist nicht für dich lesbar.",
    merged: "Dieses Konzept wurde mit einem anderen zusammengeführt. An seiner Stelle steht heute:",
    proposal: "Vorschlag dieses Dokuments:",
    toDocument: "Zum Dokument",
    names: "Weitere Namen",
    former: "Frühere Namen",
    broader: "Oberbegriffe",
    content: "Inhalt",
    alignments: "Verknüpfungen",
    // to a reader the server does not tell of proposed ones
    noAlignments: "Zu diesem Konzept ist keine Verknüpfung bestätigt.",
    // to the editors, who link a confirmed concept here by hand (ConceptAlignmentEditor.vue)
    confirmFirst: "Verknüpfen kannst du dieses Konzept erst, wenn es bestätigt ist.",
    toReview: "Konzepte prüfen",
    notLinked: "Noch kein Eintrag verknüpft.",
    linkLoading: "Die Auswahl zum Verknüpfen wird geladen …",
    linkFailed: "Du kannst hier gerade nichts verknüpfen: Was dafür nötig ist, wurde nicht geladen.",
    reloadFailed: "Die Verknüpfungen wurden nicht neu geladen und sind vielleicht veraltet.",
  },
  // the editors' review of concepts linked to authority data (plan M3c D4; AlignmentReviewView.vue)
  alignments: {
    heading: "Verknüpfungen prüfen",
    intro:
      "Bestätigte Konzepte lassen sich mit Einträgen aus Normdaten verknüpfen: Inhalte mit Wikidata und der GND, " +
      "Kompetenzen und die Berufe beruflicher Dokumente mit ESCO. Ein Lauf schlägt Einträge vor; hier entscheidest du darüber.",
    means: "Nur bestätigte Verknüpfungen gelten und stehen in Exporten.",
    systems: {
      wikidata: "Wikidata",
      gnd: "GND",
      esco: "ESCO",
      kldb: "Klassifikation der Berufe (KldB)",
      wikipedia: "Wikipedia (Einleitungen)",
    },
    // the dumps loaded, the start of a run and how far it is (AlignmentRun.vue)
    run: {
      heading: "Einträge suchen",
      loading: "Der Stand der Normdaten wird geladen …",
      loadFailed: "Der Stand der Normdaten wurde nicht geladen.",
      releases: "Geladene Abzüge",
      release: "Fassung {version} vom {day}, geladen am {moment}",
      notLoaded: "nicht geladen",
      kinds: { rule: "Nach Regeln verknüpfen", model: "Auswahl durch das Modell" },
      ruleStart: "Nach Regeln verknüpfen",
      ruleHint: "Schlägt Einträge vor, wo der Name eindeutig ist. Das fragt kein Sprachmodell und kostet nichts.",
      due: "Zurzeit {count|steht|stehen} {count} {count|Abfrage|Abfragen} an.",
      modelStart: "Offene Fälle dem Modell vorlegen",
      modelHint:
        "Das Sprachmodell wählt unter den gefundenen Einträgen, oder keinen davon. Das kostet Token deines Kontos.",
      // counted with it are cases a run asks nothing about: the number need not fall to 0
      toAsk:
        "{count} {count|Fall|Fälle} {count|kann|können} dem Modell noch vorgelegt werden. Mitgezählt sind Fälle ohne " +
        "gefundenen Eintrag und solche mit zu langem Text: Sie bleiben nach dem Lauf übrig und kosten nichts. Fälle der " +
        "GND bekommt das Modell nicht.",
      nothingToAsk: "Zurzeit gibt es keinen Fall, den das Sprachmodell noch entscheiden könnte.",
      countsFailed: "Wie viel zu tun ist, wurde nicht geladen.",
      startFailed: "Der Lauf wurde nicht gestartet.",
      foundRunning: "Auf den Start kam keine brauchbare Antwort, aber es läuft ein Lauf ({kind}).",
      startUnknown:
        "Auf den Start kam keine brauchbare Antwort. Wird hier kein laufender Lauf gezeigt, starte ihn einfach noch einmal.",
      started: { rule: "Die Konzepte werden jetzt nach Regeln verknüpft.", model: "Die offenen Fälle werden jetzt dem Modell vorgelegt." },
      // a start answered with the run that was open already
      already: "Es läuft schon ein Lauf ({kind}). Ein weiterer wurde nicht gestartet; das geht, sobald dieser zu Ende ist.",
      state: "{kind}: {status}",
      last: "Zuletzt: {line}, {moment}",
      // another run was found in place of the one followed: how that one ended is not known
      replaced: "Der vorige Lauf ({kind}) ist zu Ende. Wie er ausging, ist hier nicht bekannt. Der jetzige: {line}",
      following: "Der Lauf gehört einem anderen Konto. Sein Stand wird hier laufend nachgeladen.",
    },
    list: {
      heading: "Zu entscheiden",
      loading: "Die Vorschläge und offenen Fälle werden geladen …",
      loadFailed: "Die Vorschläge und offenen Fälle wurden nicht geladen.",
      reloadFailed: "Die Liste wurde nicht neu geladen und ist vielleicht veraltet.",
      moreFailed: "Weitere Einträge der Liste wurden nicht geladen.",
      noneTitle: "Nichts zu entscheiden",
      noneBody: "Zurzeit wartet kein Vorschlag und kein offener Fall. Neue kommen dazu, wenn ein Lauf weitere Konzepte nachschlägt.",
      noneOfSystem: "Für {system} wartet zurzeit nichts. Unter „Anzeigen für“ kannst du wieder alle wählen.",
      // read from where the reader was, not from the start
      fromPlace: "Die Liste beginnt dort, wo du zuletzt warst. Davor kann noch etwas zu entscheiden sein.",
      noneFromPlace: "Ab hier wartet nichts mehr auf dich. Davor kann noch etwas zu entscheiden sein.",
      fromStart: "Von vorn anzeigen",
      shown: "{count} {count|Zeile|Zeilen} angezeigt.",
      more: "Weitere laden",
      // how much waits in all, of each kind there is
      unreviewed: "{count} {count|Vorschlag wartet|Vorschläge warten} auf deine Entscheidung.",
      open: "{count} {count|Fall hat|Fälle haben} keinen Vorschlag. Den passenden Eintrag suchst du dort selbst.",
      targetGone:
        "{count} bestätigte {count|Verknüpfung führt|Verknüpfungen führen} zu einem Eintrag, den der geladene Abzug nicht mehr kennt.",
    },
    // which system's rows are listed, and why that cannot be changed now (AlignmentFilter.vue)
    filter: {
      label: "Anzeigen für",
      all: "alle Normdaten",
      hint: "Wechselst du, beginnt die Liste von vorn.",
      // read out once another was chosen
      shown: "Liste für {system}: {count} {count|Zeile|Zeilen} angezeigt.",
      none: "Liste für {system}: Zurzeit wartet nichts.",
      chosen: "Deine Auswahl ist noch nicht gespeichert. Entscheide dort oder nimm sie zurück, dann kannst du hier wechseln.",
      sending: "Eine Entscheidung wird gerade gespeichert. Danach kannst du hier wechseln.",
      unknown: "Bei einer Entscheidung ist nicht bekannt, ob sie gespeichert wurde. Sieh dort nach, dann kannst du hier wechseln.",
    },
    // asked before the page is left (title and buttons are those of the concepts' review)
    leave: {
      chosen: "Deine Auswahl ist noch nicht gespeichert. Gehst du weiter, geht sie verloren.",
      sending: "Eine Entscheidung wird gerade gespeichert. Gehst du jetzt, siehst du nicht mehr, ob das geklappt hat.",
      unknown: "Bei einer Entscheidung ist nicht bekannt, ob sie gespeichert wurde. Gehst du jetzt, kannst du hier nicht mehr nachsehen.",
      decided:
        "Was du hier entschieden hast, gilt. Zurücknehmen kannst du es nur, solange du auf dieser Seite bist. Danach " +
        "kannst du die Verknüpfung eines Konzepts noch auf seiner eigenen Seite verwerfen oder neu setzen, die eines Berufs nicht.",
    },
    // one proposal or open case (AlignmentItem.vue)
    item: {
      machine: "Maschinell vorgeschlagen",
      proposed: "Vorgeschlagener Eintrag",
      linked: "Verknüpfter Eintrag",
      rejected: "Verworfener Eintrag",
      // a person rejected it or a run took it away: the page cannot tell
      withdrawn: "Dieser Eintrag steht nicht mehr zur Wahl",
      notLoaded: "Einträge aus {system} lassen sich nicht suchen: Die Daten sind nicht geladen. Das macht der Betreiber.",
      version: "{system}, Fassung {version}",
      versionOf: "{system} {id}, Fassung {version}",
      newTab: "(neuer Tab)",
      open: "Noch offen: Es fand sich kein eindeutiger Eintrag, oder ein Vorschlag wurde verworfen.",
      gone: "Nicht mehr im Abzug",
      goneHint: "Der geladene Abzug kennt diesen Eintrag nicht mehr. Eine bestätigte Verknüpfung gilt trotzdem weiter, bis du sie verwirfst.",
      relation: "Beziehung zum Eintrag (Ziel)",
      relate: "Beziehung speichern",
      confirm: "Bestätigen",
      reject: "Verwerfen",
      other: "Anderen Eintrag wählen",
      choose: "Eintrag wählen",
      noneFits: "Kein Eintrag passt",
      twins: "Als gleichwertig vorgesehen ist hier auch {names}.",
      oneExact: "Nur einer kann gleichwertig sein.",
    },
    // the beginning of Wikipedia's article about an entry, cited (ArticleIntroduction.vue, PickerIntroductions.vue)
    introduction: {
      // the link follows, and then where and when the article is from
      excerpt: "Auszug aus dem",
      // in the link before the article's name: the entry's own link may have the same
      article: "Artikel",
      of: "der Wikipedia, Stand {day}.",
      authors: "Autorinnen und Autoren",
      ofArticle: "des Artikels {title}",
      license: "Lizenz:",
      // beside an entry that is wider, narrower or only related
      notConcept: "Dieser Text erklärt den Eintrag, nicht das Konzept.",
      // in the list of a search, where no link can stand, and below it
      short: "{text} (Wikipedia, {title}, {license})",
      list: "Auszüge aus Artikeln der Wikipedia, Stand {day}. Lizenz:",
      whole: "{count} {count|Auszug|Auszüge} ganz zeigen, mit Links {count|zum Artikel|zu den Artikeln}",
      fold: "Auszüge ausblenden",
    },
    // asked before a case is closed: nothing takes that back
    close: {
      title: "Passt wirklich kein Eintrag?",
      message:
        "Der Fall „{name}“ ({system}) verschwindet dann aus der Liste, und du kannst das nicht zurücknehmen. Er kommt erst " +
        "wieder, wenn der Name geändert oder ein neuer Abzug geladen wird.",
      confirm: "Kein Eintrag passt",
    },
    // an entry looked up and linked by hand (AuthorityPicker.vue, AlignmentChoice.vue)
    picker: {
      label: "Eintrag in {system} suchen",
      list: "Gefundene Einträge",
      found: "{count} {count|Eintrag|Einträge} gefunden.",
      foundMost: "Mindestens {count} {count|Eintrag|Einträge} gefunden. Die besten stehen in der Liste; tippe mehr, um sie einzugrenzen.",
      foundNone: "Kein Eintrag gefunden. Versuch es mit einem anderen Wort.",
      // Wikidata and the GND are searched by names, not by the words in them
      byBeginning: "Gefunden wird der ganze Name, sein Anfang ab drei Zeichen oder die Kennung, aber kein Wort mitten im Namen.",
      foundNoneByBeginning: "Kein Eintrag gefunden. Versuch es mit einem anderen Anfang des Namens oder mit der Kennung.",
      failed: "Die Suche hat nicht geklappt.",
      ambiguous: "Begriffsklärung: Die Seite listet nur auf, was das Wort heißen kann.",
      chosen: "Gewählter Eintrag",
      submit: "Verknüpfen",
      again: "Anderen suchen",
      cancel: "Abbrechen",
    },
    // the other entry that is the same as the concept already (AlignmentRival.vue)
    rival: {
      loading: "Die andere Verknüpfung wird geladen …",
      loadFailed: "Die andere Verknüpfung wurde nicht geladen.",
      heading: "Schon gleichwertig verknüpft",
      gone: "Die andere Verknüpfung besteht nicht mehr. Versuch es noch einmal.",
      reject: "Diese Verknüpfung verwerfen",
    },
    // what was decided on this visit, each with the way back (AlignmentDecisions.vue)
    decisions: {
      heading: "Deine Entscheidungen",
      intro: "Was du entschieden hast, seit du auf dieser Seite bist. Verlässt du sie, ist die Liste weg.",
      confirmed: "verknüpft mit",
      set: "verknüpft mit",
      rejected: "nicht verknüpft, verworfen:",
      closed: "kein Eintrag passt",
      relation: "Beziehung geändert zu: {relation}",
      undone: "zurückgenommen",
      elsewhere: "nicht zurückgenommen, inzwischen anderswo geändert",
      overtaken: "durch eine spätere Entscheidung von dir überholt",
      undo: "Zurücknehmen",
      show: "Deine Entscheidungen ansehen",
      showBoth: "Ansehen oder zurücknehmen",
    },
    said: {
      linked: "Verknüpft: „{name}“ mit „{target}“.",
      // another entry chosen in place of the one proposed: that one rejected with it, or not
      linkedInstead: "Ersetzt: „{name}“ ist jetzt mit „{target}“ verknüpft, „{other}“ ist verworfen.",
      linkedBeside:
        "Verknüpft, aber nichts verworfen: „{name}“ ist mit „{target}“ verknüpft. „{other}“ ließ sich nicht verwerfen und wartet weiter auf deine Entscheidung.",
      // the other one is confirmed
      linkedBoth:
        "Verknüpft, aber nichts verworfen: „{name}“ ist mit „{target}“ verknüpft. „{other}“ ließ sich nicht verwerfen und steht weiter daneben.",
      linkedGone: "Verknüpft: „{name}“ mit „{target}“. „{other}“ steht nicht mehr daneben.",
      // refused, and what became of it could not be read
      linkedRefused: "Verknüpft, aber nichts verworfen: „{name}“ ist mit „{target}“ verknüpft. „{other}“ ließ sich nicht verwerfen.",
      linkedUnsure:
        "Verknüpft, aber vielleicht nichts verworfen: „{name}“ ist mit „{target}“ verknüpft. Ob „{other}“ verworfen ist, ist nicht bekannt: Es kam keine Antwort.",
      rejected: "Verworfen: „{target}“ für „{name}“.",
      // the old link went first, as it stood in the way, and the new one was refused
      rejectedAlone: "Verworfen, aber noch nichts neu verknüpft: „{target}“ für „{name}“.",
      closed: "Fall geschlossen: „{name}“, kein Eintrag passt ({system}).",
      undone: "Entscheidung zurückgenommen: „{name}“ und „{target}“.",
      // a link set by hand: the server keeps the entry, as a proposal
      setUndone: "Verknüpfung zurückgenommen: „{name}“. „{target}“ ist jetzt ein Vorschlag.",
      // the relation of a link changed, and back to what it was
      relationUndone: "Zurückgenommen: „{name}“ ist wieder so mit „{target}“ verknüpft wie zuvor.",
      relationSet: "Beziehung geändert: „{name}“ bleibt mit „{target}“ verknüpft.",
      // somebody else, a run, or this account in another tab
      notUndone: "Nicht zurückgenommen: „{name}“ mit „{target}“. Das wurde inzwischen anderswo geändert.",
      gone: "Nicht mehr so in der Liste: „{name}“. Jemand anderes oder ein Lauf hat das inzwischen geändert.",
    },
    failed: {
      confirm: "Die Verknüpfung wurde nicht bestätigt.",
      relation: "Die Beziehung wurde nicht geändert.",
      reject: "Die Verknüpfung wurde nicht verworfen.",
      set: "Der Eintrag wurde nicht verknüpft.",
      close: "Der Fall wurde nicht geschlossen.",
      // set and close, whose answer was lost: sent once more they do nothing twice
      noAnswer: "Es kam keine Antwort. Ob das gespeichert wurde, ist nicht bekannt. Versuch es noch einmal: Doppelt gespeichert wird nichts.",
      undo: "Das wurde nicht zurückgenommen.",
    },
    // where the data come from; ESCO asks for its sentence in just these words
    sources: {
      heading: "Quellen der Normdaten",
      esco: "Dieser Dienst nutzt die Klassifikation ESCO der Europäischen Kommission. Im vorgeschriebenen Wortlaut:",
      escoNotice: "This service uses the ESCO classification of the European Commission.",
      gnd: "Gemeinsame Normdatei (GND) der Deutschen Nationalbibliothek, CC0 1.0.",
      wikidata: "Wikidata, CC0 1.0.",
      kldb: "Klassifikation der Berufe (KldB): © Statistik der Bundesagentur für Arbeit.",
    },
  },
  refusals: {
    forbidden: "Dafür fehlt deinem Konto die nötige Rolle. Rollen vergibt die Administration.",
    // the backend's code for every 503, not only the database's
    service_unavailable: "Der Dienst antwortet gerade nicht. Versuch es in ein paar Sekunden noch einmal.",
    validation_failed: "Die Eingabe ist so nicht gültig. Prüfe sie und versuch es noch einmal.",
    file_too_large: "Die Datei ist größer, als ein Upload sein darf. Verkleinere sie oder teile sie auf.",
    // a body cut at its limit before any route read it
    content_too_large: "Die Datei ist größer, als der Server annimmt. Verkleinere sie oder teile sie auf.",
    archive_too_large: "Die Datei ist ein Archiv, das ausgepackt zu groß wird. Ein gewöhnliches Word-Dokument ist das nicht.",
    unsupported_type:
      "Diese Art Datei kann Curricarta nicht lesen. Möglich sind PDF, Word (DOCX), RTF, HTML, " +
      "Markdown, Text (UTF-8) und Turtle.",
    file_missing: "Es kam keine Datei an. Wähle eine Datei aus und versuch es noch einmal.",
    title_invalid: "Der Titel enthält Steuer- oder unsichtbare Zeichen. Tippe ihn neu, statt ihn einzufügen.",
    title_too_long: "Der Titel ist zu lang. Kürze ihn auf höchstens 500 Zeichen.",
    url_invalid:
      "Diese Adresse ruft der Server nicht ab. Eine Webadresse beginnt mit https:// oder http:// " +
      "und enthält keine Zugangsdaten.",
    too_many_uploads: "Du hast gerade viele Dateien hochgeladen. Warte eine Minute und versuch es dann noch einmal.",
    too_many_imports: "Du hast gerade viele Adressen abgerufen. Warte eine Minute und versuch es dann noch einmal.",
    has_file: "Der Eintrag hat seine Datei schon. Lade die Seite neu, dann siehst du sie.",
    no_address: "Der Eintrag hat keine Adresse, die abgerufen werden könnte. Lade die Datei im Register hoch.",
    has_documents: "Aus der Datei sind schon Dokumente entstanden. Entfernen lässt sie sich erst, wenn diese gelöscht sind.",
    uploads_busy: "Gerade laden viele gleichzeitig hoch. Versuch es in ein paar Sekunden noch einmal.",
    upload_too_slow:
      "Die Datei kam zu langsam an, der Server hat das Hochladen abgebrochen. Versuch es mit einer " +
      "schnelleren Verbindung oder einer kleineren Datei noch einmal.",
    too_many_conversions:
      "Du hast gerade viele Umwandlungen gestartet. Warte eine Minute und versuch es dann noch einmal.",
    no_pages:
      "Dein Konto hat kein Seitenkontingent mehr für die Umwandlung mit Docling. Bitte die Administration um mehr Seiten.",
    // an entry's content: its file and what the conversion read from it
    wording_hidden: "Den Wortlaut dieses Lehrplans zeigen wir hier nicht.",
    file_hidden: "Die Datei dieses Eintrags und was aus ihr gelesen wurde, sieht nur die Redaktion.",
    no_file: "Der Eintrag hat noch keine Datei. Sie kommt mit dem Hochladen oder dem Abruf seiner Adresse.",
    not_pdf:
      "Diese Datei wandelt der Dienst nicht in Blöcke um. Er wandelt PDF-Dateien um, DOCX- und HTML-Dateien nur, " +
      "wenn er Docling anbietet.",
    no_conversion: "Die Datei wurde noch nicht in Blöcke umgewandelt. Die Umwandlung startest du auf der Seite des Eintrags.",
    not_converted: "Die Umwandlung ist noch nicht fertig. Wie weit sie ist, zeigt die Seite des Eintrags.",
    no_such_page: "Diese Seite gibt es in der Datei nicht.",
    // a document and its extraction (backend app/api/documents.py), and a model job's admission (limits.py)
    no_document: "Dieses Dokument gibt es nicht, oder dein Konto sieht es nicht.",
    not_owner: "Extraktion, Reparatur und Deutung startet nur, wer das Dokument angelegt hat.",
    unknown_sector: "Diesen Bildungsbereich kennt die Anwendung nicht.",
    unknown_region: "Eines der gewählten Länder kennt die Anwendung nicht.",
    no_budget: "Dein Konto hat kein Token-Budget mehr für das Sprachmodell. Bitte die Administration um mehr Budget.",
    too_many_jobs: "Dein Konto hat schon viele Aufträge laufen. Versuch es in einer Minute noch einmal.",
    too_many_starts: "Zu viele Starts in kurzer Zeit. Versuch es in einer Minute noch einmal.",
    not_checked:
      "Das Dokument ist noch nicht bis zur Prüfung gekommen. Setze seine Extraktion erst fort – bei einem " +
      "Import aus MEM-Schule: Starte den Import erneut. Wurde es seit der Prüfung geändert, prüfe es noch einmal.",
    nothing_to_repair: "Kein Arbeitspaket hat mehr Befunde, die eine Reparatur angeht.",
    // an editor's change to a document's nodes and statements (backend app/api/edit_answers.py and its routes)
    no_node: "Diesen Knoten gibt es nicht mehr, oder dein Konto sieht ihn nicht.",
    no_statement: "Diese Aussage gibt es nicht mehr, oder dein Konto sieht sie nicht.",
    // a specification's title, field, values and contexts (backend app/api/specifications.py)
    no_specification: "Diese Spezifikation gibt es nicht mehr, oder dein Konto sieht sie nicht.",
    // a rule's change (backend app/api/rules.py)
    no_rule: "Diese Regel gibt es nicht mehr, oder dein Konto sieht sie nicht.",
    no_assessment: "Diese Prüfung gibt es nicht mehr, oder dein Konto sieht sie nicht.",
    no_placement: "Diese Verwendung gibt es nicht mehr, oder dein Konto sieht sie nicht.",
    stale_revision: "Jemand hat das inzwischen geändert. Sieh dir den neuen Stand an und entscheide dann.",
    invalid_field: "Ein Feld lässt sich so nicht setzen. Prüfe die markierte Eingabe.",
    anchor_missing: "Eine Aussage braucht mindestens eine Fundstelle: Blöcke der Quelle oder eine Seite.",
    job_open: "Zu diesem Dokument läuft gerade ein Auftrag. Das geht wieder, sobald er fertig ist.",
    frozen: "Das Dokument ist festgeschrieben. Änderungen gehen nur in einer Entwurfskopie.",
    no_form: "Für den Bildungsbereich dieses Dokuments gibt es kein Formular zum Bearbeiten.",
    not_extracted:
      "Die Extraktion hat noch nicht alle Arbeitspakete gelesen. Erst wenn der Eigentümer sie fortgesetzt hat, " +
      "lässt sich das Dokument bearbeiten – bei einem Import aus MEM-Schule: Starte den Import erneut; " +
      "bearbeiten lässt es sich, sobald er den Baum geschrieben hat.",
    not_editor: "Das darf nur die Redaktion.",
    // a document's work and metadata, frozen and copied (backend app/api/document_meta.py, freeze.py)
    named:
      "Das Dokument hat schon seine IRI. Werk, Herausgeber und Ausgabe, aus denen sie besteht, bleiben, " +
      "wie sie sind.",
    no_work: "Dieses Werk gibt es nicht.",
    work_changed: "Jemand hat inzwischen ein anderes Werk gesetzt. Sieh dir das Dokument noch einmal an.",
    work_exists: "Ein Werk mit diesem Land und Kurztitel gibt es schon. Wähle es aus oder ändere den Kurztitel.",
    metadata_changed: "Jemand hat die Angaben inzwischen geändert. Sieh dir das Dokument noch einmal an.",
    incomplete:
      "Zum Festschreiben fehlt noch etwas: das Werk mit Land und Kurztitel, der Herausgeber oder die Ausgabe " +
      "(beide mit mindestens einem lateinischen Buchstaben oder einer Ziffer).",
    no_iri_base: "Der Dienst hat keine IRI-Basis (IRI_BASE). Ohne sie lässt sich nichts festschreiben und " +
      "kein Konzept und kein Beruf bestätigen. Bitte die Administration, sie zu setzen.",
    check_owed:
      "Die Prüfung steht aus: Das Dokument wurde noch nicht geprüft, nicht seit den letzten Änderungen " +
      "oder nicht seit die Prüfung erweitert wurde. " +
      "Prüfe es – oder setze die Extraktion fort, wenn sie nie bis zur Prüfung kam –, dann lässt es sich " +
      "festschreiben.",
    changed_since:
      "Jemand hat das Dokument inzwischen geändert oder neu geprüft. Sieh es dir noch einmal an, bevor du es " +
      "festschreibst.",
    has_violations: "Die Befunde nennen Verstöße. Festschreiben geht nur, wenn du sie ausdrücklich annimmst.",
    iri_taken: "Ein anderes Werk oder Dokument hat diese IRI schon.",
    not_frozen: "Das Dokument ist noch nicht festgeschrieben. Ändere es direkt.",
    not_latest: "Es gibt schon eine spätere festgeschriebene Revision. Kopiere diese.",
    draft_open: "Zu diesem Dokument ist schon ein Entwurf offen.",
    vocabulary_changed:
      "Das Vokabular hat sich seit dem Festschreiben geändert: Eine Zeile des Dokuments passt nicht mehr dazu. " +
      "Bitte die Administration, das Vokabular zu prüfen.",
    not_extractable:
      "Dieses Dokument wird nicht extrahiert: Eine Entwurfskopie und ein Import aus MEM-Schule bringen ihren " +
      "Baum mit. Bearbeite und prüfe es. Brach der Import ab, bevor er den Baum schrieb: Starte den Import erneut.",
    // a published document: who only reads it, and what is not published
    not_yours_to_edit:
      "Dieses Dokument kannst du nur lesen. Bearbeiten und seinen Arbeitsstand sehen können sein Eigentümer und " +
      "die Redaktion.",
    private_entry:
      "Die Quelle gehört einem anderen Konto. Freigeben kann nur, wem sie gehört, mit Redaktionsrolle.",
    rights_changed:
      "Der Rechtestatus der Quelle hat sich geändert. Lies noch einmal, was andere sehen werden.",
    mem_not_published: "Ein Import aus MEM-Schule lässt sich nicht freigeben.",
    // an import from MEM-Schule
    mem_no_conversion:
      "Zu diesem Eintrag gibt es keine fertige Umwandlung, in die sich der Lehrplan importieren lässt. " +
      "Die Umwandlung startest du auf der Seite des Eintrags.",
    mem_unknown_plan:
      "Diesen Lehrplan nennt der Katalog von MEM-Schule nicht (mehr). Lade die Liste der Lehrpläne neu und wähle " +
      "einen Lehrplan, der dort steht.",
    mem_plan_taken:
      "Dieser Lehrplan wurde in diese Umwandlung schon importiert, oder sein Import läuft gerade. " +
      "Öffne das vorhandene Dokument.",
    // the catalogue's reading, started while one waits or runs: the page follows that one
    catalog_running: "Der Katalog wird schon eingelesen; sein Stand steht hier.",
    // the export of a frozen import from MEM-Schule
    not_mem_import: "Nur ein Import aus MEM-Schule lässt sich als RDF von MEM-Schule exportieren.",
    export_not_frozen: "Exportieren lässt sich nur ein festgeschriebenes Dokument. Schreibe es zuerst fest.",
    export_invalid:
      "Das Dokument erfüllt die Regeln von MEM-Schule nicht; die Liste nennt die betroffenen Stellen. Zeilen " +
      "bearbeitest du in einer Entwurfskopie. Fehlt dem Dokument selbst etwas, etwa das Land des Lehrplans, " +
      "lässt sich das in der App nicht nachtragen; melde es der Administration.",
    // when to try again the export's section says, in the seconds the server names (useExportDownload.ts)
    export_unavailable:
      "Der Export ist nicht rechtzeitig fertig geworden; bleibt es dabei, melde es der Administration.",
    // the Kern export of a document frozen before its specifications had IRIs (DocumentKernExport.vue)
    export_unnamed:
      "Das Dokument wurde festgeschrieben, bevor seine Spezifikationen IRIs bekamen. Melde es der " +
      "Administration: Sie vergibt die IRIs einmal mit „python -m app.db.name_frozen“, danach lässt es sich " +
      "exportieren.",
    // the search in the wording (SearchView.vue)
    only_stop_words: "Such nach mindestens einem Wort mit eigener Bedeutung. Wörter wie „der“ oder „und“ stehen überall.",
    search_too_long: "Die Suche hat zu lange gedauert. Such mit weniger oder selteneren Wörtern, oder grenz die Suche mit einem Filter ein.",
    too_many_searches: "Du hast in der letzten Minute sehr oft gesucht. Warte eine Minute und versuch es dann noch einmal.",
    too_many_exports: "Du hast in der letzten Minute viele Exporte angefordert.",
    // the editors' review of the lexicon (LexiconReviewView.vue)
    no_cue: "Diesen Hinweis der Recherche gibt es nicht mehr, und entschieden war er noch nicht. Lade die Liste neu.",
    no_term: "Kein Dokument nennt diesen Begriff mehr, und entschieden war er noch nicht. Lade die Liste neu.",
    not_a_node_type: "Das Ziel ist kein Knotentyp im Profil dieses Bereichs. Wähle einen aus der Liste.",
    too_short:
      "Ein Wort unter vier Zeichen gibt keinen Hinweis: Der Lexikonauszug fände es mitten in anderen Wörtern.",
    // a document's interpretation, and the concepts it is linked to
    interpretation_locked: "Die Deutung ist auf diesem Server ausgeschaltet. Vorhandenes kannst du lesen und prüfen.",
    not_interpretable: "Ein Import aus MEM-Schule wird nicht gedeutet.",
    holder_unfit:
      "Hier lässt sich nichts mehr zuordnen: Die Stelle ist gelöscht, verworfen oder ihr Wortlaut hat sich " +
      "geändert. Lade die Seite neu.",
    link_unfit:
      "Dieses Konzept passt nicht an diese Stelle. Wähle eines der passenden Art; Kompetenzen gehören nur an " +
      "Aussagen, die sich an Lernende richten.",
    label_taken:
      "Diese Bezeichnung benennt nicht eindeutig ein Konzept. Wähle eines der vorhandenen. Meinst du etwas " +
      "anderes, setze einen Zusatz in Klammern dahinter, etwa „Folge (Mathematik)“.",
    no_link: "Diese Zuordnung gibt es nicht mehr. Lade die Seite neu.",
    no_concept: "Dieses Konzept gibt es nicht, oder dein Konto sieht es nicht.",
    concept_exists:
      "Ein bestätigtes Konzept heißt schon so. Führe beide zusammen, oder wähle einen anderen Namen oder Zusatz.",
    competency_exists:
      "Eine bestätigte Kompetenz mit diesem Operator und Inhalt gibt es schon. Verwende diese; einen Vorschlag " +
      "führst du mit ihr zusammen.",
    proposal_exists:
      "Dieses Dokument hat schon einen Vorschlag mit diesem Namen, vielleicht einen verworfenen. Wähle einen " +
      "anderen Namen oder Zusatz.",
    name_taken:
      "Ein anderes Konzept heißt inzwischen so. Benenne es um oder gib ihm einen Zusatz, dann lassen sich die " +
      "beiden trennen.",
    concept_decided:
      "In seinem jetzigen Stand geht das mit diesem Konzept nicht. Lade die Ansicht neu und sieh nach, ob es " +
      "offen, bestätigt, verworfen oder zusammengeführt ist.",
    content_not_confirmed: "Der Inhalt dieser Kompetenz ist noch nicht bestätigt. Bestätige zuerst ihn.",
    not_one_group: "Diese Vorschläge meinen nicht dasselbe Konzept. Bestätige sie einzeln.",
    merge_ring: "So würde das Konzept in sich selbst aufgehen. Wähle ein anderes Ziel.",
    merge_unfit:
      "Diese beiden lassen sich nicht zusammenführen. Das Ziel muss von derselben Art sein und bestätigt oder " +
      "aus demselben Dokument.",
    not_merged: "Dieses Konzept ist mit keinem anderen zusammengeführt. Lade die Seite neu.",
    merge_built_upon:
      "Seitdem wurden Kompetenzen zusammengeführt, die darauf aufbauen. Trenne zuerst diese wieder.",
    broader_ring: "So stünde das Konzept über sich selbst. Wähle einen anderen Oberbegriff.",
    broader_unfit:
      "Ein Vorschlag kann nur unter einem bestätigten Konzept stehen oder unter einem aus demselben Dokument.",
    // the alignments of concepts to authority data
    authority_not_loaded:
      "Auf diesem Server sind noch keine Normdaten geladen (Wikidata, GND, ESCO). Laden kann sie nur die " +
      "Administration.",
    no_alignment: "Diese Verknüpfung gibt es nicht mehr.",
    concept_not_confirmed:
      "Nur bestätigte Konzepte lassen sich mit Normdaten verknüpfen. Dieses ist noch offen, verworfen oder in " +
      "einem anderen aufgegangen.",
    no_such_target:
      "Diesen Eintrag gibt es im geladenen Abzug nicht, oder er lässt sich nicht verknüpfen. Wähle einen anderen.",
    exact_match_exists:
      "Hier ist schon ein anderer Eintrag als gleichwertig verknüpft, und nur einer kann gleichwertig " +
      "sein. Wähle eine andere Beziehung, oder verwirf zuerst die andere Verknüpfung.",
    occupations_unavailable:
      "Das Vergleichen der Berufe hat zu lange gedauert. Versuch es in einer halben Minute noch einmal, oder such den " +
      "Beruf selbst.",
    no_open_case: "Hier ist kein Fall mehr offen.",
    proposal_waiting: "Hier wartet noch ein Vorschlag auf dein Urteil. Entscheide zuerst über ihn.",
    nothing_to_ask:
      "Für das Sprachmodell ist kein Fall offen. Neue Fälle findet der Lauf „Nach Regeln verknüpfen“, wenn Konzepte dazukommen.",
    // the batches of sources (backend app/api/batch_refusals.py)
    not_payer: "Das kann nur das Konto, das den Stapel angelegt hat: Es bezahlt ihn.",
    no_batch: "Diesen Stapel gibt es nicht, oder er gehört einem anderen Konto.",
    too_many_batches: "Du hast schon drei offene Stapel. Brich einen ab, gib bei einem wartenden die Kosten frei, oder warte, " +
      "bis ein laufender fertig ist.",
    key_taken: "Von hier aus ist schon ein Stapel mit anderen Angaben angelegt. Sieh in der Liste der Stapel nach.",
    unknown_source: "Einige der gewählten Quellen gibt es im Register nicht mehr.",
    no_way_to_fetch:
      "Einige der gewählten Quellen haben noch keine Datei, und der Stapel kann sie nicht abrufen: Es fehlt die " +
      "Adresse, oder jemand hat die Quelle selbst eingebracht.",
    sector_missing: "Einige der gewählten Quellen haben keinen Bildungsbereich. Wähle einen für sie.",
    not_ready: "Der Stand des Stapels hat sich inzwischen geändert. Hier steht jetzt der neue.",
    nothing_to_read: "In diesem Stapel ist keine Quelle mehr auszulesen.",
    host_rests: "Der Server einer Quelle möchte gerade nicht gefragt werden. Danach geht es von selbst weiter.",
    figures_pending: "Einige Quellen werden noch vorbereitet. Danach steht hier, was das Auslesen kostet.",
    figures_missing: "Die Schätzung wird gerade erneuert. Danach steht hier, was das Auslesen kostet.",
    figures_changed: "Es ist jetzt mehr auszugeben als gezeigt, oder der Preis ist ein anderer. Sieh dir die neuen Zahlen an und drück " +
      "dann noch einmal.",
    cap_too_low: "Die Obergrenze reicht nicht einmal für die kleinste Quelle.",
    nothing_to_retry: "Keine der gescheiterten Quellen lässt sich noch einmal versuchen.",
    still_reading: "Eine Quelle wird gerade ausgelesen. Versuch es wieder, sobald sie fertig ist.",
    batch_done: "Der Stapel ist schon fertig.",
  },
  // Batches of sources, the editors' alone (plan M4v B5; BatchesView.vue, BatchView.vue, BatchStart.vue). "Freigegeben"
  // is a curriculum published to every account: of a batch it is always its costs that are (tests/batchWords.test.ts)
  batches: {
    heading: "Stapel",
    intro:
      "Ein Stapel nimmt viele Quellen auf einmal: Er ruft ihre Dateien ab, wandelt sie um und schätzt, was das " +
      "Auslesen kostet. Ausgelesen wird erst, wenn du die Kosten freigibst.",
    toRegister: "Quellen für einen Stapel auswählen",
    listHeading: "Liste",
    emptyTitle: "Noch kein Stapel",
    emptyBody: "Wähle im Register Quellen aus und leg daraus einen Stapel an.",
    shown: "{shown} von {total} {total|Stapel|Stapeln}",
    loadFailed: "Die Stapel wurden nicht geladen.",
    moreFailed: "Weitere Stapel wurden nicht geladen.",
    made: "angelegt am {date}",
    anothers: "von einem anderen Konto",
    read: "{done} von {total} {total|Quelle|Quellen} ausgelesen",
    prepared: "{done} von {total} {total|Quelle|Quellen} vorbereitet",
    failedCount: "{count} gescheitert",
    skippedCount: "{count} übersprungen",
    units: { million: "Mio.", billion: "Mrd." },
    about: "etwa {count}",
    range: "{from} bis {to}",
    // a batch's state on its pill (BatchState)
    states: {
      preparing: "in Vorbereitung",
      ready: "wartet auf Kostenfreigabe",
      running: "läuft",
      held: "angehalten",
      done: "fertig",
      cancelled: "abgebrochen",
    },
    // ready by the server's word, with a source that still waits or is reckoned (badgeOf)
    notReadyYet: "noch nicht bereit",
    endsItself: "wird abgeschlossen",
    modelFailing: "angehalten, Sprachmodell gestört",
    sentences: {
      preparing: "Die Dateien werden abgerufen, umgewandelt und geschätzt. Ein Sprachmodell wird dabei nicht gefragt.",
      ready: "Die Quellen sind vorbereitet, so weit es gerade geht. Ausgelesen wird erst, wenn die Kosten freigegeben sind.",
      running: "Die Quellen werden nacheinander ausgelesen.",
      leftOut: "Nicht dabei: {what}.",
      held: "Der Stapel hält an.",
      done: "Der Stapel ist fertig.",
      doneSomeFailed:
        "Der Stapel ist fertig. {count} {count|Quelle ist|Quellen sind} gescheitert; warum, steht bei {count|ihr|ihnen}.",
      cancelled: "Der Stapel wurde abgebrochen. Dateien, Umwandlungen und fertige Lehrpläne bleiben erhalten.",
    },
    // why a running batch stopped (HeldCode)
    held: {
      cap_reached:
        "Der Stapel hält an: Die Obergrenze reicht für keine weitere Quelle. Mit einer höheren Obergrenze geht es " +
        "weiter; was fertig ist, wird nicht noch einmal bezahlt.",
      no_budget:
        "Der Stapel hält an: Das Token-Budget des Kontos, das ihn bezahlt, reicht für die nächste Quelle nicht. Mehr " +
        "Budget vergibt die Administration. Lade danach den Stand neu.",
      price_changed:
        "Der Stapel hält an: Das Sprachmodell oder sein Preis hat sich geändert. Die Quellen werden neu geschätzt; " +
        "danach geht es weiter, sobald die Kosten neu freigegeben sind.",
      // refused or unanswered for several sources in a row, or not set up
      model_failing:
        "Der Stapel hält an: Das Sprachmodell hat bei einer oder mehreren Quellen nicht geantwortet oder abgelehnt, oder es " +
        "ist nicht eingerichtet. Die Quellen warten; was ausgelesen ist, bleibt. Anfragen ohne Antwort können trotzdem " +
        "angerechnet sein. Gib die Kosten später neu frei, dann geht es weiter. Hält der Stapel wieder an, melde es der " +
        "Administration. Liegt es an den Quellen selbst, brich den Stapel ab und lege ohne sie einen neuen an.",
    },
    // why no cap is proposed yet (WaitsFor)
    waits: {
      nothing_to_read: "In diesem Stapel ist keine Quelle mehr auszulesen. Er wird gleich von selbst abgeschlossen.",
      host_rests:
        "Bei {count} {count|Quelle|Quellen} möchte der Server gerade nicht gefragt werden. Danach geht es von selbst weiter; so " +
        "lange lassen sich die Kosten nicht freigeben.",
      figures_pending: "Einige Quellen werden noch vorbereitet. Danach steht hier, was das Auslesen kostet.",
      figures_missing: "Die Schätzung wird gerade erneuert. Danach steht hier, was das Auslesen kostet.",
    },
    hostRestsUntil:
      "Bei {count} {count|Quelle|Quellen} möchte der Server bis {moment} nicht gefragt werden. Danach geht es von selbst " +
      "weiter; so lange lassen sich die Kosten nicht freigeben.",
    withoutResting:
      "Willst du nicht warten, brich den Stapel ab und leg einen neuen ohne sie an; was schon abgerufen ist, bleibt.",
    itemStates: {
      waiting: "wartet",
      fetching: "wird abgerufen",
      converting: "wird umgewandelt",
      reckoning: "wird geschätzt",
      prepared: "vorbereitet",
      extracting: "wird ausgelesen",
      done: "fertig",
      failed: "gescheitert",
      skipped: "übersprungen",
    },
    itemWaits: "Der Server dieser Quelle möchte gerade nicht gefragt werden. Danach geht es von selbst weiter.",
    itemWaitsUntil: "Der Server dieser Quelle möchte bis {moment} nicht gefragt werden. Danach geht es von selbst weiter.",
    // the batch's own codes of a source, and one that means something else elsewhere (batchWords.ts); any other is said
    // in the words the fetch, the conversion and the reading have
    codes: {
      cancelled: "Der Stapel oder ein Schritt dieser Quelle wurde abgebrochen.",
      file_taken_off:
        "Jemand aus der Redaktion hat die Datei dieser Quelle entfernt. Unter der Adresse läge wieder dieselbe.",
      has_document: "Aus dieser Datei gibt es schon einen ausgelesenen Lehrplan; sie wird nicht noch einmal bezahlt.",
      host_resting: "Der Server dieser Quelle möchte auch nach mehreren Versuchen nicht gefragt werden.",
      host_given_up: "Nicht abgerufen: Der Server hat schon eine andere Quelle dieses Stapels mehrmals abgewiesen.",
      reads_in_windows:
        "Die Datei passt nicht auf einmal in das Sprachmodell und wird in Teilen gelesen. Die Schätzung ist deshalb " +
        "weniger sicher.",
      lost: "Der Registereintrag oder das Ergebnis dieser Quelle ist nicht mehr da.",
      private_entry: "Ein anderes Konto hat diese Quelle eingebracht. Der Stapel darf ihre Datei nicht abrufen.",
      // said elsewhere with an upload, a start or a job, none of which a batch has
      not_pdf:
        "Die gespeicherte Datei ist nicht von der Art, die ihr Eintrag angibt. Findest du das Dokument im Browser, lade es im " +
        "Register hoch.",
      needs_ocr:
        "Zu wenige Seiten der PDF-Datei tragen Text; sie ist wohl eingescannt, und der Stapel hat keine Texterkennung genutzt. " +
        "Bietet der Dienst eine an, kannst du die Datei beim Registereintrag einzeln damit umwandeln; sonst nimm eine " +
        "Fassung mit Text.",
      unreadable:
        "Die Datei lässt sich nicht lesen; sie ist vielleicht beschädigt. Findest du eine andere Fassung, lade sie im Register hoch.",
      crashed:
        "Die Umwandlung ist an dieser Datei gescheitert; ein neuer Versuch ginge ebenso aus. Findest du eine andere Fassung, " +
        "lade sie im Register hoch, oder melde es der Administration.",
      no_pages:
        "Das Konto, das den Stapel bezahlt, hatte weniger Seiten übrig, als die Datei hat. Mehr Seiten vergibt die " +
        "Administration; danach kannst du die gescheiterten Quellen noch einmal versuchen.",
      model_unanswered:
        "Das Sprachmodell hat auch nach mehreren Versuchen keine verwertbare Antwort geliefert. Du kannst die gescheiterten " +
        "Quellen später noch einmal versuchen; bleibt es dabei, melde es der Administration.",
      budget_exhausted:
        "Das Token-Budget war aufgebraucht, bevor diese Quelle fertig war. Was gelesen ist, bleibt und wird nicht noch einmal " +
        "bezahlt; sind mit mehr Budget die Kosten neu freigegeben, geht es dort weiter.",
      run_over_budget:
        "Das restliche Token-Budget reicht voraussichtlich nicht für den Rest dieser Quelle. Was gelesen ist, bleibt und wird " +
        "nicht noch einmal bezahlt; sind mit mehr Budget die Kosten neu freigegeben, geht es dort weiter.",
      batch_cap:
        "Die Obergrenze reicht nicht für den Rest dieser Quelle. Was gelesen ist, bleibt und wird nicht noch einmal bezahlt; " +
        "sind die Kosten bis zu einer höheren Obergrenze freigegeben, geht es dort weiter.",
      price_changed:
        "Das Sprachmodell oder sein Preis hat sich geändert, bevor diese Quelle fertig war. Was gelesen ist, bleibt; sind die " +
        "Kosten neu freigegeben, geht es dort weiter.",
      unexpected: "Diese Quelle ist an einem unerwarteten Fehler gescheitert. Bleibt es dabei, melde es der Administration.",
    },
    notes: {
      begun_before: "Schon zum Teil ausgelesen, in einem anderen Lehrplan. Hier wird sie von vorn gelesen und noch einmal bezahlt.",
      being_read:
        "Wird gerade in einem anderen Lehrplan ausgelesen. Der Stapel wartet darauf und überspringt die Quelle, sobald " +
        "er fertig ist.",
    },
    price:
      "Token sind Wortteile; das Sprachmodell rechnet nach ihnen ab. Gewichtet heißt: gezählt nach ihrem Preis. Bei " +
      "{model} zählt ein Token der Antwort wie {answer} der Anfrage, und einer, den es aus einer früheren Anfrage noch " +
      "kennt, wie {cached}.",
    priceEven:
      "Token sind Wortteile; das Sprachmodell rechnet nach ihnen ab. Gewichtet heißt: gezählt nach ihrem Preis. Bei " +
      "{model} zählen alle gleich viel.",
    // from the register's choice to a batch (BatchStart.vue, SourceTable.vue)
    start: {
      none: "Wähle in der Tabelle Quellen aus, um sie zusammen auszulesen.",
      chosen: "{count} {count|Quelle|Quellen} ausgewählt",
      pick: "{title} auswählen",
      pickAll: "Alle angezeigten Quellen auswählen",
      column: "Auswahl",
      clear: "Auswahl aufheben",
      tooMany: "Ein Stapel nimmt höchstens {most} {most|Quelle|Quellen}. Nimm einige aus der Auswahl.",
      open: "Stapel anlegen ({count})",
      heading: "Stapel aus {count} {count|Quelle|Quellen}",
      intro:
        "Die Dateien werden abgerufen, umgewandelt und geschätzt. Ausgelesen wird erst, wenn du auf der Seite des " +
        "Stapels die Kosten freigibst.",
      title: "Titel des Stapels",
      titleMissing: "Gib dem Stapel einen Titel.",
      sectorHint: "Gilt für {count} {count|Quelle|Quellen} ohne eigenen Bildungsbereich.",
      regionsHint: "Gilt für {count} {count|Quelle|Quellen} ohne eigenes Land.",
      submit: "Stapel anlegen",
      close: "Schließen",
      drop: "Diese {count|Quelle|Quellen} aus der Auswahl nehmen",
      failed: "Der Stapel wurde nicht angelegt.",
      unknown:
        "Es kam keine Antwort. Ob der Stapel angelegt ist, ist nicht bekannt. Drück noch einmal auf „Stapel anlegen“: " +
        "Solange du nichts änderst, entsteht dabei kein zweiter.",
    },
    // what a batch costs, and the consent to it (BatchRelease.vue)
    release: {
      heading: "Kosten",
      figures:
        "Voraussichtlich {tokens} gewichtete Token für {count} {count|Quelle|Quellen}; dein Kontingent hat noch {left} übrig.",
      figuresNoLimit:
        "Voraussichtlich {tokens} gewichtete Token für {count} {count|Quelle|Quellen}; dein Kontingent ist nicht begrenzt.",
      figuresOfAnother: "Voraussichtlich {tokens} gewichtete Token für {count} {count|Quelle|Quellen}.",
      share: "Das sind etwa {share} deines restlichen Kontingents.",
      shareAtLeast: "Voraussichtlich sind das mindestens etwa {share} deines restlichen Kontingents.",
      restOnly: "Bei angefangenen Quellen zählt hier nur der Rest; er sinkt erst, wenn ein ganzer Abschnitt fertig ist.",
      withoutAny: "{count} {count|Quelle ist|Quellen sind} noch nicht geschätzt.",
      readSince:
        "{count} {count|Quelle ist|Quellen sind} inzwischen anderswo ausgelesen, in einem anderen Stapel oder einzeln. Der " +
        "Stapel überspringt sie: Hier {count|kostet sie|kosten sie} nichts und {count|ist|sind} in keiner dieser Zahlen enthalten.",
      without: "{count} {count|Quelle ist|Quellen sind} noch nicht geschätzt und {count|fehlt|fehlen} in dieser Zahl.",
      begunBefore:
        "{count} der Quellen {count|ist|sind} schon zum Teil ausgelesen, in einem anderen Lehrplan. Hier {count|wird|werden} " +
        "sie von vorn gelesen und noch einmal bezahlt. Willst du das nicht, brich den Stapel ab und leg " +
        "einen neuen ohne sie an; in der Liste steht es bei {count|ihr|ihnen}.",
      spent: "Ausgegeben sind {spent} gewichtete Token bei einer Obergrenze von {cap} insgesamt.",
      spentWithoutCap: "Ausgegeben sind {spent} gewichtete Token.",
      anothers: "Die Kosten kann nur das Konto freigeben, das den Stapel angelegt hat: Es bezahlt ihn.",
      notEnough:
        "Dein Kontingent reicht nicht für den ungünstigen Fall. Der Stapel hält dann an, bevor alle Quellen ausgelesen sind.",
      surelyNotEnough:
        "Dein Kontingent reicht voraussichtlich nicht für alle Quellen. Der Stapel hält dann an, bevor alle ausgelesen sind. Mehr " +
        "vergibt die Administration.",
      cap: "Obergrenze in gewichteten Token",
      capHint:
        "Ist sie erreicht, fragt der Stapel nichts mehr. Was dann schon gefragt ist, wird noch bezahlt; das kann ein " +
        "wenig darüber liegen. Vorgeschlagen sind {count}: was auch im ungünstigen Fall reicht, mit etwas Spielraum für die " +
        "letzten Anfragen, höchstens aber der Rest deines Kontingents.",
      capShort: "Damit hält der Stapel voraussichtlich an, bevor alle Quellen ausgelesen sind.",
      budgetSpent: "Dein Kontingent ist aufgebraucht. Mehr vergibt die Administration. Lade danach den Stand neu.",
      spentCounts: "Die schon ausgegebenen {spent} zählen mit.",
      capNoNumber: "Gib eine ganze Zahl ein, zum Beispiel 20.000.000.",
      capOverBudget: "Dein Kontingent lässt höchstens {count} zu.",
      capTooLow:
        "Das reicht nicht einmal für die kleinste Quelle. Nötig sind mindestens {count}, etwas Spielraum " +
        "eingerechnet.",
      budgetTooSmall:
        "Dein Kontingent reicht nicht einmal für die kleinste Quelle: Nötig sind mindestens {count}, möglich sind höchstens " +
        "{most}. Mehr vergibt die Administration. Lade danach den Stand neu.",
      submit: "Kosten freigeben und auslesen",
      released: "Die Kosten sind freigegeben.",
      failed: "Die Kosten sind nicht freigegeben.",
      notYet: "Es kam keine Antwort. Bisher sind die Kosten nicht freigegeben.",
      unknown:
        "Es kam keine Antwort. Ob die Kosten freigegeben sind, ist nicht bekannt. Lade erst den Stand neu, bevor du " +
        "etwas anderes tust.",
      elsewhere:
        "Die Kosten sind schon an anderer Stelle freigegeben, etwa in einem anderen Fenster: bis zur Obergrenze {cap}. Was du " +
        "hier eingegeben hast, gilt nicht.",
      endedItself: "Es war nichts mehr auszulesen: Der Stapel ist von selbst fertig geworden, ausgegeben ist dafür nichts.",
      budgetMoved:
        "Die Kosten sind nicht freigegeben. Dein Kontingent ist inzwischen ein anderes: Sieh dir die neue Obergrenze an und " +
        "drück dann noch einmal.",
      figuresMoved: "Die geschätzten Kosten haben sich geändert.",
    },
    page: {
      back: "Alle Stapel",
      loadFailed: "Der Stapel wurde nicht geladen.",
      reloadFailed: "Der neueste Stand wurde nicht geladen. Hier steht der vorige.",
      readAgain: "Stand neu laden",
      readAnew: "Der Stand ist neu geladen.",
      standing: "Stand",
      largeLater: "Reicht der Rest der Obergrenze für eine große Quelle nicht, kommen kleinere vor ihr dran.",
      sources: "Quellen",
      scrollLabel: "Quellen des Stapels, seitlich scrollbar",
      filter: "Zeigen",
      all: "alle Quellen",
      stateCount: "{state} ({count})",
      columns: { source: "Quelle", state: "Stand", cost: "Geschätzt in gewichteten Token" },
      wholeCost: "ganze Quelle: {tokens}",
      noCostYet: "noch nicht geschätzt",
      noCost: "entfällt",
      sourceGone: "Der Registereintrag ist nicht mehr da.",
      toDocument: "Zum Lehrplan",
      toBegun: "Zum anderen Lehrplan",
      shown: "{from} bis {to} von {total}",
      noneShown: "Keine Quelle in diesem Stand",
      previous: "Vorige Quellen",
      next: "Nächste Quellen",
      retry: "{count} gescheiterte {count|Quelle|Quellen} noch einmal versuchen",
      retryHint: "Danach wird neu geschätzt, und du gibst die Kosten neu frei. Was fertig ist, bleibt.",
      retried: "Die gescheiterten Quellen werden noch einmal versucht.",
      retryFailed: "Die gescheiterten Quellen werden nicht noch einmal versucht.",
      retryNotYet: "Es kam keine Antwort. Bisher werden die gescheiterten Quellen nicht noch einmal versucht.",
      retryUnknown: "Es kam keine Antwort. Ob die gescheiterten Quellen noch einmal versucht werden, ist nicht bekannt.",
      cancel: "Stapel abbrechen",
      cancelNot: "Nicht abbrechen",
      cancelUnderWay: "Anfragen, die gerade laufen, werden noch angerechnet, jede mit dem Höchsten, das sie kosten kann.",
      cancelLast: "Zuletzt waren das bis zu {held} gewichtete Token.",
      cancelHeld: "Laufende Anfragen werden mit bis zu {held} gewichteten Token angerechnet.",
      cancelSpent: "Ausgegeben sind bisher {spent} gewichtete Token; mehr kommt nicht dazu.",
      cancelNothing: "Bisher ist nichts ausgegeben.",
      cancelTitle: "Diesen Stapel abbrechen?",
      cancelMessage:
        "Dateien, Umwandlungen und fertige Lehrpläne bleiben erhalten. Ein " +
        "abgebrochener Stapel lässt sich nicht fortsetzen.",
      cancelFailed: "Der Stapel ist nicht abgebrochen.",
      cancelNotYet: "Es kam keine Antwort. Bisher ist der Stapel nicht abgebrochen.",
      cancelUnknown: "Es kam keine Antwort. Ob der Stapel abgebrochen ist, ist nicht bekannt.",
    },
  },
  // Curricula completed, checked, frozen and published in a row (SettlingView.vue; backend app/api/settling.py)
  settling: {
    heading: "Freigabe in Reihe",
    intro:
      "Hier bringst du viele Lehrpläne nacheinander bis zur Freigabe. Zuerst ergänzt du, was fehlt, und lässt prüfen. " +
      "Danach schreibst du fest und gibst frei. Du wählst selbst aus, welche dabei sind.",
    noIriBase:
      "Festschreiben und freigeben geht gerade nicht: Dem Dienst fehlt die IRI-Basis (IRI_BASE). Bitte die Administration, " +
      "sie zu setzen. Ergänzen und prüfen geht trotzdem.",
    loadFailed: "Die Liste wurde nicht geladen.",
    reloadFailed: "Die Liste wurde nicht neu geladen. Was du siehst, ist älter.",
    moreFailed: "Weitere Lehrpläne wurden nicht geladen.",
    followFailed: "Der Stand der Prüfungen wurde nicht gelesen. Was du siehst, ist älter.",
    reload: "Liste neu laden",
    reloaded: "Die Liste ist neu geladen.",
    emptyTitle: "Nichts zu tun",
    emptyBody: "Zurzeit wartet kein Lehrplan auf seine Freigabe.",
    noMatchTitle: "Kein Lehrplan passt",
    noMatchBody: "Unter diesem Land und Bildungsbereich wartet kein Lehrplan auf seine Freigabe.",
    regionHint: "Nennt ein Lehrplan kein Land, zählt das seines Werks.",
    untitled: "Lehrplan ohne Titel",
    // how many stand where, at the top (by SettlingState)
    numbersLabel: "Stand der Lehrpläne",
    numbers: {
      gaps: "{count} {count|braucht|brauchen} noch Angaben",
      check_owed: "{count} {count|wartet|warten} auf die Prüfung",
      checking: "{count} {count|wird|werden} gerade geprüft",
      violations: "{count} {count|hat|haben} Verstöße",
      ready: "{count} {count|ist|sind} bereit zum Festschreiben",
      frozen: "{count} {count|ist|sind} festgeschrieben, aber nicht freigegeben",
    },
    groups: {
      gaps: "Angaben fehlen",
      check_owed: "Prüfung steht aus",
      checking: "Wird gerade geprüft",
      violations: "Mit Verstößen",
      ready: "Bereit zum Festschreiben",
      frozen: "Festgeschrieben, noch nicht freigegeben",
    },
    hints: {
      gaps: "Ohne Werk, Herausgeber und Ausgabe lässt sich ein Lehrplan nicht festschreiben. Gibt es einen Vorschlag, ist er schon eingetragen. Sieh ihn dir an, bevor du auswählst.",
      check_owed: "Diese Lehrpläne wurden seit der letzten Änderung nicht geprüft.",
      checking: "Das läuft von allein. Die Seite sieht alle paar Sekunden nach.",
      violations: "Diese Lehrpläne gehen nicht in Reihe. Öffne jeden einzeln und entscheide dort über seine Befunde.",
      ready: "Geprüft und ohne Verstöße. Warnungen und Hinweise der Prüfung stehen auf der Seite des Lehrplans.",
      frozen: "Diese Lehrpläne gibst du einzeln frei. Sieh vorher nach, warum sie noch nicht freigegeben sind.",
    },
    shown: "{shown} von {total} {total|Lehrplan|Lehrplänen}",
    more: "Weitere zeigen",
    sections: {
      check: "Ergänzen und prüfen",
      freeze: "Festschreiben und freigeben",
    },
    none: {
      check: "Zurzeit wartet hier kein Lehrplan.",
      freeze: "Zurzeit ist kein Lehrplan bereit.",
    },
    choose: {
      one: "Auswählen: {title}",
      all: "Alle ohne offene Frage auswählen",
      allHint: "Lehrpläne mit einem Hinweis bleiben außen vor. Sieh sie dir an und wähle sie einzeln.",
      nothing: "Auswahl aufheben",
      count: "{count} {count|Lehrplan|Lehrpläne} ausgewählt.",
      ofAll: "{count} von {total} {total|Lehrplan|Lehrplänen} ausgewählt",
      // why others are not, after "choose all"
      doubted: "{count} mit offener Frage {count|bleibt|bleiben} übrig.",
      lacking: "{count} {count|Lehrplan fehlt|Lehrplänen fehlt} noch etwas.",
      hidden: "{count} {count|wird|werden} noch nicht angezeigt.",
      open: "Noch nicht auswählbar. Es fehlt: {parts}.",
      noBase: "Nicht auswählbar, solange die IRI-Basis fehlt.",
      nowFirst: "Wähle zuerst Lehrpläne aus.",
    },
    start: {
      check: "{count|Lehrplan|Lehrpläne} ergänzen und prüfen",
      freeze: "{count|Lehrplan|Lehrpläne} festschreiben und freigeben",
    },
    // by SettlingMissing
    missing: {
      work: "das Werk",
      region: "das Land des Werks",
      short_title: "der Kurztitel des Werks",
      issuer: "der Herausgeber",
      edition: "die Ausgabe",
    },
    // what a new work lacks beyond that
    open: {
      work_title: "der Titel des Werks",
      work_name: "im Namen des Werks, was den Lehrplan von anderen unterscheidet",
    },
    missingLine: "Im Lehrplan fehlt noch: {parts}.",
    // by SettlingUnsure: why no work is proposed
    unsure: {
      region: "Kein Werk vorgeschlagen: Das Land ist nicht eindeutig.",
      subject: "Kein Werk vorgeschlagen: Das Fach ist nicht eindeutig.",
      grades: "Kein Werk vorgeschlagen: Die Klassen sind nicht eindeutig.",
      school_forms: "Kein Werk vorgeschlagen: Die Schulform ist nicht eindeutig.",
      variant: "Kein Werk vorgeschlagen: Der Titel sagt mehr als der Name, der sich daraus bilden ließe. Ergänze im Namen, was diesen Lehrplan von anderen unterscheidet.",
      similar: "Es gibt schon ein ähnliches Werk. Sieh nach, ob es dasselbe ist.",
      // the same, where no work is alike but another curriculum of the list
      similar_draft: "Kein Werk vorgeschlagen: Ein anderer Lehrplan der Liste könnte zum selben Werk gehören.",
    },
    // a document without an IRI against what its IRI is going to say; also at its own freeze (FreezeDialog.vue)
    atOdds: {
      work_region:
        "Das Land passt nicht zum Werk: Der Lehrplan nennt {regions}, sein Werk {work}. Nach dem Festschreiben steht {work} " +
        "für immer in der IRI.",
    },
    // where it is put right: said from the list, on the document's page, and there to its owner
    atOddsWay: {
      list: "Stimmt das nicht, dann ändere vorher auf der Seite des Dokuments unter „Werk und Ausgabe“ das Werk oder die Länder.",
      page: "Stimmt das nicht, dann ändere vorher unter „Werk und Ausgabe“ das Werk oder die Länder.",
      owner: "Stimmt das nicht, dann ändere vorher die Länder. Das Werk ändert die Redaktion.",
    },
    atOddsFits: "Passen würde das Werk {work}.",
    // what is to be looked at before a row is chosen
    doubts: {
      disagrees: "Die Angaben passen nicht zusammen: {facts}. Sieh im Lehrplan nach, was stimmt.",
      check_failed: "Die letzte Prüfung ist gescheitert.",
      check_cancelled: "Die letzte Prüfung wurde abgebrochen.",
      withdrawn: "Die Freigabe wurde am {date} zurückgenommen. Kläre vorher, warum.",
      later: "Revision {revision} dieses Lehrplans ist schon festgeschrieben. Diese hier ist älter.",
      // of a work with other editions that count (backend other_editions); by what these are, how one takes another's place
      editions: "Nach der Freigabe gelten {count|zwei|mehrere} Ausgaben dieses Werks als aktuell: diese und {editions}.",
      edition: "{title} ({edition})",
      editionsFrozen: "Ersetzt dieser Lehrplan eine festgeschriebene, dann trag sie vorher auf seiner Seite unter „Werk und Ausgabe“ als „Ersetzte Ausgabe“ ein. Ist dieser Lehrplan der ältere, dann schreib ihn zuerst fest. Leg danach von der neueren eine Entwurfskopie an, trag ihn dort als „Ersetzte Ausgabe“ ein, schreib die Kopie fest und gib sie frei.",
      editionsOpen: "Ersetzt einer der Entwürfe den anderen, dann schreib zuerst nur die ältere fest und trag sie danach bei der neueren als „Ersetzte Ausgabe“ ein.",
      sameWork: "Dasselbe Werk ist auch vorgeschlagen für: {titles}. Ist es zweimal derselbe Lehrplan, dann wähle nur einen davon.",
      maybeSame: "Vielleicht dasselbe Werk: {titles}. Ist es zweimal derselbe Lehrplan, dann wähle nur einen davon.",
    },
    // what the page itself knows of a row (RowNote in settlingChosen.ts)
    notes: {
      overtaken: "Für dein Werk gibt es inzwischen einen anderen Vorschlag. Sieh nach, ob dein Werk noch stimmt.",
      stopped: "Im letzten Durchgang ging es hier nicht weiter. Sieh nach, bevor du ihn wieder auswählst.",
      aside: "Du hast ihn beiseitegelegt: dasselbe Dokument wie {title}.",
      taken: "Werk, Herausgeber und Ausgabe sind dieselben wie bei einem Lehrplan, der schon festgeschrieben ist: {titles}. Ist es dasselbe Dokument, dann lass diesen hier weg. Sonst berichtige die Angaben.",
      twin: "Werk, Herausgeber und Ausgabe sind dieselben wie bei: {titles}. Nur einer davon lässt sich festschreiben.",
      exists: "Dieses Werk gibt es schon: {work}. Gehört der Lehrplan dazu, dann wähle es unter „Angaben ergänzen“. Sonst gib dem neuen Werk einen anderen Kurztitel.",
    },
    placed: "{title} (Nr. {place} unter „{group}“)",
    andOthers: "{titles} und {count} {count|weiterer Lehrplan|weitere Lehrpläne}",
    newTab: "(öffnet einen neuen Tab)",
    restored: "Deine Angaben zu {count} {count|Lehrplan|Lehrplänen} von vorhin sind noch da. Sie sind noch nicht gesendet.",
    // of a row: what is known, and what is sent
    row: {
      work: "Werk",
      newWork: "{work} – wird neu angelegt",
      noWork: "noch keins",
      issuer: "Herausgeber",
      edition: "Ausgabe",
      openValue: "fehlt noch",
      place: "Nr. {place}",
      revision: "Revision",
      proposed: "{value} (Vorschlag)",
      rights: "Rechtestatus",
      statements: "Angesehen",
      looked: "{looked} von {all} {all|Aussage|Aussagen}",
      noStatements: "keine Aussagen",
      violations: "Verstöße",
      facets: "Fach und Klassen",
      noFacets: "noch keine",
      edit: "Angaben ergänzen",
      editOf: "Angaben ergänzen: {title}",
      facetsOf: "Fach und Klassen ändern: {title}",
      facetsEdit: "Fach und Klassen ändern",
      facetsAtOnce: "Gespeichert wird sofort, unabhängig von der Prüfung.",
      facetsClose: "Schließen",
      moved: "Nicht mehr ausgewählt, denn seit deiner Auswahl hat sich etwas geändert: {parts}. Sieh noch einmal hin.",
      queued: "Ist an der Reihe",
      working: "Wird gerade bearbeitet",
    },
    // what changed of a row that was chosen (settlingChanges.ts)
    parts: {
      state: "der Stand",
      title: "Titel, Land oder Gültigkeit",
      checked: "die Prüfung",
      work: "das Werk",
      issuer: "der Herausgeber",
      edition: "die Ausgabe",
      violations: "die Verstöße",
      rights: "der Rechtestatus",
      facets: "Fach, Klassen oder Schulform",
      statements: "die angesehenen Aussagen",
      later: "eine spätere Revision",
      withdrawn: "die Freigabe",
      named: "die IRI",
      proposal: "der Vorschlag",
      editions: "die anderen Ausgaben des Werks",
    },
    movedSaid: "{count} {count|Lehrplan ist|Lehrpläne sind} nicht mehr ausgewählt, weil sich etwas geändert hat.",
    takenSaid: "{count} {count|Lehrplan ist|Lehrpläne sind} nicht mehr ausgewählt: Diese Ausgabe ist schon festgeschrieben.",
    goneSaid: "{count} {count|ausgewählter Lehrplan steht|ausgewählte Lehrpläne stehen} nicht mehr in der Liste.",
    questionTaken: "Eine der ausgewählten Ausgaben ist schon festgeschrieben. Es wurde nichts gesendet. Sieh noch einmal hin.",
    questionClosed: "Während die Frage offen war, hat sich ein Lehrplan geändert. Es wurde nichts gesendet. Sieh noch einmal hin.",
    checksDone: "Prüfungen fertig: {ready} bereit, {violations} mit Verstößen, {other} mit anderem Ergebnis.",
    form: {
      work: "Zu welchem Werk gehört der Lehrplan?",
      workHint: "Ein Werk fasst alle Ausgaben eines Lehrplans zusammen.",
      another: "Ein anderes vorhandenes Werk suchen",
      fresh: "Ein neues Werk anlegen",
      issuerHint: "Wer den Lehrplan herausgibt, zum Beispiel das Ministerium.",
      editionHint: "Zum Beispiel das Jahr, in dem er erschienen ist.",
      // the server began a name that another curriculum may have as well
      unfinished: "Ergänze, was diesen Lehrplan von anderen unterscheidet, zum Beispiel die Konfession oder den Kurs.",
      complete: "Der Name ist so vollständig, kein anderer Lehrplan heißt so.",
      signs: "Gib mindestens einen lateinischen Buchstaben oder eine Ziffer ein.",
      close: "Fertig",
      reset: "Zurück zum Vorschlag",
      // where nothing was proposed
      discard: "Eingaben verwerfen",
      kept: "Deine Eingaben gelten erst, wenn du den Lehrplan auswählst und prüfen lässt.",
    },
    // two chosen rows that would make the same new work
    twice: {
      title: "Zweimal dasselbe Dokument?",
      message: "Du hast mehrere Lehrpläne ausgewählt, die zum selben Werk gehören. Manchmal ist es derselbe Lehrplan, zweimal eingelesen. Entscheide für jedes Werk:",
      only: "Dasselbe Dokument. Weiter geht nur: {title}",
      both: "Verschiedene Ausgaben eines Werks. Alle gehen weiter und gehören zum selben Werk.",
      // of several editions: none takes another's place by itself
      current: "Sind sie freigegeben, gelten sie alle als aktuell. Ersetzt eine die andere, dann schreib zuerst nur die ältere fest. Trag sie danach auf der Seite der neueren unter „Werk und Ausgabe“ als „Ersetzte Ausgabe“ ein, solange die neuere ein Entwurf ist.",
      facts: "Herausgeber: {issuer}. Ausgabe: {edition}. Angesehen: {looked} von {all} {all|Aussage|Aussagen}. Nr. {place} unter „{group}“.",
      same: "Als zwei Ausgaben gehen sie nicht weiter: Herausgeber und Ausgabe sind gleich. Sind es doch verschiedene, brich ab und ändere eine der Angaben.",
      others: "Als andere Ausgabe dieses Werks geht auf jeden Fall weiter: {titles}.",
      go: "Weiter",
    },
    freeze: {
      title: "{count} {count|Lehrplan|Lehrpläne} festschreiben und freigeben?",
      irrevocable: "Festschreiben lässt sich nicht zurücknehmen. Danach sind Inhalt, Werk, Herausgeber und Ausgabe nicht mehr zu ändern.",
      published: "Danach {count|ist er|sind sie} für alle Konten da.",
      // by the rights of the source; `seen`: documents.page.publication
      seen: "{count} {count|Lehrplan|Lehrpläne}: {seen}",
      revision: "{title} (Revision {revision})",
      which: "Ausgewählt:",
      andMore: "und {count} {count|weiterer|weitere}",
      unseen: "{count} davon {count|enthält|enthalten} Aussagen, die noch niemand angesehen hat.",
      unseenOne: "Er enthält Aussagen, die noch niemand angesehen hat.",
      allSeen: "Alle Aussagen wurden schon angesehen.",
      elsewhere: "Sieh hier vorher noch einmal nach:",
      go: "Festschreiben und freigeben",
    },
    publish: {
      button: "Freigeben",
      buttonOf: "Freigeben: {title}",
      title: "Diesen Lehrplan freigeben?",
      message: "Danach ist er für alle Konten da. Die Freigabe kannst du später zurücknehmen.",
      go: "Freigeben",
    },
    pass: {
      check: "{done} von {total} {total|Lehrplan|Lehrplänen} an die Prüfung gegeben",
      freeze: "{done} von {total} {total|Lehrplan|Lehrplänen} festgeschrieben und freigegeben",
      publish: "Der Lehrplan wird freigegeben",
      now: "Gerade: {title}",
      stop: "Nach diesem Lehrplan anhalten",
      stopping: "Hält nach diesem Lehrplan an",
      changed: "Jemand hat den Lehrplan inzwischen geändert. Sieh ihn dir noch einmal an.",
      unknown: "Die Verbindung ist abgebrochen. Ob der letzte Schritt noch ankam, ist nicht bekannt.",
      unforeseen: "Damit hat die Seite nicht gerechnet. Wie weit der Lehrplan ist, ist nicht bekannt.",
      workFailed: "Das Werk wurde nicht gesetzt.",
      namedFailed: "Herausgeber und Ausgabe wurden nicht gespeichert.",
      checkFailed: "Die Prüfung wurde nicht gestartet.",
      freezeFailed: "Der Lehrplan wurde nicht festgeschrieben.",
      otherFrozen: "Jemand anders hat den Lehrplan inzwischen festgeschrieben.",
      otherPublished: "Jemand anders hat den Lehrplan inzwischen festgeschrieben und freigegeben. Hier ist nichts mehr zu tun.",
      publishFailed: "Der Lehrplan ist festgeschrieben, wurde aber nicht freigegeben.",
    },
    results: {
      heading: "Ergebnis",
      check: "{done} von {total} {total|Lehrplan|Lehrplänen} an die Prüfung gegeben.",
      freeze: "{done} von {total} {total|Lehrplan|Lehrplänen} festgeschrieben und freigegeben.",
      publish: "{done} von {total} {total|Lehrplan|Lehrplänen} freigegeben.",
      frozenOnly: "{count} {count|ist|sind} festgeschrieben, aber noch nicht freigegeben.",
      saved: "Schon gespeichert: {parts}.",
      failed: "{count} {count|ging|gingen} nicht weiter:",
      left: "{count} {count|kam|kamen} nicht mehr an die Reihe.",
      stayed: "Was erledigt ist, bleibt erledigt.",
      signedOut: "Du warst unterwegs nicht mehr angemeldet, deshalb hat der Durchgang angehalten. Die Liste zeigt, wie es jetzt steht.",
      notEditor: "Dein Konto gehört nicht mehr zur Redaktion. Der Durchgang hat angehalten.",
      lost: "Der Durchgang hat angehalten. Lade die Liste neu und sieh nach, wie es steht.",
      taken: "Diese IRI hat schon:",
      takenIri: "Vergeben ist schon die IRI:",
      otherWork: "Ein anderes Werk hat schon dieses Land und diesen Kurztitel. Sieh nach, ob der Lehrplan zu jenem Werk gehört.",
      close: "Ergebnis ausblenden",
    },
    leave: {
      title: "Seite verlassen?",
      running: "Der Durchgang läuft noch: {done} von {total} {total|Lehrplan ist|Lehrplänen sind} fertig. Gehst du weiter, hält er nach dem jetzigen Lehrplan an. Was erledigt ist, bleibt erledigt.",
      drafts: "Deine Angaben zu {count} {count|Lehrplan|Lehrplänen} sind noch nicht gesendet. Gehst du weiter, gehen sie verloren. Was erledigt ist, bleibt erledigt.",
      go: "Seite verlassen",
      stay: "Hier bleiben",
    },
  },
  // the occupation a vocational document trains for (plan M3c F2; DocumentOccupation.vue and what stands in it)
  occupations: {
    heading: "Beruf",
    intro: "Der Beruf, für den das Dokument ausbildet. Nur ein bestätigter Beruf steht in Exporten.",
    loading: "Der Beruf wird geladen …",
    loadFailed: "Der Beruf wurde nicht geladen.",
    noneTitle: "Noch kein Beruf",
    noneBody: "Das Dokument hat noch keine Spezifikation, zu der ein Beruf gehört. Die Extraktion legt sie an.",
    // of a frozen document: nothing is extracted any more
    frozenNoneTitle: "Kein Beruf",
    frozenNoneBody: "Zu diesem Lehrplan ist kein Beruf erfasst.",
    noLink: "Noch kein Beruf zugeordnet.",
    // to who is no editor, of one the document does not say in its own words: its code follows
    unnamed: "Im Dokument nicht wörtlich genannt",
    release: "KldB {code}, Fassung {version}",
    // in place of its name, where nothing else is told of it
    byCode: "Beruf nach KldB {code}, Fassung {version}",
    code: "KldB {code}",
    nameAndCode: "{name} ({code})",
    linkedWith: "Verknüpft mit",
    confirm: "Bestätigen",
    reject: "Verwerfen",
    takeBack: "Zurücknehmen",
    other: "Anderen Beruf wählen",
    choose: "Beruf wählen",
    oneMore: "Weiteren Beruf wählen",
    // names the text may mean, each a button that chooses it
    open: "Der Text sagt nicht eindeutig, welcher Beruf gemeint ist. Infrage kommen zum Beispiel:",
    comparing: "Es wird nachgesehen, welche Berufe infrage kommen …",
    openFailed: "Welche Berufe infrage kommen, wurde nicht geladen.",
    notLoaded:
      "Das Verzeichnis der Berufe (KldB) ist auf diesem Server nicht geladen. Wählen lässt sich deshalb zurzeit kein Beruf. " +
      "Laden kann es nur die Administration.",
    source: "Benennungen und Codes der Klassifikation der Berufe (KldB): © Statistik der Bundesagentur für Arbeit.",
    picker: {
      label: "Beruf suchen",
      list: "Gefundene Berufe",
      found: "{count} {count|Benennung|Benennungen} gefunden.",
      foundMost: "Mindestens {count} {count|Benennung|Benennungen} gefunden. Tippe mehr, um sie einzugrenzen.",
      foundNone: "Kein Beruf gefunden. Versuch es mit einem anderen Wort.",
      saving: "Der Beruf wird gespeichert …",
    },
    said: {
      confirmed: "„{name}“ ist als Beruf bestätigt.",
      rejected: "„{name}“ ist als Beruf verworfen.",
      proposed: "Die Entscheidung zu „{name}“ ist zurückgenommen.",
      set: "„{name}“ ist als Beruf gewählt und damit bestätigt.",
    },
    failed: "Das wurde nicht gespeichert.",
    noSuchName: "Das Verzeichnis der Berufe hat diese Benennung nicht mehr. Such noch einmal.",
  },
  // A document's interpretation (plan M3b H1): how far it has come on the document's page (DocumentInterpretation.vue),
  // what was read of a statement or a title in the row's panel (RowInterpretation.vue), a concept chosen by hand
  // (ConceptPicker.vue).
  interpretation: {
    heading: "Deutung",
    intro:
      "Ein Sprachmodell zerlegt Aussagen in Handlung und Gegenstand und ordnet ihnen und den Titeln Konzepte zu. " +
      "Der Text des Lehrplans ändert sich dadurch nicht. Prüfen kannst du das Ergebnis im Baum, Zeile für Zeile.",
    loading: "Der Stand der Deutung wird geladen …",
    loadFailed: "Der Stand der Deutung wurde nicht geladen.",
    none: "Noch keine Deutung.",
    start: "Deutung starten",
    resume: "Deutung fortsetzen",
    startFailed: "Die Deutung wurde nicht gestartet.",
    started: "Die Deutung ist gestartet; ihr Stand steht hier.",
    notOwn: "Die Deutung startet nur, wer das Dokument angelegt hat. Prüfen kannst du sie im Baum.",
    // every statement decomposed: another run looks only for concepts still missing
    nothingDue:
      "Zu zerlegen ist gerade nichts. Ein weiterer Lauf sucht noch nach fehlenden Konzepten; gibt es nichts zu tun, " +
      "kostet er nichts.",
    // the chain's steps by their job's kind (interpretationWords.ts)
    steps: {
      run: "Deutung: Aussagen zerlegen",
      embed: "Deutung: Konzeptsuche vorbereiten",
      link: "Deutung: Konzepte zuordnen",
      other: "Deutung",
    },
    chain: "Die Deutung läuft in mehreren Schritten nacheinander. Du kannst die Seite verlassen; sie läuft weiter.",
    // its job is another's to follow: the status is asked after
    following: "Der Stand wird weiter abgefragt, bis die Deutung endet.",
    stepState: "{step} – {status}",
    last: "Zuletzt: {line}",
    finished: "Die Deutung ist fertig.",
    finishedAt: "Die Deutung ist fertig. Letzter Lauf: {moment}.",
    waitsLong:
      "Dieser Schritt wartet schon länger als üblich, vielleicht auf einen Dienst, der gerade nicht läuft. " +
      "Bleibt es dabei, frag bei der Administration nach.",
    stepNext: "{ended}, es folgt: {step}.",
    // how the statements stand, each with what to do about it; one of none is not shown (InterpretationCounts.vue)
    counts: {
      label: "Stand der Aussagen",
      decomposed: "{count} {count|Aussage ist|Aussagen sind} zerlegt.",
      unreviewed:
        "{count} {count|Aussage ist|Aussagen sind} noch ungeprüft. Öffne sie im Baum und bestätige oder verwirf, was dort steht.",
      titlesUnreviewed:
        "Bei {count} {count|Titel|Titeln} sind Konzepte noch ungeprüft. Bestätige oder verwirf sie ebenso im Baum.",
      due: "{count} {count|Aussage ist|Aussagen sind} noch nicht zerlegt. Der nächste Lauf holt das nach.",
      // before the first run
      dueFirst: "{count} {count|Aussage ist|Aussagen sind} noch nicht zerlegt.",
      unanswered:
        "Bei {count} {count|Aussage|Aussagen} gab das Sprachmodell im letzten Lauf keine Antwort. Der nächste Lauf fragt noch einmal.",
      too_long:
        "{count} {count|Aussage ist|Aussagen sind} zu lang für das Sprachmodell. Kürze sie im Baum und lege den Rest als " +
        "eigene Aussage an. In einem festgeschriebenen Dokument geht das nur in einer Entwurfskopie.",
      stale:
        "{count} {count|Aussage wurde|Aussagen wurden} geändert, nachdem sie zerlegt oder Konzepten zugeordnet {count|war|waren}; " +
        "das ist überholt. Ein neuer Lauf würde es ersetzen, solange dort nichts entschieden ist.",
      titlesStale:
        "{count} {count|Titel wurde|Titel wurden} nach der Zuordnung der Konzepte geändert; {count|die Zuordnung ist|die Zuordnungen sind} überholt. " +
        "Wähle die Konzepte im Baum neu, oder verwirf sie.",
      cut:
        "Bei {count} {count|Aussage|Aussagen} brach die Antwort des Sprachmodells ab. Neue Läufe lassen sie aus; " +
        "bitte die Administration um eine längere Antwort, oder kürze sie im Baum und lege den Rest als eigene Aussage an. " +
        "In einem festgeschriebenen Dokument geht das nur in einer Entwurfskopie.",
      unformed:
        "Bei {count} {count|Aussage|Aussagen} war die Antwort des Sprachmodells unbrauchbar. Neue Läufe lassen sie aus; " +
        "ein anderes Sprachmodell stellt die Administration ein.",
      linkUnanswered:
        "Bei {count} {count|Text|Texten} gab das Sprachmodell zu den Konzepten keine Antwort. Der nächste Lauf fragt noch einmal.",
      linkHeld:
        "Zu {count} {count|Text|Texten} kam vom Sprachmodell kein Konzept: Es nannte keines, seine Antwort war unbrauchbar, " +
        "oder der Text war zu lang. Neue Läufe lassen sie aus. Der Baum kennzeichnet sie nicht; fehlt dir an einer Zeile ein " +
        "Konzept, wähle es dort selbst.",
    },
    // from one row of a kind to the next, from the counts and in the row's panel (InterpretationNext.vue)
    way: {
      next: { unreviewed: "Nächste ungeprüfte", stale: "Nächste überholte", held: "Nächste ausgelassene" },
      // at the row arrived at (treeJumps.ts)
      place: {
        unreviewed: "Ungeprüft: {position} von {total}",
        stale: "Überholt: {position} von {total}",
        held: "Ausgelassen: {position} von {total}",
      },
      end: "Das Ende des Dokuments ist erreicht. Übrig {count|ist|sind} noch {count} {count|Stelle|Stellen}.",
      again: "Keine weitere. Von vorn beginnen?",
      done: {
        unreviewed: "Nichts Ungeprüftes.",
        stale: "Überholtes gibt es nicht mehr.",
        held: "Ausgelassenes gibt es nicht mehr.",
      },
      failed: "Die nächste Stelle wurde nicht gefunden.",
      gone: "Diese Zeile gibt es nicht mehr; der Baum wird neu geladen. „{next}“ beginnt von vorn.",
      // after "rowFiltered", at a row arrived at
      unfilter: "„{all}“ über dem Baum blendet sie wieder ein.",
    },
    // in the row's panel (RowInterpretation.vue)
    row: {
      heading: "Deutung",
      loading: "Die Deutung wird geladen …",
      loadFailed: "Die Deutung dieser Zeile wurde nicht geladen.",
      // the tree closed to change, the interpretation not: it lies beside the document
      // to who only reads the document: what is not confirmed is not told
      noneConfirmed: "Zu dieser Zeile ist noch keine Deutung bestätigt.",
      beside: "Die Deutung liegt neben dem Dokument: Prüfen kannst du sie auch jetzt.",
      none: {
        statement:
          "Zu dieser Aussage gibt es noch keine Deutung. Ob Aussagen noch anstehen oder ausgelassen wurden, und warum, steht auf der " +
          "Seite des Dokuments unter „Deutung“.",
        node: "Dem Titel ist noch kein Konzept zugeordnet.",
      },
      notApplies: "Das gilt hier nicht mehr: Die Zeile ist verworfen, oder ihre Art oder ihre Adressaten haben sich geändert.",
      stale: "Der Wortlaut hat sich seitdem geändert.",
      staleReplaced: "Ein neuer Lauf würde sie ersetzen.",
      staleDecided:
        "Ein neuer Lauf würde sie erst ersetzen, wenn du die Entscheidungen hier auf „Vorgeschlagen“ zurücksetzt.",
      staleKept:
        "Kein Lauf ersetzt sie, weil jemand hier selbst ein Konzept gewählt hat. Passt die Zerlegung nicht mehr, verwirf sie.",
      staleLink: "Passt das Konzept noch, wähle es neu.",
      // a decomposition by its action, a concept by its name and the action it stands at
      quoted: "„{name}“",
      quotedAt: "„{name}“ bei „{at}“",
      review: "Prüfstand von {what}",
      reviewed: "{what}: {status}.",
      reviewFailed: "Der Prüfstand wurde nicht gesetzt.",
      // more than one proposal open, at the section's end
      confirmAll: "Alles bestätigen",
      confirmedAll: "{count} {count|Vorschlag ist|Vorschläge sind} bestätigt.",
      all: "alle Vorschläge",
      changed: "Die Deutung wurde inzwischen geändert und ist neu geladen. Sieh sie dir an und entscheide dann noch einmal.",
      // an act that failed after another row was chosen, told in the panel's line (RowPanel.vue)
      late: "Zeile „{row}“, {what}: {problem}",
      changedLate: "Die Deutung wurde inzwischen geändert; deine Entscheidung gilt nicht. Öffne die Zeile noch einmal.",
    },
    // what stands beside each row of it (InterpretationMarks.vue)
    marks: {
      machine: {
        proposed: "Maschinell erzeugt, noch nicht geprüft",
        confirmed: "Maschinell erzeugt, von einer Person bestätigt",
        rejected: "Maschinell erzeugt, von einer Person verworfen",
      },
      human: "Von einer Person gewählt",
      // a person's choice decided on once more
      humanLater: {
        proposed: "Von einer Person gewählt, wieder offen",
        rejected: "Von einer Person gewählt, später verworfen",
      },
      stale: "Überholt",
      confidence: "Sicherheit: {level}",
      levels: { high: "hoch", middle: "mittel", low: "niedrig" },
    },
    // one action of a statement (StatementDecompositions.vue)
    decomposition: {
      heading: "Zerlegung",
      fields: {
        action_text: "Handlung",
        operator_iri: "Operator",
        object_text: "Gegenstand",
        condition_text: "Bedingung",
        quality_criterion: "Gütekriterium",
        development_qualifier: "Entwicklungsstand",
        autonomy: "Selbstständigkeit",
        knowledge_type: "Wissensart",
        competence_dimension: "Kompetenzdimension",
      },
      // what the back check found, said to an editor
      notes: "Darauf achten",
      checks: {
        object_not_verbatim: "Der Gegenstand steht so nicht in der Aussage. Vergleiche ihn mit dem Wortlaut.",
        action_not_verbatim: "Das Verb der Handlung steht so nicht in der Aussage. Vergleiche es mit dem Wortlaut.",
        part_not_verbatim:
          "Bedingung, Gütekriterium oder Entwicklungsstand steht so nicht in der Aussage. Vergleiche mit dem Wortlaut.",
        lemma_unknown: "Für diese Handlung kennt die Liste der Operatoren noch keinen Eintrag.",
      },
    },
    concepts: {
      heading: "Konzepte",
      // a link's concept by its class and by how it stands itself
      classes: { content: "Inhalt", competency: "Kompetenz", area: "Bereich", occupation: "Beruf" },
      states: {
        proposed: "Vorschlag aus diesem Dokument",
        confirmed: "bestätigtes Konzept",
        rejected: "als Konzept verworfen",
        merged: "mit einem anderen zusammengeführt",
      },
      // at a link to one of these
      rejected: "Die Redaktion hat dieses Konzept verworfen. Wähle ein anderes, oder verwirf die Zuordnung.",
      rejectedArea: "Die Redaktion hat diesen Bereich verworfen. Verwirf auch die Zuordnung.",
      facts: "{kind}, {state}",
      named: "{label} ({qualifier})",
      mention: "Im Text: „{words}“",
      none: "Noch kein Konzept zugeordnet.",
      other: "Anderes Konzept wählen",
      otherNamed: "Anderes Konzept wählen statt {what}",
      add: "Konzept hinzufügen",
      addNamed: "Konzept hinzufügen zu „{name}“",
      chosen: "Du hast das Konzept „{name}“ gewählt; es ist damit bestätigt.",
      chosenInstead: "„{name}“ steht jetzt statt „{was}“ und ist bestätigt.",
      // the new one linked, the old one not turned down
      halfDone: "„{name}“ ist zugeordnet, aber „{was}“ wurde nicht verworfen. Verwirf es selbst.",
      linkFailed: "„{name}“ wurde nicht zugeordnet.",
      // linked by a label typed (rowInterpretation.ts): to the concept there was, or to a new proposal
      linked: "„{name}“ ist zugeordnet.",
      linkedInstead: "„{name}“ steht jetzt statt „{was}“.",
      asProposal: "Das Konzept ist ein Vorschlag aus diesem Dokument; die Redaktion prüft ihn noch.",
      asConfirmed: "Das Konzept gab es schon, und es ist bestätigt.",
      // the row not read again
      linkedUnread: "Für „{label}“ ist jetzt ein Konzept zugeordnet. Du siehst es, sobald die Deutung neu geladen ist.",
      // whether it was linked is not known (conceptByLabel.ts)
      linkUnknown: {
        noAnswer:
          "Bei „{name}“ ist nicht bekannt, ob die Zuordnung gespeichert wurde: Vom Server kam keine Antwort. " +
          "Versuch es noch einmal; doppelt zugeordnet wird dabei nichts.",
        serverError:
          "Bei „{name}“ ist nicht bekannt, ob die Zuordnung gespeichert wurde: Der Server hat einen Fehler gemeldet. " +
          "Versuch es noch einmal; doppelt zugeordnet wird dabei nichts.",
      },
      labelRejected:
        "Die Redaktion hat einen Vorschlag mit dieser Bezeichnung verworfen. Wähle ein anderes Konzept. Meinst du etwas " +
        "anderes, setze einen anderen Zusatz in Klammern dahinter, etwa „Folge (Mathematik)“.",
      noLabel: "Eine Bezeichnung braucht mindestens einen Buchstaben oder eine Ziffer.",
    },
    picker: {
      content: "Inhalt suchen",
      competency: "Kompetenz suchen",
      // in place of a link there is
      contentInstead: "Inhalt suchen, der „{name}“ ersetzt",
      competencyInstead: "Kompetenz suchen, die „{name}“ ersetzt",
      list: "Gefundene Konzepte",
      hint: "Tippe, was du suchst. Mit den Pfeiltasten wählst du aus der Liste, mit der Eingabetaste übernimmst du.",
      // Enter, with nothing typed and with no hit marked
      typeFirst: "Tippe zuerst, was du suchst.",
      markFirst: "Geh mit den Pfeiltasten zu einem Treffer; die Eingabetaste übernimmt ihn.",
      searching: "Es wird gesucht …",
      found: "{count} {count|Konzept|Konzepte} gefunden.",
      foundMost: "Mindestens {count} {count|Konzept|Konzepte} gefunden. Die besten stehen in der Liste; tippe mehr, um sie einzugrenzen.",
      foundNone: "Kein Konzept gefunden. Versuch es mit einem anderen Wort.",
      // where the button to propose it stands below
      foundNoneYet: "Kein Konzept gefunden. Versuch es mit einem anderen Wort, oder schlag es unten selbst vor.",
      failed: "Die Suche hat nicht geklappt.",
      proposal: "Vorschlag aus diesem Dokument, noch nicht bestätigt",
      broader: "gehört zu: {label}",
      saving: "Das Konzept wird zugeordnet …",
      propose: "„{label}“ als neues Konzept vorschlagen",
      // those a label typed may mean, in place of what the search found
      named: "{count} {count|Konzept steht|Konzepte stehen} für diese Bezeichnung zur Wahl.",
      noCompetency:
        "Eine neue Kompetenz kannst du nicht selbst vorschlagen: Sie entsteht aus Operator und Inhalt, wenn die " +
        "Deutung das nächste Mal Konzepte zuordnet.",
      cancel: "Abbrechen",
    },
  },
  // MEM-Schule: its catalogue, the import of its plans and their export (plan M2-8)
  mem: {
    // the catalogue on the import's section (MemCatalog.vue)
    catalog: {
      never: "Der Katalog von MEM-Schule wurde noch nicht eingelesen. Bitte die Administration, ihn einzulesen.",
      neverAdmin: "Der Katalog von MEM-Schule wurde noch nicht eingelesen.",
      readAt: "Katalog zuletzt eingelesen:",
      old: "Der Katalog ist älter als 30 Tage; neuere Lehrpläne von MEM-Schule fehlen vielleicht.",
      start: "Katalog einlesen",
      restart: "Katalog neu einlesen",
      confirmTitle: "Katalog von MEM-Schule einlesen?",
      confirmMessage:
        "Der Server fragt jetzt alle Lehrpläne bei MEM-Schule ab. Das Einlesen läuft im Hintergrund weiter, auch " +
        "wenn du die Seite verlässt.",
      confirm: "Katalog einlesen",
      jobLabel: "Katalog von MEM-Schule",
      startFailed: "Das Einlesen des Katalogs ließ sich nicht starten.",
    },
    // the import of a plan on an entry's page (MemImportPanel.vue)
    import: {
      heading: "Import aus MEM-Schule",
      intro:
        "Übernimmt einen Lehrplan, den MEM-Schule schon als Datensatz führt, in ein neues Dokument dieser " +
        "Umwandlung. Die Wortlaute werden im Dokument gesucht und verankert; danach wird das Dokument geprüft.",
      needsConversion: "Ein Import braucht eine fertige Umwandlung der Datei.",
      toConversion: "Zur Umwandlung",
      loading: "Der Katalog von MEM-Schule wird geladen.",
      loadFailed: "Der Katalog von MEM-Schule ließ sich nicht laden.",
      region: "Land",
      regionAny: "alle",
      regionKmk: "Bund (KMK-Bildungsstandards)",
      title: "Titel enthält",
      search: "Suchen",
      searching: "Wird gesucht …",
      results: "Lehrpläne im Katalog",
      readAt: "Stand",
      shown: "{shown} von {total} {total|Lehrplan|Lehrplänen}",
      more: "Weitere laden",
      moreFailed: "Weitere Lehrpläne ließen sich nicht laden.",
      noneFound: "Kein Lehrplan im Katalog passt zur Suche.",
      chooseMissing: "Wähle einen Lehrplan aus der Liste.",
      attribution: "Namensnennung",
      attributionNone: "nicht angegeben",
      licence: "Lizenz der Daten",
      licenceNone: "nicht genannt; die Datenlizenz von MEM-Schule ist noch ungeklärt",
      rights: "Rechte der Wortlaute",
      rightsNote: "wie am Registereintrag angegeben",
      submit: "Importieren",
      failed: "Der Import ließ sich nicht starten.",
      toDocument: "Zum vorhandenen Dokument",
    },
    // the import on the document's page (DocumentExtraction.vue)
    job: {
      heading: "Import",
      restart: "Import erneut starten",
      restartFailed: "Der Import ließ sich nicht erneut starten.",
      imported: "Der Import hat den Baum geschrieben; prüfen und bearbeiten lässt er sich im Baum.",
      notEditor: "Einen Import starten die Redaktion und die Administration erneut.",
      following: "Der Stand wird weiter abgefragt, bis der Import endet.",
      none: "Noch kein Import.",
    },
    // where an imported document came from (DocumentMemOrigin.vue)
    origin: {
      heading: "Herkunft aus MEM-Schule",
      plan: "Lehrplan",
      attribution: "Namensnennung",
      attributionNone: "nicht angegeben",
      licence: "Lizenz der Daten",
      licenceNone: "nicht genannt; die Datenlizenz von MEM-Schule ist noch ungeklärt",
      rights: "Rechte der Wortlaute",
      rightsNote: "wie beim Eintrag der Quelle angegeben",
    },
    // the export of a frozen import on the document's page (DocumentExport.vue)
    export: {
      heading: "Export für MEM-Schule",
      contains:
        "Die Datei beschreibt das Dokument als RDF nach der Lehrplan-Ontologie von MEM-Schule (Turtle). Sie nennt " +
        "den Lehrplan als Quelle, die Namensnennung und den Rechtestatus der Wortlaute; eine Lizenz nur, wo eine " +
        "eingetragen ist. Vor dem Export wird sie gegen die Regeln von MEM-Schule geprüft.",
      button: "Als RDF für MEM-Schule exportieren",
      working: "Der Export wird geprüft und erstellt; das kann bis zu einer Minute dauern.",
      saved: "Die Datei {name} wurde dem Browser zum Speichern übergeben.",
      failed: "Der Export ließ sich nicht erstellen.",
      wait: "Versuch es in {count} {count|Sekunde|Sekunden} erneut.",
      again: "Versuch es gleich noch einmal.",
      saveFailed: "Die Datei wurde erstellt, ließ sich aber nicht an den Browser übergeben. Versuch es noch einmal.",
      violations: {
        heading: "Verstöße gegen die Regeln von MEM-Schule",
        shown: "{shown} von {total} {total|Verstoß|Verstößen}",
        table: "Verstöße des Exports",
        columns: { place: "Stelle", shape: "Regel", path: "Eigenschaft", message: "Meldung der Prüfung" },
        toRow: "Zeile im Baum öffnen",
        document: "das Dokument",
      },
      // the MEM shapes by what they check (ontology/mem/shapes); one not named here is shown by its name
      shapes: {
        BereichShape: "Bereich (Teil eines Lehrplans)",
        LPBundeslandShape: "Lehrplan mit Bundesland",
        VerweisShape: "Verweis mit Ziel",
        TextualEntityShape: "Textteil",
        DocumentClass: "Dokument mit bekannter Klasse",
      },
    },
  },
  // The editors' review of the lexicon (LexiconReviewView.vue)
  lexicon: {
    page: {
      heading: "Lexikon prüfen",
      intro:
        "Hier entscheidet die Redaktion über die Hinweise der Länderrecherche und über Begriffe, für die die " +
        "Extraktion im Profil keinen Typ fand. Im Lexikon wirken die Entscheidungen erst, wenn die " +
        "Administration sie exportiert und die Länderdateien neu erzeugt.",
      // names the links to the page's two sections
      sections: "Abschnitte dieser Seite",
      // a decision not saved asked about before it goes (LexiconReviewView.vue, leaveGuard.ts)
      leave: {
        // not "Verwerfen": that is what a decision on a research cue may say
        title: "Seite verlassen?",
        message: "Eine Entscheidung ist noch nicht gespeichert. Gehst du weiter, geht sie verloren.",
        confirm: "Ohne Speichern gehen",
        cancel: "Weiter entscheiden",
      },
    },
    // The sample of the research's cues (LexiconSample.vue)
    sample: {
      heading: "Stichprobe der Länderrecherche",
      intro:
        "Ein Zehntel der Hinweise aus der Länderrecherche, je Bildungsbereich und Land, aufgerundet – bei " +
        "jedem Laden dieselben. Bestätige einen Hinweis mit der Fundstelle, an der du ihn geprüft hast, oder " +
        "verwirf ihn.",
      loading: "Die Stichprobe wird geladen …",
      loadFailed: "Die Stichprobe wurde nicht geladen.",
      noneTitle: "Keine Hinweise der Recherche",
      noneBody: "Das Lexikon enthält keine Hinweise aus der Länderrecherche. Es gibt nichts zu prüfen.",
      strata: "Schichten der Stichprobe",
      columns: {
        sector: "Bereich",
        regions: "Länder",
        cues: "Hinweise",
        sampled: "In der Stichprobe",
        decided: "Entschieden",
      },
      // which cues to show, by the strata (LexiconCueFilter.vue)
      filter: {
        sector: "Bildungsbereich",
        anySector: "alle Bereiche",
        region: "Land",
        anyRegion: "alle Länder",
        none: "Kein Hinweis passt zu dieser Auswahl. Wähle einen anderen Bereich oder ein anderes Land.",
      },
      more: "Weitere zeigen",
      shownCount: "{shown} von {total} angezeigt",
      // said once a decision is saved; the second sentence where its cue is shown outside the choice
      saved: "Die Entscheidung ist gespeichert.",
      keptOutside: "Der Hinweis passt nicht zur Auswahl und bleibt sichtbar, bis du die Auswahl änderst.",
      retiredHeading: "Entscheidungen zu ausgemusterten Hinweisen",
      retiredIntro:
        "Eine Ladung der Vokabulare hat diese Hinweise ausgemustert. Was die Redaktion über sie entschied, bleibt " +
        "und lässt sich ändern.",
    },
    // The terms X1 found no type for (LexiconTerms.vue)
    terms: {
      heading: "Neue Begriffe aus der Extraktion",
      intro:
        "Begriffe, für die die Extraktion im Profil keinen Typ fand – je Bereich, Länder und Wort über alle " +
        "Dokumente zusammen. Entscheide, ob einer ein neuer Hinweis fürs Lexikon wird, eine Besonderheit " +
        "seines Dokuments ist oder falsch erkannt wurde.",
      loading: "Die neuen Begriffe werden geladen …",
      loadFailed: "Die neuen Begriffe wurden nicht geladen.",
      noneTitle: "Keine neuen Begriffe",
      noneBody: "Die Extraktion hat in keinem Dokument einen Begriff ohne Typ gefunden.",
      goneHeading: "Entscheidungen zu Begriffen, die kein Dokument mehr nennt",
      goneIntro:
        "Die Dokumente, die diese Begriffe nannten, sind gelöscht oder nennen sie nicht mehr. Was die Redaktion " +
        "über sie entschied, bleibt und lässt sich ändern.",
    },
    // One term X1 found no type for, or a gone one's decision (LexiconTermItem.vue)
    term: {
      documents: "in {count} {count|Dokument|Dokumenten}",
      gone: "von keinem Dokument mehr genannt",
      functions: "Vorgeschlagene Funktionen",
      places: "Fundstellen",
      placeFunction: "vorgeschlagen: {function}",
      more: "und {count} {count|weiteres Dokument|weitere Dokumente}",
      held: "Schon im Lexikon",
      own: "eigenes Lexikon",
      research: "Länderrecherche",
      cue: "Neuer Hinweis auf {target} als {role}.",
      document: "Besonderheit des Dokuments.",
      error: "Fehler der Erkennung.",
      applied: "Die Vokabulare tragen ihn.",
      skipped: {
        word: "Der Import übergeht ihn: Das eigene Lexikon führt das Wort schon.",
        pattern: "Der Import übergeht ihn: Ein Muster des eigenen Lexikons trifft das Wort für dieses Ziel.",
      },
    },
    // What both lists offer to show (LexiconSample.vue, LexiconTerms.vue)
    list: {
      openOnly: "Nur offene zeigen",
      openCount: "{open} von {total} offen",
      allDecided: "Jeder Eintrag der Liste ist entschieden.",
    },
    // One cue of the sample, or a retired one's decision (LexiconCueItem.vue)
    cue: {
      pattern: "Muster",
      everywhere: "bundesweit",
      inSample: "in der Stichprobe",
      outsideSample: "entschieden, außerhalb der Stichprobe",
      retired: "ausgemustert",
      role: "Rolle",
      kind: "Art",
      targets: "Ziele",
      strength: "Stärke",
      noStrength: "nicht angegeben",
      verified: "geprüft",
      unverified: "ungeprüft",
      notes: "Aus der Recherche",
      hints: "Erkennungsmerkmale",
      examples: "Beispiele",
      sources: "Quellen",
      confirmed: "Bestätigt mit Stärke {strength}, Fundstelle: {evidence}.",
      rejected: "Verworfen.",
      appliedConfirmed: "Die Vokabulare führen ihn als geprüft, mit dieser Stärke.",
      appliedRejected: "Die Vokabulare tragen ihn nicht mehr.",
      retiredSince: "Der Hinweis ist inzwischen ausgemustert.",
    },
    // What an entry of either list says of its decision (LexiconCueItem.vue, LexiconTermItem.vue)
    item: {
      decide: "Entscheiden",
      decideAgain: "Neu entscheiden",
      undecided: "Noch nicht entschieden.",
      by: "Entschieden von {name} am {date}.",
      note: "Anmerkung: {note}",
      waiting: "Wartet auf Export und Import.",
    },
    // What the two forms of a decision share (CueDecisionForm.vue, TermDecisionForm.vue)
    form: {
      note: "Anmerkung",
      save: "Entscheidung speichern",
      cancel: "Abbrechen",
      failed: "Die Entscheidung wurde nicht gespeichert.",
      reload: "Liste neu laden",
      // a field's problem, said where the keyboard stayed in another field
      fieldProblem: "{field}: {problem}",
    },
    // A decision on a research cue of the sample (CueDecisionForm.vue)
    cueForm: {
      legend: "Entscheidung",
      confirmed: "Bestätigen",
      rejected: "Verwerfen",
      strength: "Stärke",
      strengthChoose: "Stärke wählen",
      strengthHint: "Wie verlässlich der Hinweis trifft, von 0,50 bis 0,90.",
      evidence: "Fundstelle",
      evidenceHint: "Wo du den Hinweis geprüft hast, etwa „Kernlehrplan Physik NRW, S. 14“.",
      chooseDecision: "Wähle, ob du den Hinweis bestätigst oder verwirfst.",
      chooseStrength: "Wähle eine Stärke.",
      evidenceMissing: "Nenne die Fundstelle: Ohne sie bestätigt die Redaktion keinen Hinweis.",
    },
    // A decision on a term X1 found no type for (TermDecisionForm.vue)
    termForm: {
      legend: "Entscheidung",
      cue: "Neuer Hinweis",
      document: "Besonderheit des Dokuments",
      error: "Fehler der Erkennung",
      target: "Knotentyp",
      targetChoose: "Knotentyp wählen",
      suggested: "Passt zur vorgeschlagenen Funktion",
      others: "Weitere Knotentypen",
      targetsLoading: "Die Knotentypen werden geladen …",
      targetsFailed: "Die Knotentypen wurden nicht geladen.",
      targetsMissing: "Für einen neuen Hinweis fehlen die Knotentypen. Lade sie erst, dann wähle einen.",
      targetsPending: "Die Knotentypen werden noch geladen. Wähle einen, sobald sie da sind.",
      role: "Rolle",
      roleChoose: "Rolle wählen",
      // by the notations of cv:CueRoles a new cue may take, in the vocabulary's words
      roles: {
        pref: "Präferenzbezeichnung",
        alt: "echtes Synonym",
        cue: "Hinweis (kein Synonym)",
      },
      roleHint:
        "Präferenzbezeichnung: der übliche Name des Knotentyps. Echtes Synonym: ein anderer Name dafür. " +
        "Hinweis: ein Wort, das auf den Knotentyp deutet, ohne ihn zu benennen.",
      // why the import would leave the new cue out (lexiconWords.skipReason)
      skipped: {
        word:
          "Das eigene Lexikon führt das Wort schon: Der Import übernimmt keinen neuen Hinweis dazu. Passt eher " +
          "„Fehler der Erkennung“?",
        pattern:
          "Ein Muster des eigenen Lexikons trifft das Wort für diesen Knotentyp: Der Import übernimmt den neuen " +
          "Hinweis nicht. Passt eher „Fehler der Erkennung“?",
      },
      chooseDecision: "Wähle, was der Begriff ist.",
      chooseTarget: "Wähle den Knotentyp, auf den der Hinweis zeigt.",
      chooseRole: "Wähle die Rolle des Hinweises.",
    },
  },
  // Documents of a conversion and their extraction (ExtractionStart.vue, DocumentView.vue, SourceDocuments.vue)
  documents: {
    // the wording of a published curriculum, not told to who may not edit it (plan M4v A5): said once at the top
    // (WithheldNote.vue), and in short wherever it would stand
    withheld: {
      // no reason: the rights of the source, or the administration - the page cannot tell which
      note: "Den Wortlaut zeigen wir hier nicht. Du siehst Gliederung und Angaben.",
      // where the original has an address, the link beside it
      noteOriginal: "Den Wortlaut zeigen wir hier nicht. Du siehst Gliederung und Angaben; den Text findest du im Original.",
      short: "Wortlaut hier nicht gezeigt",
      original: "Zum Original",
    },
    // by the notations of cv:EducationSectors (tests/documentWords.test.ts)
    sectors: {
      elementary: "Elementarbildung",
      school: "Schulbildung",
      vocational: "Berufsbildung",
      higher: "Hochschulbildung",
      adult: "Erwachsenen- und Weiterbildung",
    },
    stages: {
      X1: "Profil und Gliederung",
      X2: "Arbeitspakete",
      X3: "Rahmenteile",
      X4: "Aussagen",
      X5: "Prüfung",
      X6: "Reparatur",
      N1: "Deutung",
      IM: "Import",
    },
    runStates: {
      done: "fertig",
      failed: "gescheitert",
      budget_exhausted: "Budget aufgebraucht",
      running: "läuft",
      abandoned: "abgebrochen",
    },
    // why a run failed, where it names a type of failure rather than a code (DocumentRuns.vue); the
    // codes are a job's (jobs.failures), anything else the server's words, quoted
    runFailures: {
      LeaseLost: "Der Lauf ging nicht weiter: Der Auftrag wurde abgebrochen oder vom Server neu vergeben.",
      // an attempt of an import the MEM endpoint did not answer; another follows
      MemUnavailable: "MEM-Schule war nicht erreichbar; ein weiterer Versuch folgt.",
      mem_unavailable: "MEM-Schule war bei keinem Versuch erreichbar.",
    },
    // A document's work packages (DocumentUnits.vue, backend app/pipeline/units.py)
    units: {
      heading: "Arbeitspakete",
      table: "Arbeitspakete des Dokuments",
      loading: "Die Arbeitspakete werden geladen.",
      loadFailed: "Die Arbeitspakete ließen sich nicht laden.",
      noneTitle: "Noch keine Arbeitspakete",
      noneBody: "Sie stehen fest, sobald die Extraktion das Dokument geteilt hat.",
      frozenNoneTitle: "Keine Arbeitspakete",
      frozenNoneBody: "Zu diesem Dokument gibt es keine Arbeitspakete.",
      columns: { key: "Paket", path: "Abschnitt", pages: "Seiten", state: "Stand" },
      // E0: what stands before the first heading; a document without headings is one package
      titlePages: "Titelei",
      wholeDocument: "Ganzes Dokument",
      page: "S. {first}",
      pages: "S. {first}–{last}",
      states: {
        done: "fertig, {statements} {statements|Aussage|Aussagen}",
        open: "offen",
        frame: "Rahmenteil, wird typisiert gelesen",
        none: "wird nicht gelesen",
      },
      // the packages whose statements the extraction reads
      summary: "{done} von {total} {total|Paket|Paketen} mit Aussagen fertig.",
    },
    // What the stages found on a document (DocumentFindings.vue, backend app/api/document_findings.py)
    findings: {
      heading: "Befunde",
      table: "Befunde des Dokuments",
      loading: "Die Befunde werden geladen.",
      loadFailed: "Die Befunde ließen sich nicht laden.",
      noneTitle: "Keine Befunde",
      noneBody: "Die Stufen der Extraktion haben an diesem Dokument bisher nichts gefunden.",
      columns: { severity: "Schwere", finding: "Befund", focus: "Betrifft" },
      // by Severity (backend app/domain/l1.py; tests/documentWords.test.ts)
      severities: { violation: "Verstoß", warning: "Warnung", info: "Hinweis" },
      counts: {
        violation: "{count} {count|Verstoß|Verstöße}",
        warning: "{count} {count|Warnung|Warnungen}",
        info: "{count} {count|Hinweis|Hinweise}",
      },
      truncated: "Gezeigt werden die ersten {shown} von {total} {total|Befund|Befunden}.",
      // the kind of the row a finding is about; another kind is shown as the server names it
      kinds: {
        document: "Dokument",
        node: "Knoten",
        statement: "Aussage",
        frame_part: "Rahmenteil",
        specification: "Spezifikation",
        anchor: "Anker",
        variant: "Variante",
        assessment: "Prüfung", // plan M3a J; a level at one named with it, as at any holder
        placement: "Verwendung", // plan M3a K: named by the node it places, to which it leads
        // the second layer's values, each named with the row that holds it (valueAt)
        level_assignment: "Niveauzuordnung",
        time_span: "Zeitraum",
        workload: "Umfang",
      },
      // what a finding is about: its kind, its wording or title, the work package it names
      about: "{kind} „{label}“",
      inUnit: "{what}, Paket {unit}",
      // a statement a repair of its package dropped, its findings of an earlier stage staying (findingWords.ts)
      statementGone: "Entfernte Aussage",
      // a value and its holder - a node or a statement, said as `about` says a row
      valueAt: "{value} bei {holder}",
      // a value replaced or taken away since X5 found something on it: its finding stays until X5 checks again
      valueGone: "Entfernter Wert",
      // where in its row a shape's finding stands (findingWords.findingPath): its path from the row down, each
      // property by its word below - an inverse one so said -, one without a word by its local name
      at: "Angabe: {path}",
      pathStep: " › ",
      inverse: "{property} (umgekehrt)",
      // each property a shape X5 loads names by sh:path, or the graph holds a blank node by, by its CURIE: the
      // core's by its German label in cur-kern.ttl (tests/findingPath.test.ts holds the list to both)
      properties: {
          "cur:action": "Handlung (Lemma)",
          "cur:actionText": "Handlung im Wortlaut",
          "cur:addressee": "Adressat",
          "cur:amount": "Wert",
          "cur:amountTo": "Wert bis",
          "cur:anchor": "Fundstelle",
          "cur:applicability": "Geltungskontext",
          "cur:appliesTo": "gilt für",
          "cur:assertedObject": "Objekt",
          "cur:assertedProperty": "Eigenschaft",
          "cur:assertedValue": "Wert",
          "cur:assertsAbout": "betrifft",
          "cur:assessmentKind": "Prüfungsart",
          "cur:blockId": "Block-ID",
          "cur:checkedAbsent": "geprüft, nicht im Dokument",
          "cur:checksum": "Prüfsumme (SHA-256)",
          "cur:competenceDimension": "Kompetenzdimension",
          "cur:competencyModel": "Kompetenzmodell",
          "cur:confidence": "Konfidenz",
          "cur:containsDocument": "enthält Dokument",
          "cur:context": "Kontext",
          "cur:contextType": "Kontextart",
          "cur:contributesTo": "trägt bei zu",
          "cur:cueKind": "Hinweisart",
          "cur:cueRole": "Hinweisrolle",
          "cur:decomposes": "zerlegt",
          "cur:defaultAddressee": "Standardadressat",
          "cur:documentBinding": "rechtliche Bindung des Dokuments",
          "cur:documentType": "Dokumenttyp",
          "cur:durationMinutes": "Dauer in Minuten",
          "cur:educationSector": "Bildungsbereich",
          "cur:expresses": "drückt aus",
          "cur:extractionDepth": "Extraktionstiefe",
          "cur:field": "Fach/Feld",
          "cur:fieldText": "Fach im Wortlaut",
          "cur:forVariant": "für Variante",
          "cur:formality": "Formalität",
          "cur:from": "von",
          "cur:granularity": "Körnung",
          "cur:hasCue": "hat Hinweis",
          "cur:impliesContext": "setzt Kontext",
          "cur:inDocument": "im Dokument",
          "cur:inNode": "an Stelle",
          "cur:inPeriod": "im Zeitraum",
          "cur:inSpecification": "in Spezifikation",
          "cur:issued": "veröffentlicht/beschlossen am",
          "cur:layoutMarker": "Layoutsignal",
          "cur:layoutSignal": "Layoutsignal",
          "cur:legalForm": "Rechtsform",
          "cur:level": "Stufe",
          "cur:levelAssignment": "Niveauzuordnung",
          "cur:levelDimension": "Niveaudimension",
          "cur:levelOrdering": "Ordnungsart",
          "cur:levelRelation": "Art der Zuordnung",
          "cur:levelTo": "Stufe bis",
          "cur:lifecycle": "Lebenszyklus",
          "cur:mapsTo": "zeigt auf",
          "cur:matchKind": "Fundart",
          "cur:matchScore": "Übereinstimmung",
          "cur:maxShare": "Höchstanteil",
          "cur:mentions": "behandelt",
          "cur:method": "Methode",
          "cur:minAmount": "mindestens Umfang",
          "cur:minCount": "mindestens Anzahl",
          "cur:model": "Modell",
          "cur:nodeFunction": "Funktion",
          "cur:nodeType": "Knotentyp",
          "cur:objectText": "Gegenstand im Wortlaut",
          "cur:objectiveType": "Art des Querschnittsziels",
          "cur:obligation": "Verbindlichkeit",
          "cur:occupation": "Beruf",
          "cur:option": "Option",
          "cur:origin": "Herkunft",
          "cur:originalTitle": "Originaltitel",
          "cur:pageEnd": "PDF-Seite bis",
          "cur:pageStart": "PDF-Seite von",
          "cur:partOf": "Teil von",
          "cur:pattern": "Erkennungsmuster (Regex)",
          "cur:placedUnit": "verwendete Einheit",
          "cur:position": "Position",
          "cur:printedPage": "gedruckte Seite",
          "cur:profileScope": "Profilgeltung",
          "cur:quote": "Dokumentwortlaut am Anker",
          "cur:rank": "Rang",
          "cur:relation": "Relation",
          "cur:represents": "stellt dar",
          "cur:requirementKind": "Art der Voraussetzung",
          "cur:resolutionStatus": "Auflösungsstatus",
          "cur:reviewStatus": "Prüfstatus",
          "cur:ruleAppliesTo": "Regel gilt für",
          "cur:scopeShare": "Geltungsumfang",
          "cur:segmentation": "Segmentierungsregel",
          "cur:source": "Quelle",
          "cur:stage": "Stufe",
          "cur:statementKind": "Aussageart",
          "cur:statementSubkind": "Aussage-Unterart",
          "cur:strength": "Stärke",
          "cur:surfaceForm": "Oberflächenform",
          "cur:target": "Ziel",
          "cur:targetsContent": "bezieht sich auf Inhalt",
          "cur:timeKind": "Art des Zeitraums",
          "cur:timeRelation": "Zeitbezug",
          "cur:timeSpan": "Zeitraum",
          "cur:to": "bis",
          "cur:totalWorkload": "Gesamtumfang",
          "cur:typicalParent": "typischer Elternknotentyp",
          "cur:unit": "Einheit",
          "cur:validFrom": "gültig ab",
          "cur:validUntil": "gültig bis",
          "cur:variantKind": "Variantenart",
          "cur:variantOf": "Variante von",
          "cur:verbatim": "Wortlaut",
          "cur:versionOf": "Ausgabe von",
          "cur:weightPercent": "Gewichtung in Prozent",
          "cur:workload": "Umfang",
          "cur:workloadKind": "Art des Umfangs",
          "dct:publisher": "Herausgeber",
          "dct:title": "Titel",
          "prov:startedAtTime": "Beginn",
          "skos:inScheme": "Vokabular",
          "skos:prefLabel": "Bezeichnung",
      },
      // by the rule's name without its stage: the reading of an answer names its rules alike at X1,
      // X3, X4 and X6 (tests/findingWords.test.ts); SHACL's messages as the server gives them
      rules: {
        // X5's checks
        wording_not_found: "Der Wortlaut steht nicht in den Blöcken, auf die er verweist.",
        import_not_found:
          "Der importierte Wortlaut wurde im Dokument nicht gefunden; die Seite ist nur geschätzt. Bitte die Stelle im Dokument zuordnen.",
        unit_without_statements: "Das Arbeitspaket wurde ganz gelesen, enthält aber keine Aussage.",
        shacl_timeout: "Die Regelprüfung (SHACL) dauerte zu lange; das Ergebnis bleibt gesperrt.",
        anchors_unchecked:
          "Die Prüfung der Fundstellen brauchte zu lange; ein Teil ist noch ungeprüft. Starte die Prüfung erneut.",
        rule_bounds: "Die Grenzen einer Regel widersprechen sich.",
        retired_value: "Ein Wert, den die Vokabulare nicht mehr führen.",
        heading_as_statement: "Eine Aussage, die nur eine Überschrift des Dokuments wiederholt.",
        label_as_statement: "Eine Aussage unklarer Art, die nur eine Beschriftung oder ein Wert ist.",
        lead_in_as_statement: "Eine Aussage, die nur einen Einleitungssatz ihres Abschnitts wiederholt.",
        // what the reading of the model's answer found
        too_many_statements: "Die Antwort enthielt mehr Aussagen, als gelesen werden; die übrigen fehlen.",
        statement_without_block: "Eine Aussage ohne gültige Blockkennung; sie fehlt.",
        statement_without_wording: "Eine Aussage ohne Wortlaut; sie fehlt.",
        statement_too_long: "Eine Aussage über der Längengrenze; sie fehlt.",
        unknown_block: "Eine Blockkennung, die die Umwandlung nicht hat.",
        block_outside_unit: "Ein Block außerhalb des gefragten Arbeitspakets.",
        unknown_value: "Ein Wert, den die Auswahlliste nicht hat.",
        unknown_key: "Eine Kennung, die die Frage nicht genannt hat.",
        subkind_mismatch: "Eine Unterart, die nicht zur Aussageart gehört.",
        value_cut: "Ein Wert, auf die Höchstlänge gekürzt.",
        value_from_surroundings: "Ein Wert aus der Umgebung, nicht aus dem Wortlaut der Aussage.",
        target_not_content: "Ein Verweis auf eine Aussage, die keine Inhaltsaussage ist.",
        part_without_block: "Ein Rahmenteil ohne gültige Blockkennung; es fehlt.",
        statement_outside_frame: "Eine Aussage außerhalb der Rahmenteile; sie wird mit den Arbeitspaketen gelesen.",
        statement_without_node: "Eine Aussage der Titelei, die kein Knoten aufnimmt.",
        target_elsewhere: "Ein Verweis auf Inhalt an einem anderen Knoten oder an keinem.",
        // a stage's own
        unanswered: "Das Sprachmodell gab keine Antwort in der verlangten Form.",
        // X4's (a unit not yet read) and X6's (a package read before): the part stays as it is, and is
        // asked again - also offered for repair - only once the operator has raised the limit
        answer_cut:
          "Die Antwort des Sprachmodells wurde an der Längengrenze für Antworten abgeschnitten und nicht " +
          "übernommen; dieser Teil bleibt, wie er ist. Bis die Administration die Längengrenze für Antworten " +
          "anhebt, wird er weder neu gelesen noch zur Reparatur angeboten.",
        // a repair's: a statement somebody decided on stays, a content it pointed to went with the package
        target_lost:
          "Ein Inhalt, auf den diese Aussage verwies, kam bei der Reparatur nicht wieder; der Verweis ist entfernt. " +
          "Bitte prüfen, ob ein anderer Inhalt gemeint ist.",
        empty_answer: "Die Antwort enthielt keine neue lesbare Aussage, obwohl das Paket welche hat; es bleibt, wie es war.",
        pattern_timeout: "Ein Suchmuster des Lexikons brauchte zu lange und wurde übergangen.",
      },
      // the owner's repair (FindingsRepair.vue, backend POST /documents/{id}/repair)
      repair: {
        offer:
          "{count} {count|Arbeitspaket hat|Arbeitspakete haben} Befunde, die eine Reparatur angeht: Das " +
          "Sprachmodell liest {count|es|sie} noch einmal, danach wird das Dokument erneut geprüft. " +
          "Was die Redaktion geändert hat, bleibt.",
        start: "Reparieren",
        started: "Die Reparatur ist gestartet; ihr Stand steht unter „Extraktion“.",
        // the start gave back the document's extraction, waiting or running
        extractionRunning: "Es läuft schon eine Extraktion des Dokuments; ihr Stand steht unter „Extraktion“.",
        failed: "Die Reparatur wurde nicht gestartet.",
        // once the first has ended, a second one asks the model again about what is still wrong
        startUnknown:
          "Auf den Start kam keine brauchbare Antwort. Lade die Seite neu und sieh zuerst unter „Extraktion“ nach, ob die " +
          "Reparatur läuft oder schon fertig ist.",
      },
    },
    untitled: "Dokument ohne Titel",
    start: {
      heading: "Extraktion",
      intro:
        "Aus der fertigen Umwandlung wird ein Dokument; das Sprachmodell liest sein Profil, seine Gliederung, " +
        "seine Rahmenteile und die Aussagen jedes Arbeitspakets; danach prüft die Anwendung das Ergebnis, " +
        "ohne Sprachmodell. Fertige Pakete bleiben, auch wenn die " +
        "Extraktion abbricht; ein neuer Start setzt dort fort. " +
        "Für eine Datei läuft bei dir höchstens eine Extraktion zugleich – läuft schon eine, führt der Knopf zu ihr. " +
        "Du kannst sie jederzeit abbrechen.",
      sector: "Bildungsbereich",
      sectorChoose: "Bereich wählen",
      sectorMissing: "Wähle den Bildungsbereich des Dokuments.",
      regions: "Länder",
      regionsHint: "Wofür das Dokument gilt; „Bund“, wenn es für alle Länder gilt.",
      submit: "Extraktion starten",
      failed: "Die Extraktion wurde nicht gestartet.",
      // once the first has ended, a second start makes a second document, extracted at full cost
      startUnknown:
        "Auf den Start kam keine brauchbare Antwort. Lade die Seite neu und sieh zuerst unter „Dokumente“ nach, ob das " +
        "Dokument schon da ist.",
    },
    page: {
      loadFailed: "Das Dokument wurde nicht geladen.",
      notFoundTitle: "Dieser Lehrplan ist nicht zu sehen",
      notFoundBody:
        "Es gibt ihn nicht mehr, oder er ist für dein Konto nicht freigegeben. Welche du lesen kannst, steht unter „Lehrpläne“.",
      toCurricula: "Zu den Lehrplänen",
      // under the heading: the way back, the first action, the page's sections (DocumentView.vue)
      back: "Zurück zum Eintrag",
      backToRegister: "Zurück zum Register",
      // for who only reads the document
      backToCurricula: "Zurück zu den Lehrplänen",
      sections: "Abschnitte dieser Seite",
      // a draft kept while the document was closed, a form again (closedDraft.ts)
      reopened: "Das Dokument ist wieder offen. Dein Entwurf ist noch nicht gespeichert; speichere ihn jetzt.",
      // leaving the page with drafts in several of its editor sections (DocumentEditors.vue)
      leaveSeveral: "Deine Änderungen auf dieser Seite sind nicht gespeichert. Gehst du weiter, gehen sie verloren.",
      facts: {
        heading: "Angaben",
        sector: "Bildungsbereich",
        regions: "Länder",
        source: "Registereintrag",
        original: "Original",
        created: "Angelegt",
      },
      sourceLink: "Zum Registereintrag",
      // in its place where the account does not see the entry (DocumentSource.vue says why)
      sourceHidden: "Für dein Konto nicht sichtbar",
      treeLink: "Baum öffnen",
      treeLinkRead: "Lehrplan lesen",
      noRegions: "keine angegeben",
      extraction: "Extraktion",
      jobLabel: "Extraktion",
      // the document's job a repair started (documentJobs.ts)
      repairLabel: "Reparatur",
      none: "Noch keine Extraktion.",
      lastStatus: "Letzte Extraktion: {status}",
      lastRepairStatus: "Letzte Reparatur: {status}",
      checkLabel: "Prüfung",
      lastCheckStatus: "Letzte Prüfung: {status}",
      // the document's job an import of a MEM plan started (documentJobs.ts)
      importLabel: "Import aus MEM-Schule",
      lastImportStatus: "Letzter Import: {status}",
      importStarted: "Der Import ist gestartet; sein Stand steht hier.",
      // its job is another's to follow, or gone: the document is asked after (DocumentExtraction.vue)
      following: "Der Stand wird weiter abgefragt, bis die Extraktion endet.",
      started: "Die Extraktion ist gestartet; ihr Stand steht hier.",
      // a start gave back the document's repair, waiting or running (one job of a document at a time)
      repairRunning: "Es läuft schon eine Reparatur des Dokuments; ihr Stand steht hier.",
      // or its check, waiting or running (documentJobs.startedWords)
      checkRunning: "Die Prüfung läuft; ihr Stand steht hier.",
      // the start form led here: for this file one ran already, and what the form chose was not taken
      ledToRunning:
        "Für diese Datei lief schon eine Extraktion – hier ist sie. Bereich und Länder aus dem Formular " +
        "wurden nicht übernommen; ist sie beendet, kannst du ein weiteres Dokument anlegen.",
      // a frozen document and a draft copy are not extracted (DocumentExtraction.vue)
      frozenNoExtraction: "Das Dokument ist festgeschrieben: Es wird nichts mehr extrahiert.",
      copyNoExtraction: "Eine Entwurfskopie wird nicht extrahiert; prüfen lässt sie sich im Baum.",
      resume: "Extraktion fortsetzen",
      resumeFailed: "Die Extraktion wurde nicht gestartet.",
      notOwn: "Die Extraktion startet nur, wer das Dokument angelegt hat.",
      // the document frozen (documentRevision.ts, DocumentFreeze.vue)
      freeze: {
        // the section and its questions (DocumentFreeze.vue, FreezeDialog.vue)
        heading: "Festschreiben",
        intro:
          "Festgeschrieben bekommen Knoten und Aussagen ihre IRIs, und das Dokument ändert sich nicht mehr. " +
          "Vorher brauchen Werk, Herausgeber und Ausgabe einen Wert, und die Prüfung muss den letzten Stand " +
          "kennen.",
        button: "Festschreiben",
        title: "Dokument festschreiben?",
        message: "„{title}“, Revision {revision}, wird festgeschrieben. Das lässt sich nicht zurücknehmen.",
        follows: {
          iris: "Knoten und Aussagen bekommen ihre IRIs.",
          fixed: "Baum, Angaben und Werk lassen sich danach nicht mehr ändern.",
          noJobs: "Es wird nichts mehr extrahiert, geprüft oder repariert.",
          copy: "Weiter geht es in einer Entwurfskopie („Als Entwurf kopieren“).",
        },
        // a draft open in the page's sections as it is to be frozen (DocumentFreeze.vue)
        draftsTitle: "Ohne deine Änderungen festschreiben?",
        draftsMessage:
          "Deine Änderungen im Bereich {sections} sind nicht gespeichert. Ist das Dokument festgeschrieben, lassen sie " +
          "sich nicht mehr speichern.",
        draftsConfirm: "Ohne sie weiter",
        violationsTitle: "Trotz Verstößen festschreiben?",
        violationsMessage:
          "Die Befunde nennen {count} {count|Verstoß|Verstöße}. Festschreiben nimmt {count|ihn|sie} an; " +
          "{count|er bleibt|sie bleiben} am Dokument stehen.",
        violationsConfirm: "Trotzdem festschreiben",
        incomplete: "Zum Festschreiben fehlt noch: {missing}.",
        // what the IRI is made of, each with its state, before the button (DocumentFreeze.vue)
        checks: "Was zum Festschreiben nötig ist",
        part: {
          work: "Werk",
          region: "Land des Werks",
          short_title: "Kurztitel des Werks",
          issuer: "Herausgeber",
          edition: "Ausgabe",
        },
        check: {
          set: "{what}: gesetzt",
          missing: "{what}: fehlt",
          // its last check, where that is known (checkOwed.ts)
          owed: "Prüfung: steht aus",
          holds: "Prüfung: kennt den letzten Stand",
        },
        toTree: "Zum Baum: dort „Erneut prüfen“",
        failed: "Das Dokument wurde nicht festgeschrieben.",
        // an API of the image before the page's, during an update (DocumentFreeze.vue)
        checkUnread: "Ob die Prüfung noch gilt, war gerade nicht zu erfahren. Versuch es gleich noch einmal.",
        checkUntold: "Der Server sagt gerade nicht, ob das Dokument geprüft ist. Versuch es in ein paar Minuten noch einmal.",
        // what its IRI still lacks, item by item (backend details.missing)
        missing: {
          work: "das Werk",
          region: "das Land des Werks",
          short_title: "der Kurztitel des Werks",
          issuer: "der Herausgeber",
          edition: "die Ausgabe",
        },
      },
      // what the document's specifications are and where they apply (plan M3a H1; DocumentScope.vue,
      // SpecificationForm.vue, scopeWords.ts)
      scope: {
        heading: "Geltung",
        intro:
          "Wofür das Dokument steht – Lehrplan, Kompetenzrahmen, Qualifikation oder Prüfung – und wo es gilt: " +
          "Bildungsbereich, Formalität, Einrichtung, Zielgruppe, Zeit und Niveau.",
        loading: "Die Spezifikationen werden geladen …",
        loadFailed: "Die Spezifikationen wurden nicht geladen.",
        noneTitle: "Noch keine Spezifikation",
        noneBody: "Die Extraktion legt sie an, sobald sie das Dokumentprofil gelesen hat.",
        // of a frozen document: nothing is extracted any more
        frozenNoneTitle: "Keine Angaben zur Geltung",
        frozenNoneBody: "Zu diesem Lehrplan ist nicht erfasst, wo und für wen er gilt.",
        closed: {
          frozen: "Das Dokument ist festgeschrieben: Die Geltung ist nur zu lesen.",
          job_open: "Zu diesem Dokument läuft gerade ein Auftrag: Die Geltung ist bis zu seinem Ende nur zu lesen.",
          not_extracted: "Die Extraktion hat noch nicht jedes Arbeitspaket gelesen: Die Geltung ist bis dahin nur zu lesen.",
        },
        readOnly: "Die Geltung ändern die Eigentümerin oder der Eigentümer des Dokuments und die Redaktion.",
        kinds: {
          curriculum: "Lehrplan",
          competencyFramework: "Kompetenzrahmen",
          qualificationSpecification: "Qualifikation",
          assessmentSpecification: "Prüfung",
        },
        kind: "Art",
        field: "Fach",
        variants: "Varianten",
        values: "Niveau, Zeit und Umfang",
        contexts: "Geltungskontexte",
        none: "nicht angegeben",
        noValues: "noch nichts erfasst",
        noContexts:
          "Noch kein Geltungskontext erfasst. Ohne ihn nennt der Export, was die Extraktion zur Geltung gelesen hat.",
        institution: "Einrichtung: {text}",
        targetGroup: "Zielgruppe: {text}",
        range: "{from} bis {to}",
        span: "{kind} {from}–{to}",
        spanFrom: "{kind} ab {from}",
        spanTo: "{kind} bis {to}",
        amount: "{amount} {unit}",
        amountRange: "{from}–{to} {unit}",
        recommended: "{value}, Empfehlung",
        whole: "{value} insgesamt",
        // a stored value with its review status (cv:ReviewStatuses), as the tree says it
        withStatus: "{value} ({status})",
        emptyContext: "ohne Angaben",
        // between the parts of a context or the values of a holder, and between the variants of a specification
        separator: " · ",
        listSeparator: ", ",
        // the title and field of one specification (SpecificationForm.vue)
        formHeading: "Titel und Fach von „{title}“",
        title: "Titel",
        titleHint: "Pflichtfeld. Wie das Dokument die Spezifikation nennt: Fach, Beruf, Studiengang oder Kurs.",
        fieldText: "Fach",
        fieldTextHint:
          "Fach oder Feld im Wortlaut des Dokuments. Ein Lehrplan ohne Fach bekommt in der Prüfung einen Hinweis.",
        save: "Titel und Fach speichern",
        // the button's name for a screen reader, its visible words first (WCAG 2.5.3): which specification it saves
        saveNamed: "Titel und Fach speichern: {title}",
        saved: "Gespeichert.",
        unchanged: "Nichts geändert.",
        saveFailed: "Titel und Fach wurden nicht gespeichert.",
        changedMeanwhile: "Jemand hat die Spezifikation inzwischen geändert; der neue Stand ist geladen.",
        fieldProblem: "{field}: {problem}",
        // a specification's values and contexts in their form (ValueSection.vue): named for it, under its title
        valuesHeading: "Niveau, Zeit, Umfang und Geltung von „{title}“",
        // the button's name for a screen reader, its visible words first (WCAG 2.5.3)
        valuesSaveNamed: "Werte speichern: {title}",
        gone: "Diese Spezifikation gibt es nicht mehr; die Geltung wird neu geladen.",
        // leaving the page with a draft of a specification's title, field, values or contexts (DocumentEditors.vue)
        leave: {
          title: "Änderungen verwerfen?",
          message: "Deine Änderungen an der Geltung sind nicht gespeichert. Gehst du weiter, gehen sie verloren.",
          confirm: "Verwerfen",
          cancel: "Weiter bearbeiten",
        },
        // the values' form did not come: what the section shows stays, editing waits for it
        formFailed: "Niveau, Zeit, Umfang und Geltung lassen sich gerade nicht bearbeiten: Das Formular dazu wurde nicht geladen.",
      },
      // a document's rules (DocumentRules.vue, RuleForm.vue, RuleNew.vue; backend app/api/rules.py)
      rules: {
        heading: "Regeln",
        intro:
          "Was das Dokument zur Auswahl, zu Voraussetzungen, zum Abschluss, zur Anrechnung und zum Verlauf vorgibt – " +
          "mit den Werten daraus und dem, wofür die Regel gilt.",
        loading: "Die Regeln werden geladen …",
        loadFailed: "Die Regeln wurden nicht geladen.",
        noneTitle: "Keine Regeln",
        noneBody: "Die Extraktion hat in diesem Dokument keine Regel gelesen. Du kannst eine anlegen.",
        noneBodyReadOnly: "Zu diesem Lehrplan sind keine Regeln erfasst.",
        closed: {
          frozen: "Das Dokument ist festgeschrieben: Die Regeln sind nur zu lesen.",
          job_open: "Zu diesem Dokument läuft gerade ein Auftrag: Die Regeln sind bis zu seinem Ende nur zu lesen.",
          not_extracted: "Die Extraktion hat noch nicht jedes Arbeitspaket gelesen: Die Regeln sind bis dahin nur zu lesen.",
        },
        readOnly: "Die Regeln ändern die Eigentümerin oder der Eigentümer des Dokuments und die Redaktion.",
        // cur:Rule's kinds by X3's ruleKind
        kinds: {
          selection: "Auswahlregel",
          prerequisite: "Voraussetzungsregel",
          completion: "Abschlussregel",
          recognition: "Anrechnungsregel",
          progression: "Fortschrittsregel",
        },
        // the facts of a rule
        verbatim: "Wortlaut",
        values: "Werte",
        optionTexts: "Optionen im Wortlaut",
        appliesTo: "Gilt für",
        options: "Optionen",
        requires: "Verlangt",
        anchors: "Fundstelle",
        status: "Prüfstand",
        none: "keine",
        count: "Anzahl: {bounds}",
        amount: "Umfang: {bounds} {unit}",
        requirement: "Voraussetzung: {kind}",
        share: "Höchstanteil: {share} %",
        between: "{least} bis {most}",
        atLeast: "mindestens {value}",
        atMost: "höchstens {value}",
        unnamed: "{kind} ohne Namen",
        separator: " · ",
        listSeparator: ", ",
        // a selection of fewer than two linked options: the export names no kind until two are linked
        unlinked:
          "Diese Auswahlregel hat weniger als zwei verknüpfte Optionen. Verknüpfe mindestens zwei, damit der Export " +
          "sie als Auswahlregel nennt.",
        // what a button names a rule by: its kind and the start of its wording
        named: "{kind} „{wording}“",
        headingNamed: "{rule}, {status}",
        edit: "Regel bearbeiten",
        editNamed: "Regel bearbeiten: {rule}",
        close: "Schließen",
        // the rows a rule names in one role, or an assessment assesses (RuleTargets.vue)
        noneChosen: "Noch nichts gewählt.",
        search: "Suchen",
        moreMatch: "{count} {count|weiterer passt|weitere passen}; grenze die Suche ein.",
        noMatch: "Nichts passt zur Suche.",
        // a row chosen that is no longer among those to choose, and one whose words were never read
        offeredNoMore: "{label} (steht nicht mehr zur Wahl)",
        unnamedRow: "Eintrag",
        chosenSaid: "Du hast „{label}“ gewählt.",
        releasedSaid: "Du hast „{label}“ entfernt.",
        // closing a rule's form over a draft (RuleForm.vue)
        discardTitle: "Änderungen an der Regel verwerfen?",
        discardMessage: "Deine Änderungen an dieser Regel sind nicht gespeichert. Schließt du das Formular, gehen sie verloren.",
        discardConfirm: "Verwerfen",
        discardCancel: "Weiter bearbeiten",
        // a new rule's form cancelled over an entry (RuleNew.vue)
        newDiscardTitle: "Neue Regel verwerfen?",
        newDiscardMessage: "Die Regel ist noch nicht hinzugefügt. Verwirfst du sie, gehen deine Eingaben verloren.",
        // a rule's form (RuleForm.vue)
        formHeading: "{kind} bearbeiten",
        fields: {
          kind: "Art",
          verbatim: "Wortlaut",
          min_count: "Mindestanzahl",
          max_count: "Höchstanzahl",
          min_amount: "Mindestumfang",
          max_amount: "Höchstumfang",
          amount_unit: "Einheit des Umfangs",
          requirement_kind: "Art der Voraussetzung",
          max_share: "Höchstanteil (0 bis 1)",
          option_texts: "Optionen im Wortlaut, eine je Zeile",
          applies_to: "Gilt für",
          options: "Optionen",
          requires: "Verlangt",
          page: "Seite der Fundstelle",
        },
        kindHint:
          "Optionen trägt nur eine Auswahlregel, Verlangtes und die Art der Voraussetzung nur eine " +
          "Voraussetzungsregel, einen Höchstanteil nur eine Anrechnungsregel; mit einer anderen Art gehen sie beim Speichern.",
        save: "Regel speichern",
        // the button's name for a screen reader, its visible words first (WCAG 2.5.3): which rule it saves
        saveNamed: "Regel speichern: {rule}",
        saved: "Gespeichert.",
        unchanged: "Nichts geändert.",
        saveFailed: "Die Regel wurde nicht gespeichert.",
        changedMeanwhile: "Jemand hat die Regel inzwischen geändert; der neue Stand ist geladen.",
        fieldProblem: "{field}: {problem}",
        gone: "Diese Regel gibt es nicht mehr; die Regeln werden neu geladen.",
        // taking a rule away: a run's is rejected and stays, an editor's own is deleted
        reject: "Regel verwerfen",
        rejectNamed: "Regel verwerfen: {rule}",
        delete: "Regel löschen",
        deleteNamed: "Regel löschen: {rule}",
        rejectTitle: "Regel verwerfen?",
        rejectMessage: "Die Regel bleibt als verworfen stehen und geht nicht mehr in den Export.",
        deleteTitle: "Regel löschen?",
        deleteMessage: "Die Regel hast du oder die Redaktion von Hand angelegt; sie wird mit ihren Befunden gelöscht.",
        rejected: "Die Regel ist verworfen.",
        deleted: "Die Regel ist gelöscht.",
        takeFailed: "Die Regel wurde nicht weggenommen.",
        // a new rule (RuleNew.vue)
        add: "Regel anlegen",
        newHeading: "Neue Regel",
        pageHint: "Pflichtfeld. Die Seite der Datei, auf der die Regel steht.",
        create: "Anlegen",
        cancel: "Abbrechen",
        created: "Die Regel ist angelegt.",
        createFailed: "Die Regel wurde nicht angelegt.",
        problems: {
          not_count: "Hier gehört eine ganze Zahl ab 0 hin.",
          not_share: "Hier gehört eine Zahl von 0 bis 1 hin, etwa 0,5.",
          not_page: "Hier gehört eine Seite der Datei hin, ab 1.",
        },
        // leaving the page with a draft of a rule (DocumentEditors.vue)
        leave: "Deine Änderungen an den Regeln sind nicht gespeichert. Gehst du weiter, gehen sie verloren.",
      },
      // a document's assessments (plan M3a J; DocumentAssessments.vue, AssessmentItem.vue, AssessmentForm.vue)
      assessments: {
        heading: "Prüfungen",
        intro:
          "Prüfungen, ihre Teile und Bereiche, Modulprüfungen und Studienleistungen des Dokuments: woran sie hängen, " +
          "wie lange sie dauern, wie sie gewichtet und benotet sind und was sie prüfen.",
        loading: "Die Prüfungen werden geladen …",
        loadFailed: "Die Prüfungen wurden nicht geladen.",
        noneTitle: "Keine Prüfungen",
        noneBody: "Zu diesem Lehrplan sind keine Prüfungen erfasst.",
        noneBodyEditable: "Lege eine Prüfung an, wenn das Dokument eine vorsieht.",
        closed: {
          frozen: "Das Dokument ist festgeschrieben: Die Prüfungen sind nur zu lesen.",
          job_open: "Zu diesem Dokument läuft gerade ein Auftrag: Die Prüfungen sind bis zu seinem Ende nur zu lesen.",
          not_extracted: "Die Extraktion hat noch nicht jedes Arbeitspaket gelesen: Die Prüfungen sind bis dahin nur zu lesen.",
        },
        readOnly: "Prüfungen ändern die Eigentümerin oder der Eigentümer des Dokuments und die Redaktion.",
        unnamed: "Prüfung ohne Namen",
        // what an assessment states, in words (assessmentWords.ts)
        kind: "Art",
        parent: "Teil von",
        duration: "Dauer",
        weight: "Gewicht",
        graded: "Benotet",
        targets: "Prüft",
        levels: "Niveaus",
        minutes: "{minutes} {minutes|Minute|Minuten}",
        percent: "{weight} %",
        yes: "ja",
        no: "nein",
        none: "nicht angegeben",
        noTargets: "nichts verknüpft",
        noLevels: "keine",
        separator: ", ",
        // the list of an assessment's parts, for a screen reader
        parts: "Teile von „{title}“",
        // the ways on from an assessment, their names for a screen reader with the visible words first (WCAG 2.5.3)
        add: "Prüfung anlegen",
        addPart: "Teil anlegen",
        addPartNamed: "Teil anlegen: {title}",
        edit: "Bearbeiten",
        editNamed: "Bearbeiten: {title}",
        drop: "Entfernen",
        dropNamed: "Entfernen: {title}",
        dropTitle: "Prüfung entfernen?",
        dropMessage:
          "„{title}“ geht mit {parts} {parts|Teil|Teilen}, ihren Niveaus und den Befunden daran verloren. " +
          "Das lässt sich nicht rückgängig machen.",
        dropConfirm: "Entfernen",
        dropped: "„{title}“ ist entfernt.",
        dropFailed: "Die Prüfung wurde nicht entfernt.",
        gone: "Diese Prüfung gibt es nicht mehr; die Prüfungen werden neu geladen.",
        // an assessment's own review status, set by the editors (AssessmentItem.vue)
        reviewLabel: "Prüfstand von „{title}“",
        reviewStale: "Die Prüfung „{title}“ wurde inzwischen geändert und wird neu geladen. Setze den Prüfstand erneut.",
        // a rejected one, and a part of it, are left out of the Kern export with all their parts (kern_assessments.py)
        rejectedWithParts: "Verworfen: Diese Prüfung geht mit ihren Teilen und deren Niveaus nicht in den Export.",
        partOfRejected: "Nicht im Export: Die Prüfung, zu der dieser Teil gehört, ist verworfen.",
        // the form of one assessment, new or kept (AssessmentForm.vue)
        addHeading: "Neue Prüfung",
        addPartHeading: "Neuer Teil von „{title}“",
        editHeading: "„{title}“ bearbeiten",
        fields: {
          parent_id: "Teil von (Pflichtfeld)",
          assessment_kind: "Art (Pflichtfeld)",
          label: "Name",
          duration_minutes: "Dauer in Minuten",
          weight_percent: "Gewicht in Prozent",
          graded: "Benotet",
          targets: "Prüft",
        },
        hints: {
          parent_id: "Die Spezifikation, der Abschnitt der Gliederung oder die Prüfung, deren Teil sie ist.",
          assessment_kind: "Die Art aus der Liste der Prüfungsarten.",
          label: "Wie das Dokument sie nennt, etwa „Abschlussprüfung Teil 1“.",
          duration_minutes: "Eine ganze Zahl, wie das Dokument sie nennt.",
          weight_percent: "Der Anteil an der Prüfung, deren Teil sie ist: eine Zahl von 0 bis 100, etwa 37,5.",
          graded: "Ob das Dokument eine Note für sie vorsieht.",
          targets: "Die Abschnitte der Gliederung, die sie prüft.",
        },
        choose: "Bitte wählen",
        groups: { specification: "Spezifikationen", node: "Gliederung", assessment: "Prüfungen" },
        gradedUnknown: "nicht angegeben",
        // cancelled over a draft (AssessmentForm.vue)
        discardTitle: "Änderungen an der Prüfung verwerfen?",
        discardMessage: "Deine Eingaben zu dieser Prüfung sind nicht gespeichert. Schließt du das Formular, gehen sie verloren.",
        discardConfirm: "Verwerfen",
        discardCancel: "Weiter bearbeiten",
        noChoices: "Die Gliederung hat noch keinen Abschnitt.",
        problems: {
          not_whole: "Hier gehört eine ganze Zahl ab 0 hin.",
          not_weight: "Hier gehört eine Zahl von 0 bis 100 hin, etwa 37,5.",
          too_many_targets: "Wähle höchstens {most} {most|Abschnitt|Abschnitte}.",
        },
        // a kind the assessment keeps though the list offers it no more
        retiredKind: "{kind} (wird nicht mehr angeboten)",
        save: "Speichern",
        saveNamed: "Speichern: {title}",
        cancel: "Abbrechen",
        added: "Angelegt.",
        saved: "Gespeichert.",
        unchanged: "Nichts geändert.",
        saveFailed: "Die Prüfung wurde nicht gespeichert.",
        changedMeanwhile: "Jemand hat die Prüfung inzwischen geändert; der neue Stand ist geladen.",
        fieldProblem: "{field}: {problem}",
        // the levels at one assessment in their form (ValueSection.vue)
        levelsHeading: "Niveaus von „{title}“",
        // the button's name for a screen reader, its visible words first (WCAG 2.5.3)
        levelsSaveNamed: "Werte speichern: {title}",
        formFailed: "Die Niveaus lassen sich gerade nicht bearbeiten: Das Formular dazu wurde nicht geladen.",
        // leaving the page with a draft of an assessment or of its levels (DocumentEditors.vue)
        leave: "Deine Änderungen an den Prüfungen sind nicht gespeichert. Gehst du weiter, gehen sie verloren.",
      },
      // the frozen document's export as Curriculum-Kern RDF (DocumentKernExport.vue)
      kernExport: {
        heading: "Export als Curriculum-Kern",
        contains:
          "Die Datei beschreibt das festgeschriebene Dokument als RDF nach dem Curriculum-Kern (Turtle), unter " +
          "den IRIs, die es beim Festschreiben bekam: Werk, Ausgabe und Revision, Knoten, Aussagen und ihre " +
          "Fundstellen. Sie nennt die Quelle und den Rechtestatus der Wortlaute; ein Import dazu den Lehrplan von " +
          "MEM-Schule, die Namensnennung und, wo eingetragen, die Lizenz der Daten.",
        button: "Als Curriculum-Kern exportieren",
        working: "Der Export wird erstellt; das kann bis zu einer Minute dauern.",
        saved: "Die Datei {name} wurde dem Browser zum Speichern übergeben.",
        savedAccepted:
          "Die Datei {name} wurde dem Browser zum Speichern übergeben. Beim Festschreiben " +
          "{count|wurde|wurden} {count} {count|Verstoß|Verstöße} angenommen; der Kopf der Datei nennt die Zahl.",
        failed: "Der Export ließ sich nicht erstellen.",
        wait: "Versuch es in {count} {count|Sekunde|Sekunden} erneut.",
        again: "Versuch es gleich noch einmal.",
        saveFailed: "Die Datei wurde erstellt, ließ sich aber nicht an den Browser übergeben. Versuch es noch einmal.",
      },
      // its title, issuer and edition and its work (documentMeta.ts, DocumentEdition.vue)
      edition: {
        // the section (DocumentEdition.vue)
        heading: "Werk und Ausgabe",
        iri: "IRI",
        revision: "Revision",
        frozen: "Festgeschrieben am",
        none: "nicht angegeben",
        noIri: "noch keine; sie entsteht beim Festschreiben",
        saveFailed: "Die Angaben wurden nicht gespeichert.",
        workThere: "Vorhanden ist:",
        workTake: "Dieses Werk nehmen",
        workFailed: "Das Werk wurde nicht gesetzt.",
        // the title, issuer and edition (DocumentMetaForm.vue)
        metaHeading: "Titel, Herausgeber und Ausgabe",
        title: "Titel",
        regionsHint: "In diesen Ländern zählt der Bestand den Lehrplan. Ohne Auswahl zählt das Land des Werks.",
        regionsKeepIri: "Die IRI bleibt gleich.",
        titleHint: "Wie der Lehrplan sich selbst nennt.",
        issuer: "Herausgeber",
        issuerHint: "Wer den Lehrplan herausgibt, etwa das Ministerium. Daraus entsteht beim Festschreiben die IRI.",
        edition: "Ausgabe",
        editionHint: "Welche Ausgabe, etwa das Jahr oder die Auflage. Auch sie geht in die IRI ein.",
        named: "Das Dokument hat seine IRI: Herausgeber und Ausgabe bleiben, wie sie sind.",
        save: "Angaben speichern",
        saved: "Gespeichert.",
        unchanged: "Nichts geändert.",
        // a field's problem said where the keyboard stayed elsewhere (DocumentMetaForm.vue, WorkForm.vue)
        fieldProblem: "{field}: {problem}",
        // the work (WorkForm.vue)
        workHeading: "Werk",
        workIntro:
          "Das Werk fasst die Ausgaben eines Lehrplans zusammen. Sein Land und sein Kurztitel gehen in die IRI des " +
          "Werks und des Dokuments ein.",
        workWhich: "Welches Werk?",
        workExisting: "Ein bekanntes Werk",
        workNew: "Ein neues Werk",
        // looked up as the title is typed (SearchPicker.vue)
        workChosen: "Bekanntes Werk suchen",
        workList: "Gefundene Werke",
        workFound: "{count} {count|Werk|Werke} gefunden.",
        workFoundMost: "Mehr als {count} {count|Werk|Werke} gefunden. Tippe mehr, um sie einzugrenzen.",
        workFoundNone: "Kein Werk mit diesem Titel. Such ein anderes Wort, oder leg ein neues Werk an.",
        workPicked: "Gewählt: {work}",
        workChoose: "Such ein Werk und wähle es aus der Liste.",
        workTitle: "Titel des Werks",
        workRegion: "Land des Werks",
        workRegionPlaceholder: "Land wählen …",
        workRegionChoose: "Wähle das Land des Werks.",
        workShortTitle: "Kurztitel",
        workShortTitleHint:
          "Kleinbuchstaben und Ziffern, Wörter mit einem Bindestrich verbunden, etwa „klp-physik“: der letzte Teil " +
          "der IRI des Werks.",
        workShortTitleBad:
          "Der Kurztitel braucht Kleinbuchstaben oder Ziffern, Wörter mit je einem Bindestrich verbunden – ohne " +
          "Umlaute, Leerzeichen und Bindestrich am Anfang oder Ende.",
        workSave: "Werk setzen",
        workSaved: "Werk gesetzt.",
        // another in the place of the one it has
        workChange: "Werk ändern",
        workCancel: "Abbrechen",
        workUnchanged: "So steht das jetzige Werk schon da. Ändere, was nicht stimmt, oder brich ab.",
        workHeld: "Zum jetzigen Werk gehören noch andere Lehrpläne, oder es ist schon festgeschrieben: sein Titel bleibt darum, wie er ist. Ein anderes Werk braucht einen anderen Kurztitel.",
        workSame: "Dieses Werk hat das Dokument schon. Wähle ein anderes.",
        // what goes with it (WorkLetGo.vue)
        workOwesCheck: "Danach braucht das Dokument vor dem Festschreiben eine neue Prüfung.",
        workLetsGo: "Die ersetzte Ausgabe „{edition}“ entfällt, denn sie gehört zum bisherigen Werk. Ist sie auch eine Ausgabe des neuen, dann wähle sie danach wieder aus.",
        // the edition it supersedes (SupersedesForm.vue; the fact in DocumentEdition.vue)
        supersedes: "Ersetzt",
        supersedesHeading: "Ersetzte Ausgabe",
        supersedesIntro:
          "Ersetzt dieses Dokument eine frühere Ausgabe desselben Werks, steht das im Kern-Graphen. Zur Wahl stehen " +
          "die festgeschriebenen Ausgaben des Werks unter einer anderen IRI.",
        supersedesLoading: "Die Ausgaben des Werks werden geladen …",
        supersedesLoadFailed: "Die Ausgaben des Werks wurden nicht geladen.",
        supersedesNone:
          "Von diesem Werk ist keine andere Ausgabe festgeschrieben, die du lesen darfst: Es gibt nichts zu ersetzen.",
        supersedesNoWork: "Ersetzen lässt sich nur eine Ausgabe desselben Werks: Erst braucht das Dokument sein Werk.",
        supersedesChosen: "Ersetzte Ausgabe",
        supersedesNothing: "keine",
        supersedesOption: "{edition} ({iri})",
        supersedesSave: "Ersetzte Ausgabe speichern",
        supersedesSaved: "Gespeichert.",
        supersedesFailed: "Die ersetzte Ausgabe wurde nicht gespeichert.",
      },
      // where the document comes from: its entry's provenance and fetching (DocumentSource.vue)
      source: {
        heading: "Herkunft",
        loading: "Die Herkunft wird geladen.",
        hidden: "Den Registereintrag dieses Dokuments sieht dein Konto nicht.",
        failed: "Die Herkunft wurde nicht geladen.",
      },
      // the frozen document published to every account, and taken back (DocumentPublication.vue)
      publication: {
        heading: "Freigabe",
        loading: "Der Rechtestatus der Quelle wird geladen …",
        unpublishedOwn: "Diese Revision ist nicht freigegeben: Nur du und die Redaktion sehen sie.",
        unpublished: "Diese Revision ist nicht freigegeben: Nur die Redaktion sieht sie, und das Konto, dem sie gehört.",
        // another of its IRI, which stays on the map
        otherPublished: "Freigegeben ist Revision {revision}: Die kann jedes Konto lesen.",
        published: "Freigegeben am {date}: Jedes Konto kann den Lehrplan lesen.",
        // what others see, by the rights of the source (publicationWords.ts); the service may hold the wording back all
        // the same
        seenOutline: "Beim Rechtestatus „{rights}“ sehen andere Gliederung und Angaben, nicht den Wortlaut.",
        seenWhole:
          "Beim Rechtestatus „{rights}“ sehen andere Gliederung, Angaben und Wortlaut. Den Wortlaut kann die " +
          "Administration für alle sperren.",
        // each row but one rejected, whatever its review status
        seenContent: "Auch was noch nicht geprüft ist, sehen andere; nur Verworfenes nicht.",
        // with open rights: the blocks of the whole file, were they extracted or not
        seenFile: "Auch den vollständigen Text der Quelldatei können andere lesen, falls die Administration ihn nicht sperrt.",
        seenOwnFile:
          "Auch den vollständigen Text der Datei, die du selbst eingebracht hast, können andere lesen, falls die " +
          "Administration ihn nicht sperrt.",
        seenInterpretation: "Von der Deutung sehen andere nur, was bestätigt ist.",
        rightsFollow: "Der Rechtestatus steht an der Quelle. Wird er dort geändert, gilt das auch für diese Freigabe.",
        toSource: "Zur Quelle",
        toRights: "Rechtestatus ändern",
        byEditors: "Freigeben kann ihn die Redaktion.",
        // what an account brought in: no editor but that account publishes it
        byYou: "Die Quelle hast du selbst eingebracht. Freigeben kannst deshalb nur du, und nur mit der Redaktionsrolle.",
        // before the press: who takes it back could not give it again
        notAgainByYou: "Ohne die Redaktionsrolle kannst du ihn danach nicht wieder freigeben.",
        notAgainByEditors: "Wieder freigeben kann ihn danach nur, wem die Quelle gehört, mit Redaktionsrolle.",
        withdrawnByEditors: "Zurücknehmen kann die Freigabe nur die Redaktion.",
        publish: "Für alle Konten freigeben",
        withdraw: "Freigabe zurücknehmen",
        publishedSaid: "Der Lehrplan ist freigegeben.",
        withdrawnSaid: "Die Freigabe dieser Revision ist zurückgenommen.",
        publishFailed: "Der Lehrplan wurde nicht freigegeben.",
        withdrawFailed: "Die Freigabe wurde nicht zurückgenommen.",
        // the answer did not come, nor the document read again
        unknown: "Ob der Lehrplan freigegeben ist, ist nicht bekannt. Lade die Seite neu und sieh nach.",
        // the refusal `not_frozen` here: its own words elsewhere are about changing a draft
        notFrozen: "Freigeben lässt sich nur ein festgeschriebenes Dokument.",
      },
      // the revisions of the document's IRI (RevisionList.vue)
      revisions: {
        heading: "Revisionen dieser IRI",
        frozen: "Revision {revision}, festgeschrieben am {date}",
        draft: "Revision {revision}, Entwurf",
        failed: "Die Revisionen dieser IRI wurden nicht geladen.",
      },
      // the document's revision: frozen and copied (documentRevision.ts, RevisionNotice.vue)
      revision: {
        frozen: "Festgeschrieben am {date}, Revision {revision}.",
        frozenText: "Baum, Angaben und Werk bleiben, wie sie sind; weiter geht es in einer Entwurfskopie.",
        // to who only reads it: a draft copy is not theirs to make
        frozenTextRead: "Baum, Angaben und Werk bleiben, wie sie sind.",
        iri: "IRI: {iri}",
        // said where the keyboard was elsewhere as the document was frozen (DocumentView.vue)
        frozenSaid: "Das Dokument ist festgeschrieben.",
        copy: "Als Entwurf kopieren",
        copyFailed: "Die Entwurfskopie wurde nicht angelegt.",
        toDraft: "Zum offenen Entwurf",
        draft: "Entwurfskopie von Revision {revision}.",
        draftText: "Bearbeite und prüfe sie, dann schreibe sie fest; bis dahin gilt die festgeschriebene Revision.",
        toOriginal: "Zur festgeschriebenen Revision",
        copied: "Entwurfskopie angelegt.",
      },
      runs: "Läufe der Stufen",
      runsTable: "Tabelle der Läufe",
      noRuns: "Noch keine Läufe.",
      columns: {
        stage: "Stufe",
        attempt: "Versuch",
        state: "Stand",
        started: "Beginn",
        finished: "Ende",
        failure: "Grund",
      },
    },
    list: {
      heading: "Dokumente",
      untitled: "Dokument ohne Titel vom {made}",
      empty: "Aus diesem Eintrag ist noch kein Dokument angelegt.",
      // a document imported from a MEM plan rather than extracted (SourceDocuments.vue)
      imported: "Import aus MEM-Schule",
      loadFailed: "Die Dokumente wurden nicht geladen.",
    },
    tree: {
      loadFailed: "Der Baum des Dokuments wurde nicht geladen.",
      heading: "Baum: {title}",
      // to who only reads it
      headingRead: "Lesen: {title}",
      headingGone: "Lehrplan",
      back: "Zum Dokument",
      treeHeading: "Knoten und Aussagen",
      treeHeadingRead: "Gliederung und Aussagen",
      // ways between the row chosen, its panel and the source on a long page (DocumentTreeView.vue)
      jump: {
        toPanel: "Zur Auswahl",
        toRow: "Zurück zur Zeile im Baum",
        toSource: "Zur Quelle",
        // "toRow" pressed while the status filter hides the row chosen
        rowFiltered: "Die gewählte Zeile ist durch den Filter ausgeblendet.",
      },
      detail: {
        heading: "Auswahl",
        none: "Wähle im Baum eine Zeile: Hier stehen dann ihre Felder und Fundstellen, darunter ihre Stelle in der Quelle.",
        // where the page shows no source
        noneNoSource: "Wähle im Baum eine Zeile: Hier stehen dann ihre Felder und Fundstellen.",
        node: "Knoten {name}",
        statement: "Aussage",
      },
      label: "Knoten und Aussagen des Dokuments",
      untitled: "ohne Titel",
      // what a row is, said to a screen reader before its label (treeRowWords.ts)
      kinds: { node: "Knoten", statement: "Aussage" },
      findings: "{count} {count|Befund|Befunde}",
      matching: "{count} {count|Zeile passt|Zeilen passen} zum Filter.",
      noMatch: "Keine Zeile passt zum Filter.",
      empty: {
        title: "Noch keine Knoten",
        body: "Die Extraktion hat in diesem Dokument noch keinen Knoten angelegt.",
      },
      // the form's fields by their keys (backend app/vocab/forms.py)
      fields: {
        original_title: "Titel",
        function: "Funktion",
        node_type: "Knotentyp",
        code: "Code",
        obligation: "Verbindlichkeit",
        verbatim: "Wortlaut",
        lead_in: "Einleitungssatz",
        statement_kind: "Art der Aussage",
        subkind: "Unterart",
        addressees: "Adressaten",
        // not a field of the form: a statement's anchors in its draft (anchorDraft.ts)
        anchors: "Fundstellen",
        codeText: "Code im Wortlaut",
        levelText: "Niveau im Wortlaut",
        timeText: "Zeit im Wortlaut",
        contextText: "Kontext im Wortlaut",
        referenceMarker: "Verweis im Wortlaut",
        exampleText: "Beispiel im Wortlaut",
        purposeText: "Zweck im Wortlaut",
      },
      // cv:Origins by notation without its "orig_" (RowDetail.vue)
      origins: {
        source: "aus der Quelle",
        inherited: "vererbt",
        rule: "per Regel",
        model: "vom Modell",
        human: "redaktionell",
        official: "amtlich",
        import: "aus einem Datensatz übernommen",
      },
      facts: { origin: "Herkunft", status: "Prüfstand", revision: "Revision", iri: "IRI" },
      source: {
        heading: "Quelle",
        page: "Seite {page} von {pages}",
        printedPage: "Seite {page} von {pages} (gedruckt {printed})",
        citedNote: "Mit „Beleg“ markiert: die Blöcke, die die gewählte Zeile nennt.",
        loadFailed: "Die Quelle wurde nicht geladen.",
        // to who read it when its rights were closed (treeLost.ts)
        closed: "Die Quelle zeigen wir hier nicht mehr.",
        // choosing a statement's anchor in the source (BlockList.vue, SourcePane.vue)
        pick: "Block {id} als Fundstelle wählen",
        pickLabel: "Als Fundstelle wählen",
        pickNote: "Wähle die Blöcke, in denen die Aussage steht, und übernimm sie als Fundstelle.",
        take: "{count|Gewählten Block|Gewählte Blöcke} als Fundstelle übernehmen ({count})",
        notFound: "Seite {page} als „nicht gefunden“ übernehmen",
        // how an anchor taken went (AnchorTaking)
        taken: "Fundstelle übernommen – {anchor}.",
        held: "Diese Fundstelle steht schon im Entwurf – {anchor}.",
        refused: "Der Entwurf nimmt keine Fundstelle mehr an; er lässt sich nicht mehr speichern.",
      },
      notGiven: "nicht angegeben",
      assignedCode: "{code} (aus der Position vergeben)",
      // the row's form (FormFieldInput.vue, RowForm.vue)
      form: {
        choose: "Bitte wählen",
        none: "keine Angabe",
        unknownValue: "unbekannt: {iri}",
        save: "Änderungen speichern",
        saveFailed: "Die Änderung wurde nicht gespeichert.",
        saved: "Gespeichert.",
        unchanged: "Nichts geändert, nichts zu speichern.",
        closedLabel: "Nicht gespeichert",
        closedNamed: "Nicht gespeichert: {title}",
        keptDraft: "Dein Entwurf, zum Abschreiben – er wurde nicht gespeichert:",
      },
      // a field's problem by the server's word for it (invalid_field details.problem; rowSave.ts)
      problems: {
        unknown: "Dieses Feld kennt das Formular nicht.",
        required: "Dieses Feld braucht einen Wert.",
        not_text: "Hier gehört ein Text hin.",
        not_list: "Hier gehört eine Auswahl von Werten hin.",
        too_long: "Der Text ist länger, als dieses Feld erlaubt.",
        not_storable: "Der Text enthält Zeichen, die sich nicht speichern lassen.",
        not_offered: "Diesen Wert bietet die Auswahlliste nicht an.",
        not_under: "Dieser Wert passt nicht zur gewählten Funktion oder Art.",
        unknown_block: "Ein gewählter Block steht nicht in der Umwandlung; entferne die Fundstelle und wähle neu.",
        no_page: "Eine gewählte Seite gibt es in der Datei nicht; entferne die Fundstelle und wähle eine andere.",
        // a set of values (backend app/vocab/value_checks.py, app/api/values.py)
        not_held: "Einen Wert dieser Art trägt diese Zeile nicht.",
        out_of_order: "Das Ende des Bereichs liegt vor seinem Anfang.",
        unknown_value: "Diesen Wert gibt es an dieser Zeile nicht mehr; lade die Zeile neu.",
        refused: "Die Datenbank hat diesen Wert abgewiesen; prüfe die Angaben.",
        // an assessment's parent among its own parts (backend app/db/assessments.py)
        cycle: "Eine Prüfung kann nicht Teil eines ihrer eigenen Teile sein.",
        other: "Dieser Wert lässt sich so nicht speichern.",
        elsewhere: "Ein Feld, das dieses Formular nicht zeigt, lässt sich so nicht setzen.",
      },
      // adding a row (rowCreate.ts, RowCreator.vue)
      create: {
        failed: "Die Zeile wurde nicht angelegt.",
        save: "Anlegen",
        cancel: "Abbrechen",
        created: "Angelegt.",
        // the ways on from a row chosen (RowActions.vue), and at the tree's top (DocumentTreeView.vue)
        child: "Unterknoten anlegen",
        statement: "Aussage anlegen",
        node: "Knoten anlegen",
        headingTop: "Neuer Knoten auf oberster Ebene",
        headingChild: "Neuer Knoten unter {name}",
        headingStatement: "Neue Aussage zu {name}",
        parentGone: "Die Zeile, unter der du anlegen wolltest, gibt es nicht mehr; der Baum wird neu geladen.",
        discard: {
          title: "Neue Zeile verwerfen?",
          message: "Die Zeile ist noch nicht angelegt. Verwirfst du sie, gehen deine Eingaben verloren.",
          confirm: "Verwerfen",
          cancel: "Weiter eintragen",
        },
      },
      // the document's tree checked again (treeCheck.ts, TreeTools.vue)
      check: {
        button: "Erneut prüfen",
        failed: "Die Prüfung wurde nicht gestartet.",
        lost: "Die Prüfung läuft im Konto des Eigentümers; lies den Baum neu, wenn sie fertig ist.",
        readAgain: "Baum neu lesen",
        running: "Die Prüfung läuft noch.",
        done: "Die Prüfung ist fertig; der Baum ist neu gelesen.",
      },
      // a row's review status (rowReview.ts, ReviewToggles.vue)
      review: {
        label: "Prüfstand",
        set: "Prüfstand: {status}.",
        stale: "Die Zeile wurde inzwischen geändert; der Baum wird neu geladen. Setze den Prüfstand erneut.",
        failed: "Der Prüfstand wurde nicht gesetzt.",
      },
      // taking a row away (rowDrop.ts, RowActions.vue); dropped, deleted, rejected, stale by the outcome
      drop: {
        delete: "Löschen",
        reject: "Verwerfen",
        titleNode: "Knoten löschen?",
        titleReject: "Aussage verwerfen?",
        titleDelete: "Aussage löschen?",
        messageNode:
          "Der Knoten wird gelöscht – mit {under} {under|Unterknoten|Unterknoten}, {statements} {statements|Aussage|Aussagen} und ihren Befunden. " +
          "Prüfungen daran gehen mit ihren Teilen mit; Regeln und Prüfungen, die etwas davon nennen, verlieren diese Verknüpfung.",
        messageReject: "Die Aussage bleibt im Baum, als verworfen; ihr Prüfstand lässt sich zurücksetzen.",
        messageDelete: "Die von Hand angelegte Aussage wird gelöscht, mit ihren Fundstellen und Befunden.",
        dropped: "Gelöscht: der Knoten mit {under} {under|Unterknoten|Unterknoten} und {statements} {statements|Aussage|Aussagen}.",
        // said after it where there were some: what went beside the tree's rows, what stays cut
        droppedAssessments: "{count} {count|Prüfung ging|Prüfungen gingen} mit.",
        droppedLinks:
          "{count} {count|Verknüpfung von Regeln oder Prüfungen ist|Verknüpfungen von Regeln oder Prüfungen sind} gelöst.",
        deleted: "Die Aussage ist gelöscht.",
        rejected: "Die Aussage ist verworfen; sie bleibt im Baum.",
        stale: "Die Zeile wurde inzwischen geändert; der Baum wird neu geladen. Prüfe sie, bevor du es noch einmal versuchst.",
        failed: "Die Zeile wurde nicht gelöscht.",
      },
      // why the tree only reads: the document's state (TreeOut.closed), else the caller's role (RowPanel.vue)
      closed: {
        frozen: "Das Dokument ist festgeschrieben; Änderungen gehen nur in einer Entwurfskopie.",
        job_open: "Zu diesem Dokument läuft gerade ein Auftrag; bearbeiten lässt es sich wieder, sobald er fertig ist.",
        not_extracted:
          "Die Extraktion hat noch nicht jedes Arbeitspaket gelesen, oder der Import aus MEM-Schule hat seinen " +
          "Baum noch nicht geschrieben; bearbeiten lässt es sich danach.",
        noRole: "Bearbeiten dürfen der Eigentümer und die Redaktion.",
      },
      gone: "Diese Zeile gibt es nicht mehr; der Baum wird neu geladen.",
      // a row a link or bookmark names that the tree does not hold (DocumentTreeView.vue)
      notHeld: "Die verlinkte Zeile steht nicht im Baum; sie wurde wohl entfernt.",
      // a draft asked about before it goes (DocumentTreeView.vue, leaveGuard.ts)
      leave: {
        title: "Änderungen verwerfen?",
        message: "Deine Änderungen an dieser Zeile sind nicht gespeichert. Gehst du weiter, gehen sie verloren.",
        confirm: "Verwerfen",
        cancel: "Weiter bearbeiten",
      },
      // a change laid beside the row as another stored it (ConflictPanel.vue)
      conflict: {
        heading: "Inzwischen gespeichert",
        intro:
          "Jemand hat diese Zeile geändert, während du sie bearbeitet hast. Entscheide bei jedem Feld unten, welcher Wert gilt, und speichere dann erneut.",
        introNothing:
          "Jemand hat diese Zeile geändert, während du sie bearbeitet hast. Diese Änderungen sind übernommen; speichere erneut, um deine dazuzulegen.",
        introAgain:
          "Jemand hat diese Zeile inzwischen gespeichert. Deine Änderungen sind noch nicht gespeichert; speichere erneut.",
        yours: "Dein Wert",
        stored: "Gespeichert",
        keep: "Meins behalten",
        take: "Gespeichertes nehmen",
        taken: "Übernommen, weil nur dort geändert:",
        empty: "leer",
        undecided: "Entscheide zuerst bei jedem Feld oben, welcher Wert gilt.",
      },
      anchors: {
        heading: "Fundstellen",
        none: "Keine Fundstelle.",
        where: "Seite",
        how: "Fundart",
        quote: "Zitat",
        blocks: "Blöcke",
        unchecked: "noch nicht geprüft",
        // cv:MatchKinds by notation (anchorWords.ts)
        matches: {
          exact: "wörtlich gefunden",
          whitespace: "bis auf Leerraum gefunden",
          elided: "mit Auslassung gefunden",
          normalized: "gefunden bis auf Trennstriche und Anführungszeichen",
          fuzzy: "nur unscharf gefunden, kein Wortlautbeleg",
          notFound: "nicht gefunden",
        },
        scored: "{found} (Übereinstimmung {score})",
        page: "Seite {page}",
        pages: "Seiten {first}–{last}",
        printed: "{pages} (gedruckt {printed})",
        noPage: "ohne Seite",
        show: "Seite {page} in der Quelle zeigen",
        // an anchor of a draft (anchorDraft.ts): blocks chosen in the source, or the page a passage stands on unfound
        draftBlocks: "{pages}: {count} {count|Block|Blöcke} ({ids})",
        draftPage: "Auf {pages} nicht gefunden",
        // the anchors of a statement's draft (AnchorDraftList.vue)
        draftHeading: "Fundstellen im Entwurf",
        draftNone: "Noch keine Fundstelle. Wähle in der Quelle die Blöcke, in denen die Aussage steht, und übernimm sie; steht sie in keinem, übernimm die Seite als nicht gefunden.",
        remove: "Entfernen",
      },
      // a row's levels, time spans and workloads (plan M3a G: valueWords.ts, valueDraft.ts, ValueSection.vue)
      values: {
        // a value's fields by their keys (backend app/vocab/value_forms.py)
        fields: {
          level: "Niveau",
          level_to: "Bis Niveau",
          relation: "Art der Zuordnung",
          dimension: "Niveaudimension",
          competence_dimension: "Kompetenzbereich",
          time_kind: "Art des Zeitraums",
          span_from: "Von",
          span_to: "Bis",
          time_relation: "Zeitbezug",
          amount: "Umfang",
          amount_to: "Bis",
          unit: "Einheit",
          workload_kind: "Art des Umfangs",
          is_recommendation: "Richtwert, nicht verbindlich",
          minutes_per_unit: "Minuten je Einheit",
          total: "Gesamtumfang",
          // a specification's applicability context's (ContextItemForm.vue)
          sector: "Bildungsbereich",
          formality: "Formalität",
          institution_text: "Einrichtung",
          target_group_text: "Zielgruppe",
        },
        heading: "Niveau, Zeit, Umfang",
        none: "Noch nichts erfasst.",
        // each kind, over its values and in a conflict (ValueSection.vue, ValueConflict.vue)
        kinds: { level_assignments: "Niveau", time_spans: "Zeitraum", workloads: "Umfang", contexts: "Geltungskontext" },
        add: {
          level_assignments: "Niveau hinzufügen",
          time_spans: "Zeitraum hinzufügen",
          workloads: "Umfang hinzufügen",
          contexts: "Geltungskontext hinzufügen",
        },
        // who stated a value, and how far it is reviewed
        stated: "{origin} · {status}",
        reviewLabel: "Prüfstand von „{value}“",
        // a value's review status set, told apart from the row's own (RowPanel.vue)
        reviewSet: "Prüfstand von „{value}“: {status}.",
        reviewStale: "Der Wert „{value}“ wurde inzwischen geändert und wird neu geladen. Setze den Prüfstand erneut.",
        reviewStaleContext:
          "Der Geltungskontext „{value}“ wurde inzwischen geändert und wird neu geladen. Setze den Prüfstand erneut.",
        // the most entries of a kind a holder takes (valueDraft.MOST_VALUES)
        most: "Mehr als {most} {most|Eintrag|Einträge} dieser Art werden nicht angenommen.",
        save: "Werte speichern",
        saving: "Die Werte werden gespeichert …",
        saveFailed: "Die Werte wurden nicht gespeichert.",
        // a set laid beside the values as another stored them (ValueConflict.vue)
        conflict: {
          intro:
            "Jemand hat diese Werte geändert, während du sie bearbeitet hast. Entscheide bei jeder Art unten, welcher Stand gilt, und speichere dann erneut.",
          introNothing:
            "Jemand hat diese Werte geändert, während du sie bearbeitet hast. Diese Änderungen sind übernommen; speichere erneut, um deine dazuzulegen.",
          introAgain:
            "Jemand hat inzwischen etwas gespeichert. Deine Werte sind noch nicht gespeichert; speichere erneut.",
          yours: "Dein Stand",
          empty: "keine",
        },
        // an entry of the values' form (ValueItemForm.vue): by its kind and place
        entry: {
          level_assignments: "Niveau {place}",
          time_spans: "Zeitraum {place}",
          workloads: "Umfang {place}",
          contexts: "Geltungskontext {place}",
        },
        // a problem the store found with a context as a whole, named by the context (ContextItemForm.vue)
        contextProblem: "{entry}: {problem}",
        // a field or a kind of values within a context - a period's field within its workload -, as a problem there
        // is said (ValueSection.vue)
        inContext: "{context}, {field}",
        // what the store refused at a context as a whole (backend `refused` at `contexts[0]`)
        contextRefused: "Die Datenbank hat diesen Geltungskontext abgewiesen; prüfe seine Angaben.",
        remove: "{entry} entfernen",
        // an add button's name: its visible words, then what it adds to - an entry's, with the entry's holder
        addNamed: "{add}: {holder}",
        entryOf: "{entry}, {holder}",
        // a workload's periods, a group within it (ValueItemForm.vue)
        periodsOf: "Zeiträume von {entry}",
        // a value in words (valueWords.ts)
        words: {
          levelRange: "{from} bis {to}",
          numberRange: "{from}–{to}",
          span: "{kind} {span}",
          spanFrom: "{kind} ab {from}",
          spanTo: "{kind} bis {to}",
          amount: "{amount} {unit}",
          // a unit without a counted word below: by its label
          amountLabelled: "{unit}: {amount}",
          recommendation: "Richtwert",
          minutes: "je {minutes} {minutes|Minute|Minuten}",
          total: "Gesamtumfang",
          periods: "in {spans}",
        },
        // a workload's unit counted, by its notation in cv:WorkloadUnits; one not here is named by its label
        units: {
          lesson: "{count|Unterrichtsstunde|Unterrichtsstunden}",
          teachingUnit: "{count|Unterrichtseinheit|Unterrichtseinheiten}",
          hour: "{count|Zeitstunde|Zeitstunden}",
          weeklyLesson: "{count|Wochenstunde|Wochenstunden}",
          ectsCredit: "{count|ECTS-Leistungspunkt|ECTS-Leistungspunkte}",
          day: "{count|Tag|Tage}",
          week: "{count|Woche|Wochen}",
          month: "{count|Monat|Monate}",
          semester: "{count|Semester|Semester}",
          year: "{count|Jahr|Jahre}",
        },
        // a change of a statement refused at one of its levels (rowSave.ts): `level_assignments[0].level`
        heldInWay: "Das Niveau „{value}“ unter „Niveau, Zeit, Umfang“ steht dem entgegen; ändere oder entferne es zuerst. {problem}",
        // a number's problem, found before the set is sent (valueDraft.ts)
        problems: {
          not_number: "Hier gehört eine Zahl ab 0 hin, etwa 7,5.",
          not_whole: "Hier gehört eine ganze Zahl von 1 bis 2.147.483.647 hin.",
          too_many_digits: "Diese Zahl hat mehr als 15 Ziffern.",
        },
      },
      // a node's placements, under its values in the row's panel (NodePlacements.vue, PlacementItemForm.vue,
      // placementDraft.ts; plan M3a K)
      placements: {
        heading: "Verwendungen",
        intro: "Wo dieser Abschnitt eingebunden ist: in welcher Spezifikation oder Variante, an welcher Stelle und wie verbindlich.",
        none: "Dieser Abschnitt ist noch nirgends eingebunden.",
        noPlaces: "Das Dokument nennt keine Spezifikation, in die du den Abschnitt einbinden kannst.",
        // an entry's fields by their keys (backend app/api/placements.py, PlacementIn)
        fields: {
          specification_id: "Spezifikation",
          variant_id: "Variante",
          in_node_id: "An Stelle",
          obligation: "Verbindlichkeit (Pflichtfeld)",
          grade_weight: "Notengewicht",
        },
        hints: {
          specification_id:
            "Wähle eine Spezifikation, eine Variante oder beides. Nenne bei einer Variante auch ihre Spezifikation: Nur dann zählt die Prüfung der Leistungspunkte je Semester die Verwendung mit.",
          variant_id: "Eine Variante der Spezifikation, etwa ein Schwerpunkt.",
          in_node_id:
            "Wo im Lehrplan der Abschnitt steht, etwa in einem Pflichtbereich. Such die Stelle und wähle sie; wähle keine, wenn das Dokument keine Stelle nennt.",
          obligation: "Wie verbindlich der Abschnitt dort ist.",
          grade_weight: "Sein Gewicht in der Gesamtnote, etwa 1,5. Lass das Feld leer, wenn das Dokument keines nennt.",
        },
        choose: "Bitte wählen",
        noChoice: "keine",
        entry: "Verwendung {place}",
        add: "Verwendung hinzufügen",
        remove: "Verwendung {place} entfernen",
        added: "Verwendung {place} hinzugefügt.",
        removed: "Verwendung {place} entfernt.",
        save: "Verwendungen speichern",
        saveNamed: "Verwendungen speichern: {title}",
        saving: "Die Verwendungen werden gespeichert …",
        saveFailed: "Die Verwendungen wurden nicht gespeichert.",
        changedMeanwhile:
          "Jemand hat diesen Abschnitt inzwischen geändert. Deine Einträge sind noch da; prüfe sie und speichere erneut.",
        // a placement found gone as its values were saved (RowPanel.vue)
        gone: "Diese Verwendung gibt es nicht mehr; der Baum wird neu geladen.",
        // a placement's own review status, set by the editors (PlacementReview.vue)
        reviewLabel: "Prüfstand von „{title}“",
        reviewStale: "Die Verwendung „{title}“ wurde inzwischen geändert und wird neu geladen. Setze den Prüfstand erneut.",
        // the most a node takes (placementDraft.MOST_PLACEMENTS)
        most: "Mehr als {most} {most|Verwendung|Verwendungen} nimmt ein Abschnitt nicht an.",
        problems: { nowhere: "Wähle eine Spezifikation oder eine Variante." },
        // a placement in words (placementDraft.ts)
        variantOf: "{specification} – {variant}",
        at: "an {node}",
        weight: "Notengewicht {weight}",
        retired: "{value} (wird nicht mehr angeboten)",
        unknownPlace: "eine Stelle, die es nicht mehr gibt",
        // where a placement is, chosen by a search over the outline (PlacePicker.vue): names of its buttons with
        // their visible words first (WCAG 2.5.3)
        placeSearch: "Stelle suchen",
        placeChosen: "Gewählt: {place}",
        placeNone: "Keine Stelle gewählt.",
        placeRelease: "Stelle lösen",
        placeReleaseNamed: "Stelle lösen: {place}",
        placeChoose: "{place} wählen",
        placeMore: "{count} {count|weitere Stelle passt|weitere Stellen passen}; grenze die Suche ein.",
        placeNoMatch: "Keine Stelle passt zur Suche.",
        placeChosenSaid: "Du hast „{place}“ gewählt.",
        placeReleasedSaid: "Du hast die Stelle „{place}“ gelöst.",
        untitled: "ohne Titel",
        // a node without code and title, told apart from its siblings by its position
        untitledAt: "ohne Titel (Stelle {position})",
        // a placement's values named by its place among the node's and where it is (ValueSection.vue)
        named: "Verwendung {place}: {where}",
        // a placement's time spans and workloads, under it (ValueSection.vue): its visible words first
        valuesHeading: "Zeit und Umfang: {title}",
        valuesSaveNamed: "Werte speichern: {title}",
      },
      // cv:ReviewStatuses by notation without its "rev_" (reviewStatus.ts)
      statuses: { proposed: "Vorgeschlagen", confirmed: "Bestätigt", rejected: "Verworfen" },
      // the first of them to who does not judge (reviewStatus.ts)
      unchecked: "Noch nicht geprüft",
      filter: {
        label: "Nach Prüfstand filtern",
        option: "{label}: {nodes} {nodes|Knoten|Knoten}, {statements} {statements|Aussage|Aussagen}",
        all: "Alle zeigen",
      },
    },
  },
} as const;

type Messages = typeof messages;

/** The locale the UI formats its numbers, plural forms and dates in. */
export const LOCALE = "de-DE";

/** A day the server names without a time ("01.12.2026"): the same day in every time zone. */
export const dayFormat = new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium", timeZone: "UTC" });

/** A moment as the pages show it, date and time ("22.10.2026, 23:07"): one format wherever it shows. */
export const momentFormat = new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium", timeStyle: "short" });

/**
 * `{count|Abschnitt|Abschnitte}` - the noun in the form that agrees with
 * `count`. Per placeholder rather than per message, because one sentence can
 * hold two counts whose nouns agree with different ones.
 */
const PLURAL = /\{(\w+)\|([^|{}]*)\|([^|{}]*)\}/g;

const pluralRules = new Intl.PluralRules(LOCALE);
const numberFormat = new Intl.NumberFormat(LOCALE);

/** What a wording is filled with: counts, codes, names. */
export type MessageParams = Record<string, string | number | boolean>;

/** A wording, or a group of them, as the catalogue nests them. */
export interface Catalogue {
  readonly [name: string]: string | Catalogue;
}

/**
 * A parameter as the sentence shows it. A number of five digits and more is
 * grouped the German way ("125.000"), a fraction takes the decimal comma; four
 * digits stay as they are - how German prints them, and how a year reads.
 */
function display(value: string | number | boolean): string {
  if (typeof value !== "number") return String(value);
  return !Number.isInteger(value) || Math.abs(value) >= 10000 ? numberFormat.format(value) : String(value);
}

function applyPlurals(text: string, params: MessageParams): string {
  return text.replace(PLURAL, (match, name: string, one: string, other: string) => {
    const given = params[name];
    // A missing, blank or non-numeric count leaves the placeholder in plain
    // sight; picking a form would render confident nonsense. `Number("")` is 0,
    // not NaN, so a blank is ruled out by hand.
    if (given === undefined || given === "") return match;
    const count = Number(given);
    if (Number.isNaN(count)) return match;
    // Intl decides the category, so the rule stays the locale's.
    return pluralRules.select(count) === "one" ? one : other;
  });
}

/**
 * The wording at the dotted `key` in `catalogue`, filled with `params`; the key
 * itself where the catalogue holds no wording there, so a gap shows on screen.
 * Named placeholders keep sentences whole for translation instead of gluing
 * fragments together.
 */
export function translate(catalogue: Catalogue, key: string, params?: MessageParams): string {
  const value = key.split(".").reduce<unknown>((node, part) => (node as Record<string, unknown>)?.[part], catalogue);
  if (typeof value !== "string") return key;
  if (!params) return value;
  return applyPlurals(value, params).replace(/\{(\w+)\}/g, (match, name: string) =>
    Object.hasOwn(params, name) ? display(params[name]) : match,
  );
}

/** The app's wording at `key`, e.g. t("login.errors.empty"). */
export function t(key: string, params?: MessageParams): string {
  return translate(messages, key, params);
}

export type { Messages };
