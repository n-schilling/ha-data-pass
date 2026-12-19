# Changelog

All notable changes to this integration are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the integration uses
[Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-19

### Added

- Sensors for the data volume of a mobile tariff from pass.telekom.de: what is left of all passes, the volume, what the calendar month used, the start and end of the period, the speed and the billing month; each booked pass in the attribute `passes`.
- A forecast with outliers capped: the usage of a usual day, the last day the volume lasts, and what the period will have used by its end.
- Problem sensors for automations: "Volume runs short" and, with the option "Expected download speed", "Download speed below expected".
- "Reached over mobile network" with the address pass.telekom.de resolved to, and repairs for no figures, a new address and a changed page.
- A dashboard card for every user, "Mobile data", with a bar, the forecast and a chart of the period.
