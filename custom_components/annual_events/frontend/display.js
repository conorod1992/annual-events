// The panel is served directly by Home Assistant. No external runtime or translation service.
const labels = {
  title: ["Annual Events", "Jahrestage"],
  add: ["Add event", "Termin hinzufügen"],
  edit: ["Edit event", "Termin bearbeiten"],
  detail: ["Event details", "Termindetails"],
  save: ["Save", "Speichern"],
  cancel: ["Cancel", "Abbrechen"],
  close: ["Close", "Schließen"],
  delete: ["Delete", "Löschen"],
  refresh: ["Refresh", "Aktualisieren"],
  tools: ["Manage", "Verwalten"],
  loading: ["Loading events…", "Termine werden geladen…"],
  working: ["Saving…", "Wird gespeichert…"],
  saved: ["Saved.", "Gespeichert."],
  removed: ["Deleted.", "Gelöscht."],
  retry: ["Retry", "Erneut versuchen"],
  dismiss: ["Dismiss", "Ausblenden"],
  offline: [
    "Connection lost. The list may be out of date.",
    "Verbindung unterbrochen. Die Liste ist eventuell veraltet.",
  ],
  stale: ["Couldn’t refresh the list.", "Die Liste konnte nicht aktualisiert werden."],
  failed: [
    "The change couldn’t be confirmed. Refresh and check before trying again.",
    "Die Änderung wurde nicht bestätigt. Bitte vor dem nächsten Versuch aktualisieren und prüfen.",
  ],
  updatesFailed: [
    "Automatic updates are unavailable. Refresh to see changes.",
    "Automatische Aktualisierungen sind nicht verfügbar. Bitte aktualisieren.",
  ],
  timed: ["Home Assistant didn’t respond in time.", "Home Assistant hat nicht rechtzeitig geantwortet."],
  corrupt: [
    "Editing and reminders are paused. Check Home Assistant Repairs before restoring a backup.",
    "Bearbeitung und Erinnerungen sind pausiert. Prüfe vor dem Wiederherstellen die Reparaturen in Home Assistant.",
  ],
  readonly: ["View only", "Nur lesen"],
  overview: ["All enabled events", "Alle aktiven Termine"],
  today: ["Today", "Heute"],
  next: ["Next {n} days", "Nächste {n} Tage"],
  tomorrow: ["Tomorrow", "Morgen"],
  away: ["In {n} days", "In {n} Tagen"],
  turns: ["Turns {n}", "Wird {n}"],
  anniversaryNumber: ["{n} years", "{n} Jahre"],
  firstYear: ["1 year", "1 Jahr"],
  more: ["Show {n} more", "{n} weitere anzeigen"],
  fewer: ["Show less", "Weniger anzeigen"],
  nothing: ["No events", "Keine Termine"],
  nextDate: ["Next occurrence", "Nächster Termin"],
  collection: ["Your events", "Deine Termine"],
  shortSearch: ["Search events", "Termine suchen"],
  search: [
    "Search names, aliases, categories or notes",
    "Namen, Aliase, Kategorien oder Notizen suchen",
  ],
  searchShared: ["Search names or categories", "Namen oder Kategorien suchen"],
  noResults: ["No matching events", "Keine passenden Termine"],
  clear: ["Clear filters", "Filter zurücksetzen"],
  welcome: ["Add your first event", "Ersten Termin hinzufügen"],
  intro: [
    "Start with a name, month and day. Add a year to show ages and anniversaries.",
    "Name, Monat und Tag reichen aus. Mit dem Jahr kannst du Alter und Jubiläen anzeigen.",
  ],
  empty: ["No events to show yet.", "Noch keine Termine vorhanden."],
  filters: ["Filters", "Filter"],
  any: ["All", "Alle"],
  status: ["Status", "Status"],
  enabled: ["Enabled", "Aktiv"],
  disabled: ["Disabled", "Inaktiv"],
  important: ["Important", "Wichtig"],
  importantOnly: ["Important only", "Nur wichtige"],
  entity: ["Sensor", "Sensor"],
  sort: ["Sort by", "Sortieren nach"],
  relevance: ["Relevance", "Relevanz"],
  ascending: ["Ascending", "Aufsteigend"],
  descending: ["Descending", "Absteigend"],
  order: ["Order", "Reihenfolge"],
  previous: ["Previous", "Zurück"],
  nextPage: ["Next", "Weiter"],
  range: ["{start}–{end} of {total}", "{start}–{end} von {total}"],
  name: ["Name", "Name"],
  month: ["Month", "Monat"],
  day: ["Day", "Tag"],
  year: ["Original year", "Ursprüngliches Jahr"],
  optional: ["Optional", "Optional"],
  category: ["Category", "Kategorie"],
  categoryHint: ["Choose a category or type your own.", "Kategorie wählen oder selbst eingeben."],
  birthday: ["Birthday", "Geburtstag"],
  anniversary: ["Anniversary", "Jahrestag"],
  pet: ["Pet", "Haustier"],
  memorial: ["Memorial", "Gedenktag"],
  holiday: ["Holiday", "Feiertag"],
  work: ["Work", "Arbeit"],
  name_day: ["Name day", "Namenstag"],
  custom: ["Custom", "Eigene"],
  uncategorized: ["Uncategorized", "Ohne Kategorie"],
  icon: ["Icon", "Symbol"],
  aliases: ["Aliases", "Aliase"],
  alias: ["Alias {n}", "Alias {n}"],
  addAlias: ["Add alias", "Alias hinzufügen"],
  removeAlias: ["Remove alias {n}", "Alias {n} entfernen"],
  notes: ["Notes", "Notizen"],
  notesHint: [
    "Visible to administrators and included in backups.",
    "Für Administratoren sichtbar und in Sicherungen enthalten.",
  ],
  details: ["More details", "Weitere Angaben"],
  shared: [
    "Household members can see enabled events, dates, categories and ages. An age can reveal the original year.",
    "Mitglieder des Haushalts sehen aktive Termine, Daten, Kategorien und Alter. Das Alter kann das ursprüngliche Jahr verraten.",
  ],
  sharing: ["Visibility", "Sichtbarkeit"],
  share_with_assist: ["Share with Assist", "Mit Assist teilen"],
  assistHint: [
    "Assist can match aliases and send event details, including age, to your configured provider.",
    "Assist kann Aliase suchen und Termindaten einschließlich Alter an deinen Anbieter senden.",
  ],
  assistOff: ["The Assist API is currently unavailable.", "Die Assist-API ist derzeit nicht verfügbar."],
  expose_entity: ["Create individual sensor", "Eigenen Sensor erstellen"],
  expose_year: ["Include original year on this sensor", "Ursprüngliches Jahr am Sensor anzeigen"],
  proactive_mode: ["Reminders", "Erinnerungen"],
  default: ["Use integration defaults", "Integrationseinstellungen verwenden"],
  off: ["Off", "Aus"],
  customTime: ["Custom schedule", "Eigener Zeitplan"],
  noReminders: ["Reminders off", "Erinnerungen aus"],
  starts: [
    "Fires a Home Assistant event at {time} local time. Choose an automation to send a notification.",
    "Löst um {time} Ortszeit ein Home Assistant-Ereignis aus. Wähle zum Benachrichtigen eine Automation.",
  ],
  automation: ["Open automations", "Automationen öffnen"],
  settings: ["Integration settings", "Integrationseinstellungen"],
  proactive_advance_days: ["Days before the event", "Tage vor dem Termin"],
  proactive_day_of: ["On the day", "Am selben Tag"],
  dayHint: [
    "Enter whole days from 1 to 366, separated by commas. Leave blank for no advance notice.",
    "Ganze Tage von 1 bis 366 durch Kommas trennen. Für keine Vorankündigung leer lassen.",
  ],
  before: ["Days before: {days}", "Tage vorher: {days}"],
  id: ["Event ID", "Termin-ID"],
  copy: ["Copy event ID", "Termin-ID kopieren"],
  copied: ["Copied", "Kopiert"],
  manualCopy: [
    "ID selected. Use your device’s Copy command.",
    "ID markiert. Nutze die Kopierfunktion deines Geräts.",
  ],
  discard: ["Discard unsaved changes?", "Ungespeicherte Änderungen verwerfen?"],
  deleteConfirm: ["Delete “{name}” ({category}, {date})?", "„{name}“ ({category}, {date}) löschen?"],
  missing: [
    "This event was deleted elsewhere. Your draft is still here.",
    "Dieser Termin wurde anderswo gelöscht. Dein Entwurf ist noch verfügbar.",
  ],
  conflict: [
    "This event changed elsewhere. Review the current values before continuing.",
    "Dieser Termin wurde anderswo geändert. Prüfe die aktuellen Werte vor dem Fortfahren.",
  ],
  changed: [
    "The collection changed. Refresh and review your selection.",
    "Die Sammlung hat sich geändert. Aktualisiere sie und prüfe deine Auswahl.",
  ],
  current: ["Current", "Aktuell"],
  draft: ["Your draft", "Dein Entwurf"],
  reload: ["Load current version", "Aktuelle Version laden"],
  applyMine: ["Apply my edits", "Meine Änderungen übernehmen"],
  createCopy: ["Save as new event", "Als neuen Termin speichern"],
  yes: ["Yes", "Ja"],
  no: ["No", "Nein"],
  invalidName: ["Enter a name of 1–120 characters.", "Gib einen Namen mit 1–120 Zeichen ein."],
  invalidYear: [
    "Enter a whole year from 1 to 9999 or leave it blank.",
    "Gib ein ganzes Jahr von 1 bis 9999 ein oder lasse es leer.",
  ],
  invalidMonth: ["Choose a month.", "Wähle einen Monat."],
  invalidDay: [
    "Choose a valid date for this month and year.",
    "Wähle einen gültigen Tag für diesen Monat und dieses Jahr.",
  ],
  invalidEnd: [
    "31 December 9999 has no valid calendar end date.",
    "Der 31. Dezember 9999 hat kein gültiges Kalenderende.",
  ],
  invalidOffsets: [
    "Enter whole numbers between 1 and 366, separated by commas.",
    "Gib durch Kommas getrennte ganze Zahlen zwischen 1 und 366 ein.",
  ],
  invalidCategory: [
    "Use up to 64 letters, numbers, spaces, underscores or hyphens. Start with a letter, number or underscore.",
    "Verwende bis zu 64 Buchstaben, Zahlen, Leerzeichen, Unter- oder Bindestriche. Beginne mit Buchstabe, Zahl oder Unterstrich.",
  ],
  invalidIcon: [
    "Use an icon ID such as mdi:calendar-heart.",
    "Verwende eine Symbol-ID wie mdi:calendar-heart.",
  ],
  reminders: ["Reminder history", "Erinnerungsverlauf"],
  last: ["Last completed check", "Letzte abgeschlossene Prüfung"],
  pending: ["Pending", "Ausstehend"],
  retryPending: [
    "Reminder delivery will retry. Check Repairs.",
    "Die Zustellung wird wiederholt. Prüfe die Reparaturen.",
  ],
  truncated: [
    "Catch-up was limited to the last 31 checks.",
    "Nur die letzten 31 Prüfungen wurden nachgeholt.",
  ],
  select: ["Select events", "Termine auswählen"],
  selected: ["{n} selected", "{n} ausgewählt"],
  selectPage: ["Select this page", "Diese Seite auswählen"],
  selectEvent: ["Select {name}", "{name} auswählen"],
  update: ["Apply", "Übernehmen"],
  bulkConfirm: [
    "Apply “{change}” to {n} selected events?",
    "„{change}“ auf {n} ausgewählte Termine anwenden?",
  ],
  enable: ["Enable", "Aktivieren"],
  disable: ["Disable", "Deaktivieren"],
  mark: ["Mark important", "Als wichtig markieren"],
  unmark: ["Remove importance", "Markierung entfernen"],
  unshare: ["Stop sharing with Assist", "Nicht mehr mit Assist teilen"],
  sensorsOff: ["Hide individual sensors", "Einzelsensoren ausblenden"],
  transfer: ["Backup and restore", "Sichern und wiederherstellen"],
  download: ["Download JSON backup", "JSON-Sicherung herunterladen"],
  downloadHint: [
    "Includes all events, notes and sharing choices. Store it safely. Use a Home Assistant backup for settings and reminder history.",
    "Enthält alle Termine, Notizen und Freigaben. Sicher aufbewahren. Nutze für Einstellungen und Erinnerungsverlauf eine Home Assistant-Sicherung.",
  ],
  legacyBackup: [
    "Before importing into a new collection, check rows {rows} for names over 120 characters or 31 December 9999. Keep a full Home Assistant backup.",
    "Prüfe vor dem Import in eine neue Sammlung die Zeilen {rows} auf Namen mit über 120 Zeichen oder den 31. Dezember 9999. Bewahre eine vollständige Home Assistant-Sicherung auf.",
  ],
  file: ["Import an Annual Events backup", "Annual Events-Sicherung importieren"],
  duplicates: ["When the ID already exists", "Bei vorhandener ID"],
  skip: ["Keep existing event", "Vorhandenen Termin behalten"],
  replace: ["Replace with backup values", "Durch gesicherte Werte ersetzen"],
  preview: ["Preview import", "Import prüfen"],
  import: ["Import events", "Termine importieren"],
  previewCounts: [
    "Add {added} · Update {updated} · Skip {skipped}",
    "Hinzufügen {added} · Ändern {updated} · Überspringen {skipped}",
  ],
  previewImpact: [
    "Among changed events, {shared} will be shared with Assist and {exposed} will have a sensor. Events missing from this file will be kept.",
    "Von den geänderten Terminen werden {shared} mit Assist geteilt und {exposed} erhalten einen Sensor. Fehlende Termine bleiben erhalten.",
  ],
  invalidFile: [
    "Choose a valid Annual Events JSON export.",
    "Wähle einen gültigen Annual Events JSON-Export.",
  ],
  erase: ["Erase local events and history", "Lokale Termine und Verlauf löschen"],
  eraseHint: [
    "This permanently clears all {n} events and this integration’s reminder history. It cannot remove other Home Assistant history or backups. Type ERASE to confirm.",
    "Alle {n} Termine und der Erinnerungsverlauf dieser Integration werden dauerhaft gelöscht. Andere Home Assistant-Verläufe und Sicherungen bleiben erhalten. Zum Bestätigen ERASE eingeben.",
  ],
  erasePartial: [
    "Events erased. Reminder history could not be cleared. Check Repairs and try erasing again.",
    "Termine gelöscht. Der Erinnerungsverlauf konnte nicht gelöscht werden. Prüfe die Reparaturen und versuche es erneut.",
  ],
};

