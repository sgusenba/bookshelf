"""German UI texts. Keys are the English strings used in templates and code."""

DE: dict[str, str] = {
    # Navigation and general
    "Bookshelf": "Bücherregal",
    "Books": "Bücher",
    "Add": "Hinzufügen",
    "Scan": "Scannen",
    "Photos": "Fotos",
    "Review": "Prüfen",
    "Genres": "Genres",
    "Settings": "Einstellungen",
    "Main": "Hauptmenü",
    "More": "Mehr",
    "Save": "Speichern",
    "Cancel": "Abbrechen",
    "Delete": "Löschen",
    "Edit": "Bearbeiten",
    "Search": "Suchen",
    "Import": "Importieren",
    "Upload": "Hochladen",
    "Open": "Offen",
    "All": "Alle",
    "Default": "Standard",
    "Previous": "Zurück",
    "Next": "Weiter",
    "Page {p} of {n}": "Seite {p} von {n}",
    "Nothing here.": "Hier ist nichts.",

    # Login and password
    "Log in": "Anmelden",
    "Log out": "Abmelden",
    "Username": "Benutzername",
    "Password": "Passwort",
    "Wrong username or password.": "Benutzername oder Passwort falsch.",
    "Change password": "Passwort ändern",
    "Current password": "Aktuelles Passwort",
    "New password": "Neues Passwort",
    "Repeat new password": "Neues Passwort wiederholen",
    "The current password is wrong.": "Das aktuelle Passwort ist falsch.",
    "The new password must have at least 8 characters.": "Das neue Passwort muss mindestens 8 Zeichen haben.",
    "The new passwords do not match.": "Die neuen Passwörter stimmen nicht überein.",
    "Password changed.": "Passwort geändert.",

    # Catalog
    "Search title, author, publisher, ISBN…": "Titel, Autor, Verlag, ISBN suchen…",
    "Filters & sorting": "Filter & Sortierung",
    "Genre": "Genre",
    "All genres": "Alle Genres",
    "All ages": "Alle Altersstufen",
    "Reading age": "Lesealter",
    "Language": "Sprache",
    "Format": "Format",
    "Year from": "Jahr von",
    "Year to": "Jahr bis",
    "Sort by": "Sortieren nach",
    "Relevance": "Relevanz",
    "Title": "Titel",
    "Author": "Autor",
    "Year": "Jahr",
    "Recently added": "Zuletzt hinzugefügt",
    "View": "Ansicht",
    "Covers": "Cover",
    "Table": "Tabelle",
    "Reset filters": "Filter zurücksetzen",
    "{n} books": "{n} Bücher",
    "No books match your search.": "Keine Bücher passen zur Suche.",
    "Your bookshelf is empty.": "Dein Bücherregal ist noch leer.",
    "Scan a barcode": "Barcode scannen",
    "Add manually": "Manuell hinzufügen",
    "details pending": "Details ausstehend",
    "hardcover": "Gebunden",
    "paperback": "Taschenbuch",
    "ebook": "E-Book",
    "audiobook": "Hörbuch",
    "other": "Sonstiges",

    # Book detail and form
    "Details for this ISBN could not be fetched yet. The app keeps trying in the background.":
        "Die Details zu dieser ISBN konnten noch nicht abgerufen werden. Die App versucht es im Hintergrund weiter.",
    "from {n} years": "ab {n} Jahren",
    "Publisher": "Verlag",
    "Edition": "Auflage",
    "Pages": "Seiten",
    "Copies": "Exemplare",
    "Added": "Hinzugefügt",
    "Description": "Beschreibung",
    "Notes": "Notizen",
    "Delete this book?": "Dieses Buch löschen?",
    "Edit book": "Buch bearbeiten",
    "Add book": "Buch hinzufügen",
    "Details from: {s}": "Details von: {s}",
    "Save ISBN only, fetch details later": "Nur ISBN speichern, Details später abrufen",
    "This book may already be on your shelf": "Dieses Buch steht vielleicht schon im Regal",
    "{n} copies": "{n} Exemplare",
    "Save it anyway as a separate entry, or edit the existing entry to increase its copy count.":
        "Trotzdem als eigenen Eintrag speichern, oder den vorhandenen Eintrag bearbeiten und die Anzahl der Exemplare erhöhen.",
    "Remove cover": "Cover entfernen",
    "Cover photo": "Coverfoto",
    "Subtitle": "Untertitel",
    "Authors": "Autor:innen",
    "+ Another author": "+ Weitere Person",
    "Exact minimum age": "Genaues Mindestalter",
    "e.g. 10": "z. B. 10",
    "Filter genres…": "Genres filtern…",
    "Save anyway": "Trotzdem speichern",
    "Saved “{title}”.": "„{title}“ gespeichert.",
    "Deleted “{title}”.": "„{title}“ gelöscht.",
    "Title is required.": "Der Titel fehlt.",
    "The ISBN is not valid (checksum mismatch).": "Die ISBN ist ungültig (Prüfziffer stimmt nicht).",
    "(suggested from the book's subjects; please check)": "(aus den Schlagworten vorgeschlagen; bitte prüfen)",

    # Scanning
    "Add by ISBN": "Per ISBN hinzufügen",
    "Just added": "Gerade hinzugefügt",
    "Added “{title}”.": "„{title}“ hinzugefügt.",
    "Adding the book…": "Buch wird hinzugefügt…",
    "Camera access was blocked. Use the photo button below, or allow camera access for this site.":
        "Der Kamerazugriff wurde blockiert. Nutze den Foto-Knopf unten oder erlaube der Seite den Kamerazugriff.",
    "Live scanning needs HTTPS. Use the photo button below instead.":
        "Live-Scannen braucht HTTPS. Nutze stattdessen den Foto-Knopf unten.",
    "Scan barcode": "Barcode scannen",
    "The camera could not be started. Use the photo button below instead.":
        "Die Kamera konnte nicht gestartet werden. Bitte den Foto-Knopf unten verwenden.",
    "Barcode {code} is not an ISBN. Look for the barcode starting with 978 or 979.":
        "Barcode {code} ist keine ISBN. Bitte den Barcode suchen, der mit 978 oder 979 beginnt.",
    "Reading the barcode…": "Barcode wird gelesen …",
    "Light": "Licht",
    "Stop camera": "Kamera stoppen",
    "Take a photo of the barcode": "Barcode fotografieren",
    "Or type the ISBN": "Oder ISBN eintippen",
    "Look up": "Suchen",
    "Rapid mode: after saving, come straight back here for the next book":
        "Schnellmodus: nach dem Speichern direkt zurück zum nächsten Buch",
    "Tip: no barcode? Use Photos to add books from pictures of their spines or covers.":
        "Tipp: Kein Barcode? Unter „Fotos“ kannst du Bücher über Fotos von Buchrücken oder Covern hinzufügen.",
    "“{v}” is not a valid ISBN.": "„{v}“ ist keine gültige ISBN.",
    "The book sources could not be reached. You can enter the details yourself, or save the ISBN now "
    "and let the app fetch the details later.":
        "Die Buchquellen sind nicht erreichbar. Du kannst die Details selbst eingeben oder jetzt nur die ISBN "
        "speichern; die App holt die Details später.",
    "No details found for ISBN {isbn}. Please enter them yourself.":
        "Zur ISBN {isbn} wurden keine Details gefunden. Bitte selbst eingeben.",
    "That file is not an image.": "Diese Datei ist kein Bild.",
    "No ISBN barcode found in the photo. Try again closer and in good light, or type the number.":
        "Auf dem Foto wurde kein ISBN-Barcode gefunden. Versuche es näher und bei gutem Licht oder tippe die Nummer ein.",
    "Several barcodes found; using the first one ({isbn}).": "Mehrere Barcodes gefunden; der erste wird verwendet ({isbn}).",
    "Saved ISBN {isbn}. Details will be fetched when the sources are reachable.":
        "ISBN {isbn} gespeichert. Die Details werden geholt, sobald die Quellen erreichbar sind.",

    # Photos
    "Add books from photos": "Bücher per Foto hinzufügen",
    "Take pictures of book covers, backs or whole rows of spines. They are processed in the background; "
    "the results appear in Review.":
        "Fotografiere Cover, Rückseiten oder ganze Reihen von Buchrücken. Die Fotos werden im Hintergrund "
        "verarbeitet; die Ergebnisse erscheinen unter „Prüfen“.",
    "Text recognition (Tesseract) is not installed on the server, so only barcodes can be read from photos.":
        "Die Texterkennung (Tesseract) ist auf dem Server nicht installiert; aus Fotos können nur Barcodes gelesen werden.",
    "What is on the photos?": "Was ist auf den Fotos?",
    "One book per photo (cover or back)": "Ein Buch pro Foto (Cover oder Rückseite)",
    "A row of spines on a shelf": "Eine Reihe Buchrücken im Regal",
    "Take or choose photos": "Fotos aufnehmen oder auswählen",
    "Recent uploads": "Letzte Uploads",
    "No photos uploaded yet.": "Noch keine Fotos hochgeladen.",
    "Shelf": "Regal",
    "Cover": "Cover",
    "waiting": "wartet",
    "processing…": "wird verarbeitet…",
    "failed": "fehlgeschlagen",
    "No books found.": "Keine Bücher gefunden.",
    "{n} matched": "{n} erkannt",
    "{n} unsure": "{n} unsicher",
    "{n} not found": "{n} nicht gefunden",
    "{n} added": "{n} hinzugefügt",
    "Process again": "Erneut verarbeiten",
    "Delete this photo and its open detections?": "Dieses Foto und seine offenen Erkennungen löschen?",
    "Skipped {name}: not an image.": "{name} übersprungen: kein Bild.",
    "{n} photos queued. Results appear in Review.": "{n} Fotos in der Warteschlange. Die Ergebnisse erscheinen unter „Prüfen“.",
    "Photo deleted.": "Foto gelöscht.",

    # Review
    "Review detections": "Erkennungen prüfen",
    "Add all confident matches": "Alle sicheren Treffer hinzufügen",
    "Upload photos": "Fotos hochladen",
    "Matched": "Erkannt",
    "Unsure": "Unsicher",
    "Not found": "Nicht gefunden",
    "Rejected": "Verworfen",
    "barcode": "Barcode",
    "spine": "Buchrücken",
    "cover": "Cover",
    "confidence": "Sicherheit",
    "Text read from the photo": "Aus dem Foto gelesener Text",
    "Open book": "Buch öffnen",
    "Edit & add": "Bearbeiten & hinzufügen",
    "Title and author": "Titel und Autor",
    "Search again": "Erneut suchen",
    "Enter manually": "Manuell eingeben",
    "Ask Gemini": "Gemini fragen",
    "Not a book / skip": "Kein Buch / überspringen",
    "Reopen": "Wieder öffnen",
    "Added {n} books.": "{n} Bücher hinzugefügt.",
    "{n} possible duplicates left for review.": "{n} mögliche Duplikate warten noch auf Prüfung.",
    "Gemini is not configured (no API key).": "Gemini ist nicht eingerichtet (kein API-Schlüssel).",
    "Already queued for Gemini.": "Wartet bereits auf Gemini.",
    "Queued for Gemini. Reload this page in a few seconds.": "An Gemini übergeben. Lade die Seite in ein paar Sekunden neu.",
    "The book sources could not be reached. Please try again later.":
        "Die Buchquellen sind nicht erreichbar. Bitte später erneut versuchen.",

    # Genres and age groups
    "Reading-age groups": "Lesealter-Gruppen",
    "Edit reading-age groups": "Lesealter-Gruppen bearbeiten",
    "Name (English)": "Name (Englisch)",
    "Name (German)": "Name (Deutsch)",
    "From age": "Ab Alter",
    "To age": "Bis Alter",
    "No books yet.": "Noch keine Bücher.",
    "Delete this age group?": "Diese Altersgruppe löschen?",
    "Add an age group": "Altersgruppe hinzufügen",
    "Age group saved.": "Altersgruppe gespeichert.",
    "Age group deleted.": "Altersgruppe gelöscht.",
    "Sub-genres": "Untergenres",
    "Rename or move": "Umbenennen oder verschieben",
    "Parent genre": "Übergeordnetes Genre",
    "(top level)": "(oberste Ebene)",
    "Add a sub-genre": "Untergenre hinzufügen",
    "Merge into another genre": "Mit anderem Genre zusammenführen",
    "All books and sub-genres move to the selected genre; this genre is then deleted.":
        "Alle Bücher und Untergenres wandern in das gewählte Genre; dieses Genre wird danach gelöscht.",
    "Merge genres?": "Genres zusammenführen?",
    "Merge": "Zusammenführen",
    "Delete this genre?": "Dieses Genre löschen?",
    "Delete genre": "Genre löschen",
    "Sub-genres move up one level.": "Untergenres rücken eine Ebene nach oben.",
    "Based on Wikipedia's list of writing genres. Click a genre to rename, move, merge or delete it.":
        "Basierend auf der Wikipedia-Liste literarischer Genres. Klicke auf ein Genre, um es umzubenennen, "
        "zu verschieben, zusammenzuführen oder zu löschen.",
    "Add a top-level genre": "Genre auf oberster Ebene hinzufügen",
    "Genre added.": "Genre hinzugefügt.",
    "A genre cannot be moved below itself.": "Ein Genre kann nicht unter sich selbst verschoben werden.",
    "Genre saved.": "Genre gespeichert.",
    "Cannot merge a genre into one of its own sub-genres.":
        "Ein Genre kann nicht mit einem seiner eigenen Untergenres zusammengeführt werden.",
    "Genres merged.": "Genres zusammengeführt.",
    "Genre deleted. Books keep their other genres.": "Genre gelöscht. Bücher behalten ihre anderen Genres.",

    # Settings
    "Export & import": "Export & Import",
    "Photo recognition": "Foto-Erkennung",
    "Text recognition (Tesseract)": "Texterkennung (Tesseract)",
    "available": "verfügbar",
    "not installed": "nicht installiert",
    "Add confident matches automatically (otherwise they wait in Review for one tap)":
        "Sichere Treffer automatisch hinzufügen (sonst warten sie unter „Prüfen“ auf einen Tipp)",
    "Gemini fallback": "Gemini als Rückfallebene",
    "Ask Gemini automatically about photos that local recognition could not match":
        "Gemini automatisch zu Fotos fragen, die die lokale Erkennung nicht zuordnen konnte",
    "Used today: {used} of {budget} requests (model {model}).":
        "Heute genutzt: {used} von {budget} Anfragen (Modell {model}).",
    "Not configured. Add BOOKSHELF_GEMINI_API_KEY (from Google AI Studio) to /etc/bookshelf/bookshelf.env "
    "and restart the services.":
        "Nicht eingerichtet. Trage BOOKSHELF_GEMINI_API_KEY (aus Google AI Studio) in "
        "/etc/bookshelf/bookshelf.env ein und starte die Dienste neu.",
    "Privacy: when Gemini is used, the cropped photo of that book is sent to Google. On the free tier, "
    "Google may use submitted images to improve its products.":
        "Datenschutz: Wenn Gemini genutzt wird, geht der Fotoausschnitt dieses Buchs an Google. Im kostenlosen "
        "Kontingent darf Google eingesendete Bilder zur Verbesserung seiner Produkte verwenden.",
    "Settings saved.": "Einstellungen gespeichert.",
    "{n} books in the catalog.": "{n} Bücher im Katalog.",
    "Download CSV": "CSV herunterladen",
    "Download JSON": "JSON herunterladen",
    "Import a CSV or JSON export": "CSV- oder JSON-Export importieren",
    "Skip books whose ISBN is already in the catalog": "Bücher überspringen, deren ISBN schon im Katalog ist",
    "Please choose a CSV or JSON file.": "Bitte eine CSV- oder JSON-Datei auswählen.",
    "Import failed: {e}": "Import fehlgeschlagen: {e}",
    "Imported {n} books ({s} skipped).": "{n} Bücher importiert ({s} übersprungen).",
    "Backups": "Sicherungen",
    "No database backups yet. They are created every night on the server.":
        "Noch keine Datenbanksicherungen. Sie werden jede Nacht auf dem Server erstellt.",
    "Scan photos are deleted {n} days after all their books were reviewed.":
        "Scan-Fotos werden {n} Tage nachdem alle ihre Bücher geprüft wurden gelöscht.",
    "Phone setup": "Handy einrichten",
    "For live barcode scanning, the phone must trust this server's certificate.":
        "Für das Live-Scannen muss das Handy dem Zertifikat dieses Servers vertrauen.",
    "Download certificate": "Zertifikat herunterladen",
    "iPhone: open the downloaded profile in Settings, install it, then enable it under General → About → "
    "Certificate Trust Settings. Android: Settings → Security → Install certificate → CA certificate.":
        "iPhone: Das geladene Profil in den Einstellungen installieren und unter Allgemein → Info → "
        "Zertifikatsvertrauenseinstellungen aktivieren. Android: Einstellungen → Sicherheit → Zertifikat "
        "installieren → CA-Zertifikat.",
    "To use it like an app, choose “Add to Home Screen” in the browser menu.":
        "Um es wie eine App zu nutzen, im Browsermenü „Zum Home-Bildschirm“ wählen.",
    "Combined from {n} photos": "Aus {n} Fotos zusammengeführt",
    "Separate": "Trennen",
    "The photo is a separate detection again.": "Das Foto ist wieder eine eigene Erkennung.",
    "{n} combined with earlier photos": "{n} mit früheren Fotos zusammengeführt",
    "Optional: Google's Gemini reads photos that local recognition could not match. The free tier needs only a Google account.":
        "Optional: Googles Gemini liest Fotos, die die lokale Erkennung nicht zuordnen konnte. Für die kostenlose Stufe reicht ein Google-Konto.",
    "Get a free API key": "Kostenlosen API-Schlüssel holen",
    "API key": "API-Schlüssel",
    "saved ({hint}) – leave empty to keep it": "gespeichert ({hint}) – leer lassen, um ihn zu behalten",
    "The current key comes from /etc/bookshelf/bookshelf.env. A key entered here takes precedence.":
        "Der aktuelle Schlüssel stammt aus /etc/bookshelf/bookshelf.env. Ein hier eingetragener Schlüssel hat Vorrang.",
    "Remove the saved key": "Gespeicherten Schlüssel entfernen",
    "Model": "Modell",
    "Requests per day (max.)": "Anfragen pro Tag (max.)",
    "Enter a key to switch Gemini on.": "Trage einen Schlüssel ein, um Gemini einzuschalten.",
    "The daily limit must be between {lo} and {hi}.": "Das Tageslimit muss zwischen {lo} und {hi} liegen.",
    "Google rejected the key or the model: {error}": "Google hat den Schlüssel oder das Modell abgelehnt: {error}",
    "Google could not be reached, so the key was saved without a check.":
        "Google war nicht erreichbar, daher wurde der Schlüssel ungeprüft gespeichert.",
    "local model": "lokales Modell",
    "Local model": "Lokales Modell",
    "local model is reading…": "lokales Modell liest…",
    "asking Gemini…": "frage Gemini…",
    "Ask local model": "Lokales Modell fragen",
    "The local model is not installed or not running.": "Das lokale Modell ist nicht installiert oder läuft nicht.",
    "Already queued for the local model.": "Schon für das lokale Modell eingereiht.",
    "Queued for the local model. It runs on this server's CPU and can take a few minutes.":
        "Für das lokale Modell eingereiht. Es läuft auf der CPU dieses Servers und kann einige Minuten brauchen.",
    "Local image recognition": "Lokale Bilderkennung",
    "A vision model running on this server reads photos that text recognition could not match, before Gemini is asked. Nothing leaves your network. It uses the CPU, so each photo takes a while; it runs in the background.":
        "Ein Bildmodell auf diesem Server liest Fotos, die die Texterkennung nicht zuordnen konnte, bevor Gemini gefragt wird. Nichts verlässt dein Netzwerk. Es nutzt die CPU, daher dauert jedes Foto eine Weile; es läuft im Hintergrund.",
    "Service (Ollama)": "Dienst (Ollama)",
    "running": "läuft",
    "not running": "läuft nicht",
    "Install it on the server with: BOOKSHELF_LOCAL_AI=yes bookshelf-update":
        "Auf dem Server installieren mit: BOOKSHELF_LOCAL_AI=yes bookshelf-update",
    "in use": "in Verwendung",
    "No model downloaded yet.": "Noch kein Modell heruntergeladen.",
    "downloading {model}…": "lade {model} herunter…",
    "not downloaded": "nicht heruntergeladen",
    "Ask the local model automatically about photos that text recognition could not match":
        "Lokales Modell automatisch nach Fotos fragen, die die Texterkennung nicht zuordnen konnte",
    "Switched on, but the model is not downloaded yet.": "Eingeschaltet, aber das Modell ist noch nicht heruntergeladen.",
    "Model to download": "Herunterzuladendes Modell",
    "Download model": "Modell herunterladen",
    "Other models: see ollama.com/library (vision models only).": "Weitere Modelle: siehe ollama.com/library (nur Bildmodelle).",
    "Please enter a model name like {example}.": "Bitte einen Modellnamen wie {example} eingeben.",
    "The local model service (Ollama) is not running on this server.": "Der Dienst für das lokale Modell (Ollama) läuft auf diesem Server nicht.",
    "This model is already being downloaded.": "Dieses Modell wird schon heruntergeladen.",
    "Downloading {model} in the background. This can take a while (several GB).":
        "{model} wird im Hintergrund heruntergeladen. Das kann dauern (mehrere GB).",
}
