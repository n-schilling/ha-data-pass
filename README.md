# Data Pass

[![Marketplace: default](https://img.shields.io/badge/Marketplace-default-41BDF5.svg)](#installation)
[![Release](https://img.shields.io/github/v/release/n-schilling/ha-data-pass)](https://github.com/n-schilling/ha-data-pass/releases/latest)

Data Pass reads the data volume of a mobile tariff from [pass.telekom.de](https://pass.telekom.de), the page that SIM cards in the Telekom network get their figures from: what is left, the volume of the tariff and its booked passes, what the calendar month used, when the period started and ends, the speed and the billing month. On top it estimates how long the volume lasts, and says when it will not last the period or the page names a lower speed than the tariff should have. Home Assistant gets all of it as sensors; your automations decide what follows.

What it is for, for example:

- a warning before the volume runs out, for a phone and a mobile router that share one tariff;
- the figure another integration needs, such as the mobile backup line of a router that counts its own usage only;
- a card on the family dashboard that says how much is left and when new data comes.

## Screenshots

The pictures show made-up data. The dashboard card for every user (more of it under [Card](#card)):

<img src="docs/screenshots/card.png" alt="The card in one row, three rows, six rows, without rows and half as wide: 31.93 GB of 52 GB left, new data in 9 days, two booked passes" width="500">

## Design

### Overview

```mermaid
flowchart LR
    page["pass.telekom.de<br/>over the SIM card's mobile network,<br/>or any line with an SMS login"] -- "IPv4, every hour" --> coordinator
    subgraph integration["Data Pass"]
        coordinator["Fetch and read<br/>/home and /datennutzung"]
        repairs["Repairs<br/>no figures, new address,<br/>page changed, login ends"]
        coordinator --> repairs
    end
    coordinator --> forecast["Forecast<br/>usage per day, lasts until,<br/>by period end"]
    coordinator --> entities["Sensors<br/>remaining, total, used,<br/>period, speed, month, page updated,<br/>budget per day, used last period,<br/>volume runs short, throttled,<br/>speed below expected,<br/>reached over mobile network,<br/>access, login valid until"]
    coordinator --> changes["Changes (event)<br/>new period, pass booked or ended,<br/>volume used up"]
    forecast --> entities
    changes --> automations
    entities --> automations["Your automations"]
    entities --> card["Dashboard card"]
```

### Where the figures come from

pass.telekom.de shows figures to a request that comes over the mobile network of the SIM card; over any other line it shows a notice instead, unless the request carries an [SMS login](#sms-login). Data Pass reaches the page one of two ways, chosen when it is set up and changed with **Reconfigure**: over the mobile network, or with an SMS login over any line. Both read the same pages the same way.

Over the mobile network, Home Assistant has to reach the page over that SIM card: on a mobile router as its only line, or through a route in the router of the home that sends the name `pass.telekom.de` over the mobile line. Such routes match the IPv4 addresses the name resolves to, so Data Pass fetches over IPv4 only; a request over IPv6 would take the other line. A route for the page's address works too, as long as the page keeps that address. The page says it uses no data volume.

Every fetch notes the IPv4 address pass.telekom.de resolves to and whether the page answered over the mobile network (the data page) or with its notice for other lines. *Reached over mobile network* shows both, also while the figures are unavailable, so an automation can react to a lost route. Data Pass keeps the address of the last fetch with figures; when the page later answers without figures from another address, the repair says that the address changed.

### SMS login

An SMS with the text `login` to 7277 (free of charge) from the phone with the SIM card answers with a link that works only once. Data Pass opens the link itself: the page answers with a cookie that holds a token for a year (a JWT; the expiry is in it). The token is bound to the headers of the request that opened the link, the browser name and the language; with other headers the page sends the request to an error page and deletes the cookie. Data Pass therefore keeps the token and those headers in the entry and sends both with every fetch, to `datapass.de`, the name the cookie is set for. A link opened in a browser gives a login for that browser, not for Home Assistant.

With a login the pages answer directly. A redirect (to the notice or to the error page), or the notice instead of figures, means the page no longer takes the login: revoked under *Browser-Login* in the page's settings, or expired. Home Assistant then starts the reauthentication, which shows as a repair and asks for the link of a new SMS. From 30 days before the login ends, a repair names the date, so it can be renewed in time. *Access* says which way the entry takes, and *Login valid until* when the login ends, for an automation of your own; both read the entry, so they stay available while the page does not take the login. *Reached over mobile network* and the repairs about addresses are for the way over the mobile network only; with a login the sensor is not there.

The token stays in the entry; diagnostics and the log never name it.

The page has no interface for programs. Data Pass reads its HTML: the start page (`/home`) for the passes, the period, the speed and the billing month, the usage page (`/datennutzung`) for what the current calendar month used in all.

### Fetching

```mermaid
stateDiagram-v2
    [*] --> Figures: setup, test fetch
    Figures --> Figures: every interval, states written again
    Figures --> Unavailable: no figures, page changed, not reachable
    Unavailable --> Figures: the next fetch reads figures
    Unavailable --> Unavailable: not reachable, again after 2 minutes, up to 3 times
    Unavailable --> Repair: no figures or page changed twice in a row
    Repair --> Figures: the next fetch reads figures, the repair goes
```

One fetch reads both pages, every hour by default (option, 15 minutes to 24 hours). Every successful fetch writes the states again, also when nothing changed, so `last_reported` of each sensor says how fresh the figures are. A failed fetch makes every sensor unavailable. When the page could not be reached, the next fetch comes after two minutes, up to three times in a row, then at the interval again. When the page answers without figures, or as its data page without the figures where they were, twice in a row, a repair says so; it goes by itself once the figures are back. Without figures it names the address the request reached, or that the address changed since the last fetch with figures. A page that cannot be reached at all is no repair: the sensors being unavailable say that already.

### Passes

The tariff's own volume is the first pass on the page; a booked pass (such as 2 GB for three days) comes as another one. *Remaining* and *Total* count every pass with a volume, because what is left of all of them decides when it gets slow. A pass without a volume (a day of unlimited data) is listed but not counted. The period is the tariff's. Each pass is in the attribute `passes` of *Remaining*.

### Forecast

*Usage per day* and *Lasts until* are an estimate, not a plain projection of the period so far. After every fetch Data Pass notes what the period has used up to then (*Total* − *Remaining*), the last value of each day, in Home Assistant's storage (35 days). The usage of a finished day is the difference to the day before within the same period; a gap of up to a week is spread over its days, and a drop (a pass that ended, a correction of the page) counts as nothing used.

- **Outliers are capped:** a day further than three spreads from the median of the last 28 days (the spread is the median absolute deviation scaled to a standard deviation, at least a quarter of the median and at least 0.05 GB) counts as if it were at that limit. One day with a large download, or one away from home, moves the estimate a little rather than a lot.
- **Recent days weigh more:** each day counts half as much as the day a week after it, so a change of habit shows within days.
- **Few days lean on the period:** with fewer than seven days of their own the estimate is mixed with the average of the period so far, one seventh more of its own for each day. Right after installing there is a value at once, and it does not jump.

*Lasts until* is the last day *Remaining* lasts all day at that rate, a date in Home Assistant's time zone: running out at 17:47 on the 20th, it lasts until the 19th. The forecast is worked out anew once per hour, half day or day (option *Forecast worked out*, by default every hour) and in between stays as it was. A new estimate moves the moment the volume runs out only when it is more than 12 hours off the one shown: the page counts late and in lumps, so between its updates time goes on while *Remaining* stays, and without that margin a moment near midnight would make the date jump back and forth. A new period, volume added or the volume used up count at once. The forecast shown, and when it was worked out, survive a restart. It is unknown when nothing is used or nothing is left. *Expected by period end* is what the period has used so far plus that rate for the days up to its end: set beside *Total*, it shows whether a smaller tariff would do. It is what the period would need, so it can be more than the volume. *Volume runs short* draws the conclusion for automations: on when the volume runs out before the period ends at that rate (or is used up already), with the attribute `shortfall`, the GB the period would need beyond the volume. The page counts with a delay of its own, which the days even out. Today is not counted until it is over.

### Budget, throttling and changes

*Budget per day* is what each day may use from now on so that *Remaining* lasts until the period ends: what is left over the days left, the rest of today counted as a whole day, so on the last day it is all that is left. It is worked out with every fetch and unknown once the period is over.

*Throttled* is on while mobile internet is slow: the volume is used up, or the page names a speed below 1 Mbit/s (a throttled tariff shows 64 kbit/s, for example). Unlike *Download speed below expected* it needs no option.

*Page updated* is the time the page names for its last count ("Letzte Aktualisierung"), in the page's time zone. It shows how old the figures are; `last_reported` only shows when Home Assistant last fetched them.

*Changes* is an event entity that fires once for each change a fetch finds against the last fetch with figures: `new_period` (with `start` and `end`), `pass_added` and `pass_ended` (with `name` and `total` in GB) and `used_up`. A new period is one change: the passes of the old period end with it. A fetch whose page names no period is not compared. What the last fetch read is kept in storage, so a change while Home Assistant was off fires with the first fetch after it. The tariff's own volume is no pass here; a new one comes with the new period.

*Used last period* is what the period before used, as the last fetch in it read it, with the attributes `start` and `end`. The page counts late, so the last hours of a period can be missing. Until Data Pass has seen a new period, it takes the value from the days noted for the forecast, when they reach back into the period before.

### Card

The integration brings a dashboard card, "Mobile data" in the card picker (`custom:data-pass-card`). It is for every user: it reads entities only, changes nothing and shows nothing that only administrators should see. It says what is left of how much and when new data comes; when less than a tenth is left it says "Almost used up", while *Throttled* is on "Throttled", when nothing is left that mobile internet is slow until the new period, and while the figures are unavailable that there is no current figure. It finds the integration's entities by itself, so it needs no entity option and renamed entities change nothing, and it speaks the user's language, English or German.

<img src="docs/screenshots/card-low.png" alt="The card in every size with 2.11 GB of 52 GB left, marked Almost used up" width="500">

The card is as high as what it shows. Given fewer rows in a sections view, it shows what fits, in this order: what is left (small: one line with the days left), the bar, when new data comes and the forecast (medium), the chart, the booked passes, the calendar month, the speed and when the page counted (large). `size` sets a size instead: `small`, `medium` or `large`.

Every part can be switched on or off, in the card's editor or in YAML:

| Option | Default | Meaning |
|---|---|---|
| `title` | "Mobile data" ("Mobile Daten" in German) | the heading |
| `size` | `auto` | `auto`, `small`, `medium` or `large` |
| `show_bar` | on | a bar of what is left |
| `show_period` | on | when new data comes |
| `show_forecast` | on | the usage of a usual day and whether it lasts: until when, marked, while *Volume runs short* is on; otherwise about how much of the volume the period will have used by its end |
| `show_budget` | on | while the volume does not last: added to the forecast's warning, what a day may use so it lasts (*Budget per day*) |
| `show_chart` | on | the period as a chart: the volume as a red line, what was used so far as a solid line and what the forecast expects up to the period's end as a dashed one, marked where it reaches the volume |
| `show_passes` | on | each booked pass beside the tariff's volume |
| `show_month` | off | what the calendar month used (not the period: needs explaining) |
| `show_speed` | off | the speed the page names |
| `show_updated` | off | when the page last counted (*Page updated*) |

## Examples

Every message goes by itself once its reason is gone. While the figures are unavailable it stays, because nobody knows then.

A warning when less than a tenth is left:

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.data_pass_remaining
    value_template: "{{ state.state | float / states('sensor.data_pass_total') | float * 100 }}"
    below: 10
  - trigger: numeric_state
    entity_id: sensor.data_pass_remaining
    value_template: "{{ state.state | float / states('sensor.data_pass_total') | float * 100 }}"
    above: 10
  - trigger: homeassistant
    event: start
conditions: "{{ has_value('sensor.data_pass_remaining') and has_value('sensor.data_pass_total') }}"
actions:
  - choose:
      - conditions:
          - condition: numeric_state
            entity_id: sensor.data_pass_remaining
            value_template: "{{ state.state | float / states('sensor.data_pass_total') | float * 100 }}"
            below: 10
        sequence:
          - action: persistent_notification.create
            data:
              notification_id: data_pass_almost_used_up
              title: Mobile data
              message: "Only {{ states('sensor.data_pass_remaining') }} GB left."
    default:
      - action: persistent_notification.dismiss
        data:
          notification_id: data_pass_almost_used_up
```

A reminder the day before new data comes:

```yaml
triggers:
  - trigger: time
    at:
      entity_id: sensor.data_pass_period_end
      offset: "-24:00:00"
  - trigger: time
    at: sensor.data_pass_period_end
  - trigger: homeassistant
    event: start
conditions: "{{ has_value('sensor.data_pass_period_end') }}"
actions:
  - variables:
      hours_left: "{{ (as_timestamp(states('sensor.data_pass_period_end')) - as_timestamp(now())) / 3600 }}"
  - choose:
      - conditions: "{{ 0 < hours_left <= 24 }}"
        sequence:
          - action: persistent_notification.create
            data:
              notification_id: data_pass_new_data
              title: Mobile data
              message: New mobile data within a day.
    default:
      - action: persistent_notification.dismiss
        data:
          notification_id: data_pass_new_data
```

A notice when the volume will not last the period:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.data_pass_volume_runs_short
    to:
      - "on"
      - "off"
  - trigger: homeassistant
    event: start
actions:
  - choose:
      - conditions:
          - condition: state
            entity_id: binary_sensor.data_pass_volume_runs_short
            state: "on"
        sequence:
          - action: persistent_notification.create
            data:
              notification_id: data_pass_runs_short
              title: Mobile data
              message: >-
                {% set last = state_attr('binary_sensor.data_pass_volume_runs_short', 'lasts_until') %}
                {{ 'At the current usage the volume lasts until ' ~ (last | as_datetime).strftime('%d.%m.')
                   if last else 'The volume is used up' }}.
      - conditions:
          - condition: state
            entity_id: binary_sensor.data_pass_volume_runs_short
            state: "off"
        sequence:
          - action: persistent_notification.dismiss
            data:
              notification_id: data_pass_runs_short
```

A notice when the page names a lower speed than the tariff should have (option *Expected download speed*):

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.data_pass_download_speed_below_expected
    to:
      - "on"
      - "off"
  - trigger: homeassistant
    event: start
actions:
  - choose:
      - conditions:
          - condition: state
            entity_id: binary_sensor.data_pass_download_speed_below_expected
            state: "on"
        sequence:
          - action: persistent_notification.create
            data:
              notification_id: data_pass_slow
              title: Mobile data
              message: >-
                The page names {{ state_attr('binary_sensor.data_pass_download_speed_below_expected', 'speed') }} Mbit/s,
                expected are {{ state_attr('binary_sensor.data_pass_download_speed_below_expected', 'expected') }} Mbit/s.
      - conditions:
          - condition: state
            entity_id: binary_sensor.data_pass_download_speed_below_expected
            state: "off"
        sequence:
          - action: persistent_notification.dismiss
            data:
              notification_id: data_pass_slow
```

A message for every booked pass, and when a new period starts:

```yaml
triggers:
  - trigger: state
    entity_id: event.data_pass_changes
    not_from: unavailable
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.event_type in ['pass_added', 'new_period'] }}"
actions:
  - action: persistent_notification.create
    data:
      # Nothing to wait for: the next message replaces this one
      notification_id: data_pass_changes
      title: Mobile data
      message: >-
        {% if trigger.to_state.attributes.event_type == 'pass_added' %}
          Pass booked: {{ trigger.to_state.attributes.name }}.
        {% else %}
          New period: {{ states('sensor.data_pass_remaining') }} GB.
        {% endif %}
```

A notice while mobile internet is throttled:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.data_pass_throttled
    to:
      - "on"
      - "off"
  - trigger: homeassistant
    event: start
actions:
  - choose:
      - conditions:
          - condition: state
            entity_id: binary_sensor.data_pass_throttled
            state: "on"
        sequence:
          - action: persistent_notification.create
            data:
              notification_id: data_pass_throttled
              title: Mobile data
              message: >-
                Mobile internet is throttled:
                {{ state_attr('binary_sensor.data_pass_throttled', 'speed') }} Mbit/s.
      - conditions:
          - condition: state
            entity_id: binary_sensor.data_pass_throttled
            state: "off"
        sequence:
          - action: persistent_notification.dismiss
            data:
              notification_id: data_pass_throttled
```

A reminder a week before the SMS login ends (the repair comes 30 days before):

```yaml
triggers:
  - trigger: time
    at:
      entity_id: sensor.data_pass_login_valid_until
      offset: "-168:00:00"
  # A new login
  - trigger: state
    entity_id: sensor.data_pass_login_valid_until
  - trigger: homeassistant
    event: start
conditions: "{{ has_value('sensor.data_pass_login_valid_until') }}"
actions:
  - variables:
      hours_left: "{{ (as_timestamp(states('sensor.data_pass_login_valid_until')) - as_timestamp(now())) / 3600 }}"
  - choose:
      - conditions: "{{ hours_left <= 168 }}"
        sequence:
          - action: persistent_notification.create
            data:
              notification_id: data_pass_login_ends
              title: Mobile data
              message: >-
                The SMS login of Data Pass ends soon. Send "login" to 7277 and
                paste the link under Data Pass > Reconfigure.
    default:
      - action: persistent_notification.dismiss
        data:
          notification_id: data_pass_login_ends
```

## Known limitations

- Only SIM cards whose figures pass.telekom.de shows, and only while Home Assistant's request goes over that SIM card's mobile network, or with an SMS login.
- An SMS login lasts a year and has to be renewed by a new SMS; the page may also end it earlier (revoked, or changed on the page's side).
- The page counts with a delay of its own (it names the time of its last update), so the figures can be some hours behind.
- *Used this month* is the calendar month, as the usage page counts it; the tariff's period may start on another day. What the period used is *Total* − *Remaining*.
- The figures are read from the page's HTML; when the page changes, Data Pass needs an update (the repair says so).
- *Throttled* goes by the speed the page names and by the volume left; a throttled line whose page still names its full speed is not seen.
- *Changes* compares one fetch with the one before: a pass booked and ended between two fetches does not show.

## Troubleshooting

- **Repair "Data Pass gets no figures"**: the request does not go over the SIM card. Check the mobile router and the route for `pass.telekom.de`; a route for the name must cover IPv4, a route for the address must cover the address the repair names. Open https://pass.telekom.de from a device on that line to see whether the page shows figures there.
- **Repair "pass.telekom.de has a new address"**: the page answers without figures from another address than before. A route by address has to follow the new one; a route for the name does not.
- **Some routers stop applying a route for a name after the main line reconnects** (seen on a UniFi gateway): *Reached over mobile network* turns off although the route is set. Switching the route off and on again, or a route for the address instead, helps.
- **Reauthentication "Renew the SMS login"**: the page no longer takes the login. Send a new SMS with `login` to 7277 and paste the link of the answer into the repair, without opening it on the phone. A link works only once: one opened before gives the error that the link gave no login.
- **Repair "The SMS login of Data Pass ends soon"**: renew it the same way through **Settings → Devices & services → Data Pass → ⋮ → Reconfigure → With an SMS login**.
- **Repair "Data Pass cannot read pass.telekom.de"**: the page changed. Please open an issue.
- **Sensors unavailable without a repair**: the page could not be reached; Data Pass tries again after two minutes, up to three times, then at the interval. The debug log (`custom_components.data_pass`) names the error.

## Interface

Automations, dashboards and scripts build on what this section lists. It changes only with a new major version: a minor version may add entities and attributes, but renames, removals and changed meanings wait for the next major version and are listed in the changelog. `tests/test_contract.py` pins all of it.

### Entities

On one service device "Data Pass". The entity IDs are those of an English installation; Home Assistant names them in its language when the entry is added.

| Entity | Translation key | Meaning |
|---|---|---|
| `sensor.data_pass_remaining` | `remaining` | what is left of all passes with a volume, GB (`data_size`); attribute `passes` |
| `sensor.data_pass_total` | `total` | the volume of all passes with a volume, GB |
| `sensor.data_pass_used_this_month` | `used_month` | what the calendar month used in all, GB |
| `sensor.data_pass_period_start` | `period_start` | start of the tariff's period (`timestamp`) |
| `sensor.data_pass_period_end` | `period_end` | end of the tariff's period (`timestamp`) |
| `sensor.data_pass_download_speed` | `download_speed` | the speed as the page writes it |
| `sensor.data_pass_billing_month` | `billing_month` | the billing month as the page writes it |
| `sensor.data_pass_usage_per_day` | `daily_usage` | the usage of a usual day, GB/d, outliers capped (see Forecast); attribute `days`: the days of its own it counts; unknown before the period has run a day |
| `sensor.data_pass_expected_by_period_end` | `period_usage` | what the period will have used by its end at that rate, GB; can be more than *Total*; attribute `usage_by_day`: what the period had used at the end of each day noted (`date`, `used`), for the card's chart and not recorded |
| `sensor.data_pass_lasts_until` | `runs_out` | the last day *Remaining* lasts all day at that rate (`date`); unknown when nothing is used or nothing is left |
| `sensor.data_pass_access` | `access` | the way to the page: `route` (over the mobile network) or `sms` (SMS login) (`enum`, diagnostic); available also while the page does not answer |
| `sensor.data_pass_login_valid_until` | `login_expires` | with an SMS login only: when it ends, as the token names it (`timestamp`, diagnostic); unknown when the token names no end; available also while the page does not take the login |
| `binary_sensor.data_pass_volume_runs_short` | `runs_short` | on when the volume runs out before the period ends at the forecast's rate, or is used up (`problem`); attributes `shortfall` (GB beyond the volume) and `lasts_until` (date); unknown without a forecast |
| `binary_sensor.data_pass_download_speed_below_expected` | `speed_below_expected` | on when the speed the page names is below the option *Expected download speed* (`problem`); attributes `speed` and `expected` in Mbit/s; unknown without the option or a speed on the page |
| `sensor.data_pass_budget_per_day` | `daily_budget` | what each day may use from now on so the volume lasts the period, GB/d; unknown once the period is over |
| `sensor.data_pass_used_last_period` | `last_period_usage` | what the period before used, GB, as the last fetch in it read it; attributes `start` and `end` (ISO time; `start` `null` when taken from the days noted); unknown until a period before is known |
| `sensor.data_pass_page_updated` | `page_updated` | when the page last counted, as it names it (`timestamp`, diagnostic); unknown when it names no time |
| `binary_sensor.data_pass_throttled` | `throttled` | on while mobile internet is slow: the volume is used up or the page names a speed below 1 Mbit/s (`problem`); attribute `speed` in Mbit/s; unknown when the page names neither |
| `event.data_pass_changes` | `changes` | fires for each change a fetch finds: `new_period` (`start`, `end`), `pass_added` and `pass_ended` (`name`, `total` in GB), `used_up` |
| `binary_sensor.data_pass_reached_over_mobile_network` | `mobile_network` | over the mobile network only (not there with an SMS login): on when the last fetch reached the page over the mobile network, off when it got the notice for other lines, unavailable while no page answers (`connectivity`, diagnostic); attribute `address`: the IPv4 address pass.telekom.de resolved to for that fetch (several separated by commas) |

`passes` is a list with one entry per pass: `name`, `status` (as the page writes it), `remaining` and `total` (GB, `null` without a volume), `unlimited`, `start` and `end` (ISO time or `null`).

## Installation

Data Pass is part of the official catalog of the [Home Assistant Marketplace](https://www.home-assistant.io/integrations/marketplace/): you find it there by its name, with nothing to add first. There are three ways to install it, and each one is complete in itself. All need Home Assistant 2026.12 or later, and either a line over the SIM card's mobile network or the phone with the SIM card for an SMS login (see [Where the figures come from](#where-the-figures-come-from)).

### Easy installation

Through the search in the Marketplace, the way for almost everyone.

1. Open **Settings → Marketplace** and search for **Data Pass**.
2. Install it and restart Home Assistant.
3. **Settings → Devices & services → Add integration → Data Pass**, then choose the way to the page (see [Installation parameters](#installation-parameters)): Data Pass fetches the page once and is set up when it shows figures.

### Alternative installation

By the link of the repository, if the search does not show Data Pass.

1. Open **Settings → Marketplace → Add from link** (top right), enter `https://github.com/n-schilling/ha-data-pass` as GitHub link and add it. This asks you to connect GitHub once.
2. Install **Data Pass** and restart Home Assistant.
3. **Settings → Devices & services → Add integration → Data Pass**, then choose the way to the page (see [Installation parameters](#installation-parameters)): Data Pass fetches the page once and is set up when it shows figures.

### Fully manual installation

Without the Marketplace, by copying the files yourself. Home Assistant then does not tell you about new versions: to update, repeat steps 1 to 4 with the newer release.

1. Open the [latest release](https://github.com/n-schilling/ha-data-pass/releases/latest) and download **Source code (zip)**.
2. Unpack it. Inside is the folder `custom_components/data_pass`.
3. Copy the folder `data_pass` into the `custom_components` folder of your configuration directory, the one that holds `configuration.yaml`, so that it ends up as `custom_components/data_pass`. Create `custom_components` if it does not exist yet.
4. Restart Home Assistant.
5. **Settings → Devices & services → Add integration → Data Pass**, then choose the way to the page (see [Installation parameters](#installation-parameters)): Data Pass fetches the page once and is set up when it shows figures.

### Installation parameters

Setting up asks for the way to the page. **Over the mobile network** asks for nothing more: the page shows the SIM card the request goes over. **With an SMS login** asks for the link of the SMS: send `login` to 7277 from the phone with the SIM card and paste the link of the answer (or the whole SMS) without opening it on the phone. **⋮ → Reconfigure** changes the way later; the sensors and their history stay. One entry only. The option **Interval** (**Settings → Devices & services → Data Pass → Configure**) sets the minutes between two fetches, 15 to 1440, by default 60. The option **Forecast worked out** sets how often *Usage per day*, *Lasts until* and *Expected by period end* are worked out anew: every hour (default), twice a day (from midnight and from noon) or once a day (from midnight), see [Forecast](#forecast). The option **Expected download speed** (Mbit/s, empty by default) is the speed the tariff should have; when the page names a lower one (it writes "bis zu 100 Mbit/s", or a throttled speed in kbit/s), *Download speed below expected* reports a problem.

### Removal

**Settings → Devices & services → Data Pass → ⋮ → Delete** removes the sensors, the usage noted for the forecast, the card's dashboard resource and the repairs. Then remove the integration in the Marketplace and restart. After a fully manual installation, delete the folder `custom_components/data_pass` instead and restart. Cards on dashboards stay until you remove them.

## Development

```bash
uv venv --python 3.14 && uv pip install -r requirements_test.txt \
  -c "https://raw.githubusercontent.com/home-assistant/core/$(sed -n 's/^pytest-homeassistant==//p' requirements_test.txt)/homeassistant/package_constraints.txt"
scripts/check.sh
```

`scripts/check.sh` runs what CI runs: ruff, the changelog, link and translation checks, mypy, the tests with their coverage threshold, the page check and hassfest in Docker. The Marketplace's validation (HACS action) runs in CI only. The page check is not part of CI: run `scripts/check.sh` before a release that changes the card.

The page check starts a stand-in of pass.telekom.de with made-up figures and a throwaway Home Assistant, both reachable from this machine only (every request for the page goes to the stand-in), drives a dashboard with the card in a headless browser as a user without administrator rights, changes the stand-in (almost used up, no figures) and stops Home Assistant again. It needs its own environment:

```bash
uv venv --python 3.14 .venv-panel && uv pip install --python .venv-panel/bin/python -r requirements_panel.txt \
  -c "https://raw.githubusercontent.com/home-assistant/core/$(sed -n 's/^homeassistant==//p' requirements_panel.txt)/homeassistant/package_constraints.txt"
```

It uses an installed Google Chrome, otherwise Playwright's Chromium (`.venv-panel/bin/python -m playwright install chromium`). `--only <text>` runs just the checks whose name contains that text. The pictures in this README come from the same run:

```bash
.venv-panel/bin/python -I scripts/panel/check_panel.py --screenshots docs/screenshots
```

Releases: work on `dev`, raise `version` in `manifest.json` and add its section to the changelog. CI runs on `dev`; once it is green, push that commit to `main`. CI does not run again there: the release workflow checks that CI passed for the commit, then tags the version and publishes a GitHub release with that section.

## License

Apache License 2.0, see [LICENSE](LICENSE).