// Local dates refer to Home Assistant's calendar day, regardless of browser time zone.
export function displayFor(hass) {
  const language = hass.locale?.language || hass.language || "en";
  const variant = language.split("-")[0] === "de" ? 1 : 0;
  const t = (key, values = {}) => {
    const label = Object.hasOwn(labels, key) ? labels[key][variant] : key;
    return label.replace(/\{(\w+)\}/g, (_, field) => values[field] ?? "");
  };
  const dateFormat = hass.locale?.date_format;
  const locale = dateFormat === "system" ? navigator.language : language;
  const formatter = (year) =>
    new Intl.DateTimeFormat(locale, {
      timeZone: "UTC",
      month: "short",
      day: "numeric",
      ...(year ? { year: "numeric" } : {}),
    });
  const withYear = formatter(true),
    withoutYear = formatter(false);
  const format = (iso, year = true) => {
    if (!iso) return "—";
    const [y, m, d] = iso.split("-");
    if (dateFormat === "DMY") return [d, m, ...(year ? [y] : [])].join("/");
    if (dateFormat === "MDY") return [m, d, ...(year ? [y] : [])].join("/");
    if (dateFormat === "YMD") return [...(year ? [y] : []), m, d].join("-");
    return (year ? withYear : withoutYear).format(new Date(iso + "T12:00:00Z"));
  };
  const months = Array.from({ length: 12 }, (_, i) =>
    new Intl.DateTimeFormat(language, { month: "long" }).format(new Date(2000, i, 1))
  );
  const category = (value) => (categories.includes(value) ? t(value) : value || t("uncategorized"));
  const count = new Intl.NumberFormat(language).format;
  const countdown = (n) => (n === 0 ? t("today") : n === 1 ? t("tomorrow") : t("away", { n: count(n) }));
  const number = ({ occurrence_number: n, category: kind }) =>
    n == null
      ? ""
      : kind === "birthday"
        ? t("turns", { n: count(n) })
        : n === 1
          ? t("firstYear")
          : t("anniversaryNumber", { n: count(n) });
  return { language, t, format, months, category, countdown, count, number };
}

export const categories = [
  "birthday",
  "anniversary",
  "pet",
  "memorial",
  "holiday",
  "work",
  "name_day",
  "custom",
];
export const html = (value) =>
  String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
export const icon = (value) => `<ha-icon icon="${html(value)}" aria-hidden="true"></ha-icon>`;
export const option = (value, label, selected) =>
  `<option value="${html(value)}" ${String(value) === String(selected) ? "selected" : ""}>${html(label)}</option>`;
export const checked = (value) => (value ? "checked" : "");
export const isSame = (a, b) => JSON.stringify(a) === JSON.stringify(b);
export const categoriesToIcons = {
  birthday: "mdi:cake-variant",
  anniversary: "mdi:heart-outline",
  pet: "mdi:paw",
  memorial: "mdi:candle",
  holiday: "mdi:beach",
  work: "mdi:briefcase-outline",
  name_day: "mdi:account-outline",
};
