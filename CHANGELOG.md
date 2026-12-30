# Changelog

All notable changes to this integration are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the integration uses
[Semantic Versioning](https://semver.org/).

## [1.4.4] - 2026-12-30

### Changed

- The example automations in the README clear their notifications once its reason is over, stay while the entity is unavailable, and are made up for at the start of Home Assistant.

## [1.4.3] - 2026-12-26

### Fixed

- After a fetch that could not reach the page, the next one comes after two minutes instead of a whole interval, up to three times in a row. A line that was down for a moment no longer leaves the sensors unavailable for an hour.
- A page that names no period for one fetch no longer counts as a new period: *Changes* does not fire, and *Used last period* and the days noted for the forecast stay right.

## [1.4.2] - 2026-12-21

### Fixed

- The description of the option *Forecast worked out* names every value it governs (*Usage per day*, *Lasts until*, *Expected by period end*) and that the volume used up counts at once, too.

## [1.4.1] - 2026-12-21

### Fixed

- *Page updated* stayed unknown: the page puts a tooltip between "Letzte Aktualisierung" and the date.

## [1.4.0] - 2026-12-21

### Added

- *Budget per day*: what each day may use from now on so the volume lasts the period. While the volume does not last, the card adds it to the forecast's warning (option `show_budget`).
- *Page updated*: when the page last counted, so the age of the figures shows. The card can show it in its large size (option `show_updated`, off by default).
- *Changes*, an event entity: fires for a new period, a pass booked or ended and the volume used up, also for a change while Home Assistant was off.
- *Throttled*: on while mobile internet is slow, without an option. The card says "Throttled".
- *Used last period*: what the period before used, for comparing periods.

## [1.3.1] - 2026-12-21

### Changed

- The card marks the forecast as running short exactly while *Volume runs short* is on, so the card and the sensor always agree.
- The card draws again only when one of its own entities, the language or the day changes, no longer with every state change in Home Assistant.
- The usage noted for the forecast is written to disk only when it changed.

## [1.3.0] - 2026-12-20

### Added

- Option *Forecast worked out*: every hour (default), twice a day or once a day. In between the forecast stays as it was.

### Fixed

- *Lasts until* no longer jumps back and forth by a day between the page's updates. A new estimate moves the moment the volume runs out only when it is more than 12 hours off; a new period, volume added or the volume used up count at once. The forecast shown survives a restart.

## [1.2.0] - 2026-12-20

### Added

- Diagnostic sensors *Access* (over the mobile network or SMS login) and *Login valid until* (with an SMS login, a timestamp for automations). Both read the entry, so they stay available while the page does not take the login.

### Fixed

- Diagnostics no longer name whether the mobile network was reached, nor addresses, with an SMS login: there they mean nothing.

## [1.1.0] - 2026-12-20

### Added

- A second way to the page: with an SMS login over any line. Send "login" to 7277 and paste the link of the answer; Data Pass opens it and keeps the login for a year, so no route over the mobile network is needed. Setting up asks for the way; **Reconfigure** changes it, and the sensors stay.
- Reauthentication when the page no longer takes the login, and a repair 30 days before it ends.

### Changed

- *Reached over mobile network* exists only for the way over the mobile network.

## [1.0.0] - 2026-12-19

### Added

- Sensors for the data volume of a mobile tariff from pass.telekom.de: what is left of all passes, the volume, what the calendar month used, the start and end of the period, the speed and the billing month; each booked pass in the attribute `passes`.
- A forecast with outliers capped: the usage of a usual day, the last day the volume lasts, and what the period will have used by its end.
- Problem sensors for automations: "Volume runs short" and, with the option "Expected download speed", "Download speed below expected".
- "Reached over mobile network" with the address pass.telekom.de resolved to, and repairs for no figures, a new address and a changed page.
- A dashboard card for every user, "Mobile data", with a bar, the forecast and a chart of the period.
