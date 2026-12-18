# Data Pass

[![Marketplace: default](https://img.shields.io/badge/Marketplace-default-41BDF5.svg)](#installation)

One paragraph: what the integration does, what Home Assistant gets from it and who decides what follows (your automations).

What it is for, for example:

- a first use case;
- a second use case.

## Screenshots

<!-- Only with a page. Made-up data from scripts/panel/check_panel.py --screenshots docs/screenshots. -->

The pictures show made-up data.

<img src="docs/screenshots/overview.png" alt="Describe what the picture shows" width="700">

<img src="docs/screenshots/overview-dark.png" alt="The page in dark mode" width="700">

<img src="docs/screenshots/overview-mobile.png" alt="The page on a phone" width="260">

The dashboard card for every user (more of it under [Card](#card)):

<img src="docs/screenshots/card.png" alt="Describe what the card shows" width="500">

## Design

### Overview

```mermaid
flowchart LR
    input["Entities or devices<br/>it follows"] --> integration
    subgraph integration["Data Pass"]
        engine["Logic"]
        store[("Store")]
        page["Page<br/>administrators only"]
        engine <--> store
        page <--> engine
    end
    engine --> entities["Entities and events"]
    entities --> automations["Your automations"]
```

One subsection per topic after the overview. Flows and states as further Mermaid diagrams (`sequenceDiagram`, `stateDiagram-v2`) where they help.

### Card

The integration brings a dashboard card, "Data Pass" in the card picker (`custom:data-pass-card`). It is for every user: it reads entities only, changes nothing and shows nothing that only administrators should see. One sentence on what it shows, in the words of a resident: the card is written for someone who knows nothing of the setup, with few technical terms and items called by what they are for. Where the card has controls (media control or the like), name them here with the actions they call instead of "changes nothing". Where a view shows live data no entity holds, name its subscription instead of "reads entities only" and say why no entity can carry the data.

The card is as high as what it shows. Given fewer rows in a sections view, it shows what fits, in this order: … `size` sets a size instead: `small`, `medium` or `large`.

Every part can be switched on or off, in the card's editor or in YAML:

| Option | Default | Meaning |
|---|---|---|
| `title` | "Data Pass" | the heading |
| `size` | `auto` | `auto`, `small`, `medium` or `large` |
| `show_…` | on | a part of the card |
| `show_problem` | off | a line while a sensor is unreachable |

## Examples

```yaml
# Automations that use the entities and events
```

## Known limitations

## Troubleshooting

## Interface

Automations, dashboards and scripts build on what this section lists. From 1.0.0 on it changes only with a new major version: a later minor version may add entities, attributes, event types, event data or optional command parameters, but renames, removals and changed meanings wait for the next major version and are listed in the changelog. Before 1.0.0 it may still change between minor versions. `tests/test_contract.py` pins all of it.

### Entities

### Events

### WebSocket commands

### Store

## Installation

<!-- The text below is for a repository in the Marketplace catalog (STANDARD §5). Until it is there: the badge at the top stays
"Marketplace: custom", the first sentence of this section and "Easy installation" are left out ("There are two ways …"),
and "Alternative installation" is headed "Installation by link" without its "if the search does not show" sentence. -->

Data Pass is part of the official catalog of the [Home Assistant Marketplace](https://www.home-assistant.io/integrations/marketplace/): you find it there by its name, with nothing to add first. There are three ways to install it, and each one is complete in itself. All need Home Assistant 2026.12 or later.

### Easy installation

Through the search in the Marketplace, the way for almost everyone.

1. Open **Settings → Marketplace** and search for **Data Pass**.
2. Install it and restart Home Assistant.
3. **Settings → Devices & services → Add integration → Data Pass.**

### Alternative installation

By the link of the repository, if the search does not show Data Pass.

1. Open **Settings → Marketplace → Add from link** (top right), enter `https://github.com/n-schilling/ha-data-pass` as GitHub link and add it. This asks you to connect GitHub once.
2. Install **Data Pass** and restart Home Assistant.
3. **Settings → Devices & services → Add integration → Data Pass.**

### Fully manual installation

Without the Marketplace, by copying the files yourself. Home Assistant then does not tell you about new versions: to update, repeat steps 1 to 4 with the newer release.

1. Open the [latest release](https://github.com/n-schilling/ha-data-pass/releases/latest) and download **Source code (zip)**.
2. Unpack it. Inside is the folder `custom_components/data_pass`.
3. Copy the folder `data_pass` into the `custom_components` folder of your configuration directory, the one that holds `configuration.yaml`, so that it ends up as `custom_components/data_pass`. Create `custom_components` if it does not exist yet.
4. Restart Home Assistant.
5. **Settings → Devices & services → Add integration → Data Pass.**

### Removal

**Settings → Devices & services → Data Pass → ⋮ → Delete** removes … Then remove the integration in the Marketplace and restart. After a fully manual installation, delete the folder `custom_components/data_pass` instead and restart.

## Development

```bash
uv venv --python 3.14 && uv pip install -r requirements_test.txt
scripts/check.sh
```

`scripts/check.sh` runs what CI runs: ruff, the changelog and translation checks, mypy, the tests with their coverage threshold, the page checks and hassfest in Docker. The page check is not part of CI: run `scripts/check.sh` before a release that changes the page.

The page checks start a throwaway Home Assistant with made-up data, reachable from this machine only, drive the page and the card in a headless browser and stop Home Assistant again. They need their own environment:

```bash
uv venv --python 3.14 .venv-panel && uv pip install --python .venv-panel/bin/python -r requirements_panel.txt
```

They use an installed Google Chrome, otherwise Playwright's Chromium (`.venv-panel/bin/python -m playwright install chromium`). `--only <text>` runs just the checks whose name contains that text. The pictures in this README come from the same run:

```bash
.venv-panel/bin/python -I scripts/panel/check_panel.py --screenshots docs/screenshots
```

Releases: work on `dev`, raise `version` in `manifest.json` and add its section to the changelog. CI runs on `dev`; once it is green, push that commit to `main`. CI does not run again there: the release workflow checks that CI passed for the commit, then tags the version and publishes a GitHub release with that section; the Marketplace offers it as an update.

## License

Apache License 2.0, see [LICENSE](LICENSE).
