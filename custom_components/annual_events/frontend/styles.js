// The panel can be much narrower than the viewport when the HA sidebar is open.
export const styles = /* CSS */ `
  :host {
    display: block;
    height: 100%;
    overflow: auto;
    background: var(--primary-background-color, #f4f6f7);
    --surface: var(--card-background-color, #fff);
    --ink: var(--primary-text-color, #20272c);
    --muted: color-mix(in srgb, var(--ink) 76%, var(--surface));
    --line: color-mix(in srgb, var(--ink) 15%, var(--surface));
    --soft: color-mix(in srgb, var(--ink) 5%, var(--surface));
    --accent: #075b67;
    --accentText: color-mix(in srgb, #1298a7 46%, var(--ink));
    --tint: color-mix(in srgb, #1ab2a6 10%, var(--surface));
    color: var(--ink);
    font-family: var(--ha-font-family-body, Roboto, system-ui, sans-serif);
    font-size: var(--ha-font-size-m, 14px);
    line-height: 1.45;
    color-scheme: var(--scheme, light);
    container-type: inline-size;
  }
  *,
  *::before,
  *::after {
    box-sizing: border-box;
    min-width: 0;
  }
  [hidden],
  :empty.notice,
  :empty.field-error,
  :empty#form-error { display: none !important; }
  h1,
  h2,
  h3,
  p,
  ul,
  fieldset {
    margin: 0;
    padding: 0;
  }
  h1 {
    font-size: 1.35rem;
    font-weight: 500;
    line-height: 1.2;
  }
  h2 {
    font-size: 1.2rem;
    font-weight: 600;
    line-height: 1.3;
  }
  h3 {
    font-size: 1rem;
    font-weight: 600;
  }
  p,
  span,
  small,
  b,
  button,
  h1,
  h2,
  h3,
  summary,
  label,
  .notice,
  td,
  dd { overflow-wrap: anywhere; }
  small,
  .meta,
  .muted,
  .hint {
    color: var(--muted);
    font-size: 0.875rem;
    font-weight: 400;
  }

  /* Controls and focus */
  button,
  input,
  select,
  textarea,
  summary {
    font: inherit;
    color: inherit;
  }
  button,
  summary {
    cursor: pointer;
    min-height: 42px;
  }
  button {
    padding: 8px 14px;
    display: inline-flex;
    gap: 7px;
    align-items: center;
    justify-content: center;
    border-radius: 12px;
    border: 1px solid var(--line);
    background: var(--surface);
    font-weight: 550;
    text-decoration: none;
    line-height: 1.3;
  }
  button:hover:not(:disabled) {
    background: var(--soft);
    border-color: var(--muted);
  }
  button:disabled,
  input:disabled,
  select:disabled {
    opacity: 0.55;
    cursor: default;
  }
  button.primary {
    background: var(--accent);
    border-color: var(--accent);
    color: #fff;
  }
  button.primary:hover:not(:disabled) { background: #064851; }
  button.flat,
  .icon-button {
    border-color: transparent;
    background: transparent;
    color: inherit;
  }
  button.link {
    border: 0;
    background: transparent;
    color: var(--accentText);
    padding: 6px 0;
  }
  button.danger {
    background: #a32320;
    color: #fff;
    border-color: #a32320;
  }
  button.danger:hover:not(:disabled) { background: #791c1a; }
  button.icon-button {
    width: 44px;
    height: 44px;
    padding: 8px;
    flex-shrink: 0;
    border-radius: 50%;
  }
  button.danger-link,
  .field-error,
  #form-error,
  .warning { color: var(--danger-ink, #b12017); }
  a {
    color: var(--accentText);
    text-underline-offset: 3px;
  }
  :focus-visible {
    outline: 3px solid var(--primary-color, #0086a1);
    outline-offset: 3px;
  }
  ha-icon {
    --mdc-icon-size: 21px;
    display: inline-flex;
    width: var(--mdc-icon-size);
    height: var(--mdc-icon-size);
    flex: none;
    align-items: center;
  }
  label:not(.check) {
    display: flex;
    flex-direction: column;
    gap: 5px;
    font-weight: 500;
  }
  input:not([type="checkbox"]),
  select,
  textarea {
    width: 100%;
    min-height: 44px;
    max-width: 100%;
    border-radius: 10px;
    border: 1px solid color-mix(in srgb, var(--ink) 36%, var(--surface));
    background: var(--surface);
    color: var(--ink);
    padding: 9px 11px;
    font-size: 1rem;
    font-weight: 400;
  }
  input::placeholder,
  textarea::placeholder {
    color: var(--muted);
    opacity: 1;
  }
  input[type="checkbox"] {
    accent-color: var(--accent);
    width: 19px;
    height: 19px;
    margin: 0;
    cursor: pointer;
    flex: none;
  }
  textarea {
    resize: vertical;
    min-height: 76px;
  }
  input[aria-invalid="true"],
  select[aria-invalid="true"] {
    border: 2px solid var(--danger-ink, #b12017);
  }
  fieldset {
    border: 0;
    min-inline-size: 0;
  }
  .check {
    display: inline-flex;
    gap: 9px;
    min-height: 42px;
    align-items: center;
    cursor: pointer;
  }
  .flex,
  .toolbar,
  .section-heading,
  .row-actions,
  .dialog-head,
  .dialog-buttons,
  .search-line,
  .switches,
  .pager,
  .counts {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .flex,
  .section-heading,
  .dialog-buttons,
  .pager,
  .counts { flex-wrap: wrap; }
  .spread,
  .section-heading,
  .dialog-head,
  .pager { justify-content: space-between; }
  .grow { flex: 1; }

  /* Home Assistant shell */
  .toolbar {
    position: sticky;
    z-index: 3;
    top: 0;
    min-height: var(--header-height, 60px);
    padding: 6px 20px 6px 8px;
    background: var(--app-header-background-color, var(--surface));
    color: var(--app-header-text-color, var(--ink));
    border-bottom: 1px solid var(--line);
  }
  .toolbar .icon-button:hover:not(:disabled) {
    background: color-mix(in srgb, currentColor 10%, transparent);
  }
  ha-menu-button { flex: none; }
  main {
    max-width: 1120px;
    margin: auto;
    padding: 22px clamp(14px, 3cqw, 32px) 60px;
  }
  .notice {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 9px 14px;
    margin-bottom: 12px;
    background: var(--tint);
    border-radius: 12px;
    border: 1px solid var(--line);
  }
  .notice.warning {
    background: var(--surface);
    border-inline-start: 4px solid currentColor;
  }

  /* Global date summary */
  .overview {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px;
    margin: 10px 0 25px;
    align-items: start;
  }
  .overview-card,
  .list-box {
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: var(--ha-card-border-radius, 16px);
    box-shadow: var(--ha-card-box-shadow, 0 1px 3px #00000005);
  }
  .overview-card {
    padding: 16px 20px;
    align-self: stretch;
  }
  .overview-card:first-child {
    background: linear-gradient(120deg, var(--tint), var(--surface) 85%);
  }
  .overview-card h3 {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .badge {
    display: inline-grid;
    place-items: center;
    min-width: 24px;
    padding: 2px 7px;
    background: var(--soft);
    border-radius: 10px;
    font-size: 0.81rem;
    font-weight: 550;
    color: var(--muted);
  }
  .overview-card:first-child .badge {
    background: var(--accent);
    color: white;
  }
  .overview-row {
    display: flex;
    width: 100%;
    align-items: center;
    gap: 10px;
    justify-content: space-between;
    text-align: start;
    padding: 7px 0;
    background: none;
    border: 0;
    border-radius: 6px;
    font-weight: 500;
  }
  .overview-row .meta {
    flex-shrink: 0;
    max-width: 44%;
    text-align: end;
  }
  .overview-card .nothing {
    font-size: 0.94rem;
    color: var(--muted);
    padding: 10px 0;
  }
  .overview-card .more { min-height: 34px; }

  /* Search, filters and event rows */
  .list-box { padding: 0 20px; }
  .search-line {
    padding: 16px 0 8px;
    flex-wrap: wrap;
  }
  .search-field {
    position: relative;
    flex: 1 1 200px;
  }
  .search-field > ha-icon {
    position: absolute;
    inset-inline-start: 12px;
    top: 12px;
    color: var(--muted);
  }
  #search { padding-inline-start: 41px; }
  .filter-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(150px, 100%), 1fr));
    gap: 12px;
    align-items: end;
    padding-block: 6px 12px;
  }
  .counts {
    gap: 6px;
    padding-block: 2px 9px;
    font-size: 0.86rem;
    color: var(--muted);
    min-height: 36px;
  }
  .counts button {
    min-height: 34px;
    padding-block: 5px;
  }
  .event {
    display: grid;
    gap: 14px;
    align-items: center;
    grid-template-columns: minmax(0, 1fr) minmax(110px, 22%) auto;
    border-top: 1px solid var(--line);
    padding-block: 14px;
    scroll-margin-block: 82px;
  }
  .event-main {
    display: flex;
    gap: 12px;
    align-items: center;
  }
  .event .name-button {
    border: none;
    background: none;
    min-height: 44px;
    text-align: start;
    display: flex;
    padding: 0;
    gap: 13px;
    align-items: center;
    justify-content: flex-start;
    flex: 1;
  }
  .event .name-button:hover:not(:disabled) {
    background: none;
    text-decoration: underline;
    text-underline-offset: 3px;
  }
  .event-icon {
    display: inline-grid;
    place-items: center;
    border-radius: 14px;
    background: var(--tint);
    color: var(--accentText);
    width: 44px;
    height: 44px;
    flex: none;
  }
  .event-icon ha-icon { --mdc-icon-size: 24px; }
  .event-icon.birthday {
    background: color-mix(in srgb, #e59152 16%, var(--surface));
    color: color-mix(in srgb, #d46b2c 60%, var(--ink));
  }
  .event-icon.anniversary {
    background: color-mix(in srgb, #de7192 15%, var(--surface));
    color: color-mix(in srgb, #cf5485 60%, var(--ink));
  }
  .name,
  .date {
    font-size: 1rem;
    font-weight: 550;
    display: block;
  }
  .star {
    color: color-mix(in srgb, #b47b02 78%, var(--ink));
    margin-inline-end: 5px;
  }
  .event.is-disabled .name,
  .event.is-disabled .date { color: var(--muted); }
  .row-actions { gap: 16px; }
  .switches {
    gap: 16px;
    font-size: 0.89rem;
  }
  .pager {
    padding: 13px 0;
    border-top: 1px solid var(--line);
  }
  .empty {
    padding: 30px 12px 40px;
    text-align: center;
    border-top: 1px solid var(--line);
  }
  .empty > ha-icon {
    --mdc-icon-size: 36px;
    color: var(--accentText);
    margin-bottom: 10px;
  }
  .empty p {
    max-width: 42ch;
    margin: 5px auto 16px;
  }
  .bulk-bar {
    padding: 10px 12px;
    background: var(--tint);
    border-radius: 10px;
    margin-bottom: 12px;
  }
  .bulk-bar select { flex: 1 1 145px; }


  /* Dialogs and validation */
  dialog {
    width: min(620px, calc(100vw - 24px));
    max-width: 100%;
    margin: auto;
    padding: 0;
    max-height: calc(100dvh - 28px);
    border: 1px solid var(--line);
    border-radius: 20px;
    background: var(--surface);
    color: var(--ink);
    box-shadow: 0 12px 64px #0003;
    overflow: hidden;
  }
  dialog::backdrop { background: rgba(13, 25, 30, 0.54); }
  dialog form {
    max-height: calc(100dvh - 32px);
    display: flex;
    flex-direction: column;
  }
  .dialog-head {
    flex: none;
    padding: 10px 18px 10px 24px;
    border-bottom: 1px solid var(--line);
  }
  .dialog-body {
    overflow: auto;
    overscroll-behavior: contain;
    scroll-padding: 24px;
    padding: 18px 24px;
  }
  .dialog-body > fieldset,
  .group {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 14px;
  }
  .group + .group {
    border-top: 1px solid var(--line);
    padding-top: 16px;
    margin-top: 3px;
  }
  .date-fields {
    display: grid;
    gap: 12px;
    grid-template-columns: 1.55fr 1fr 1.15fr;
  }
  .date-fields select { padding-inline: 7px; }
  .reminder-info,
  .id-box,
  .preview,
  .conflicts {
    border-radius: 12px;
    padding: 12px 14px;
    background: var(--soft);
  }
  .id-box input {
    font-family: ui-monospace, monospace !important;
    font-size: 0.81rem !important;
  }
  .conflicts {
    background: var(--tint);
    max-height: 36dvh;
    overflow: auto;
  }
  .conflicts p {
    margin-block: 5px;
    white-space: pre-line;
  }
  .field-error {
    font-size: 0.87rem;
    font-weight: 500;
  }
  .alias-row {
    display: flex;
    gap: 6px;
    align-items: center;
    margin-top: 7px;
  }
  ha-icon-picker {
    display: block;
    width: 100%;
    position: relative;
  }
  .dialog-foot {
    flex: none;
    padding: 12px 20px;
    border-top: 1px solid var(--line);
  }
  #form-error:not(:empty) {
    font-weight: 500;
    padding-bottom: 8px;
    max-height: 19dvh;
    overflow: auto;
  }
  .dialog-buttons { justify-content: flex-end; }
  .dialog-buttons .danger-link { margin-inline-end: auto; }
  summary {
    display: flex;
    align-items: center;
    gap: 6px;
    list-style: none;
    font-weight: 550;
    user-select: none;
  }
  summary::-webkit-details-marker { display: none; }
  summary::before {
    content: "";
    width: 8px;
    height: 8px;
    flex-shrink: 0;
    border-bottom: 2px solid currentColor;
    border-right: 2px solid currentColor;
    transform: rotate(-45deg);
    margin-inline: 2px 6px;
  }
  details[open] > summary::before { transform: rotate(45deg); }
  .danger-zone summary { color: var(--danger-ink, #b12017); }
  dl {
    margin: 0;
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    gap: 8px 18px;
  }
  dd {
    margin: 0;
    font-weight: 550;
  }
  #alias-list:empty { display: none; }
  .sr-only {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }

  /* Responsive layouts within the sidebar shell */
  @container (max-width:820px) {
    .row-actions { gap: 6px; }
    .switches { gap: 9px; }
    .event { gap: 8px; }
    .event-icon {
      width: 37px;
      height: 37px;
    }
    .event .name-button { gap: 9px; }
    .list-box { padding: 0 14px; }
    .overview-card { padding: 14px; }
  }
  @container (max-width:700px) {
    .event { grid-template-columns: 1fr auto; }
    .datebox {
      text-align: end;
      max-width: 138px;
    }
    .row-actions {
      grid-column: 1/-1;
      justify-content: space-between;
    }
    .summary-only {
      grid-template-columns: minmax(0, 1fr) auto 44px;
    }
    .summary-only .row-actions { grid-column: auto; }
    .overview-row span:first-child {
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }
    .switches { gap: 18px; }
    .event { padding-block: 11px 6px; }
    #manage .caption { display: none; }
    .overview { gap: 10px; }
    .overview-row {
      display: grid;
      gap: 3px;
      grid-template-columns: minmax(0, 1fr);
    }
    .overview-row .meta {
      max-width: none;
      text-align: start;
    }
    .overview-card h3 {
      font-size: 0.94rem;
      flex-wrap: wrap;
    }
    .overview-card { padding: 12px; }
    .toolbar {
      padding-inline: 4px 10px;
      gap: 4px;
    }
    main { padding-block-start: 13px; }
    .search-line { gap: 7px; }
  }
  @container (max-width:520px) {
    h1 { font-size: 1.14rem; }
    .toolbar button { padding-inline: 9px; }
    #add .caption,
    #filters .caption { display: none; }
    #add,
    #filters,
    #manage {
      width: 42px;
      padding: 9px;
      flex-shrink: 0;
    }
    .overview { margin-bottom: 17px; }
    .list-box { padding: 0 11px; }
    .search-line { padding-top: 11px; }
    .search-field { flex-basis: 125px; }
    .event-icon { display: none; }
    .switches {
      gap: 12px;
      flex-wrap: wrap;
    }
    .event-main { gap: 6px; }
    .event .name { font-size: 0.97rem; }
    .row-actions { gap: 4px; }
    .edit { padding: 7px 10px; }
    .meta,
    .hint { font-size: 0.82rem; }
    .datebox { max-width: 110px; }
    .datebox .date { font-size: 0.91rem; }
    .overview-card .meta { font-size: 0.8rem; }
    .overview-card h3 { gap: 4px; }
    .overview-card { padding: 10px; }
    .counts { gap: 4px; }
    .counts .flat { padding-inline: 6px; }
    .pager { gap: 6px; }
    .pager button { padding: 8px; }
    .notice {
      gap: 5px;
      padding: 8px;
    }
  }
  @container (max-width:355px) {
    .toolbar h1 { font-size: 1rem; }
    .toolbar .icon-button,
    #manage,
    #add {
      width: 36px;
      height: 40px;
      padding: 6px;
    }
    .toolbar { gap: 2px; }
    .overview { gap: 6px; }
    main { padding-inline: 9px; }
    .row-actions { flex-wrap: wrap; }
    .overview-card h3 { display: block; }
    .badge { margin-inline-start: 4px; }
  }
  @media (max-width: 520px), (max-height: 480px) {
    dialog {
      width: 100vw;
      border-radius: 14px;
      max-height: 100dvh;
    }
    dialog form { max-height: calc(100dvh - 2px); }
    .dialog-head { padding: 5px 10px 5px 15px; }
    .dialog-body { padding: 14px; }
    .dialog-foot {
      padding: 10px 12px calc(10px + env(safe-area-inset-bottom));
    }
    .date-fields {
      grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr);
    }
    .date-fields label:last-child { grid-column: 1/-1; }
    .dialog-buttons { gap: 6px; }
    .dialog-buttons button { padding-inline: 10px; }
    .dialog-foot .danger-link { padding-inline: 3px; }
  }
  @media (forced-colors: active) {
    button { border: 1px solid ButtonText; }
  }
`;
