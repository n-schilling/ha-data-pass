# __NAME__ app for Home Assistant

[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
![Home Assistant app](https://img.shields.io/badge/Home%20Assistant-app-41BDF5?logo=homeassistant&logoColor=white)
![Supports aarch64](https://img.shields.io/badge/aarch64-yes-green.svg)
![Supports amd64](https://img.shields.io/badge/amd64-yes-green.svg)

One paragraph: what the app does, what Home Assistant gets from it (page, problem sensors, events) and what it is for. Requires Home Assistant 2026.12 or later.

<!-- Only when the app needs far-reaching rights: a WARNING block that names them and links to DOCS.md, "What the app may do". -->

## Screenshots

<!-- Only when the app has a web page. Made-up data, rendered by scripts/screenshots.py. -->

The pictures show made-up data.

<img src="docs/screenshots/overview.png" alt="Describe what the picture shows" width="700">

<img src="docs/screenshots/overview-dark.png" alt="The overview in dark mode" width="700">

<img src="docs/screenshots/overview-mobile.png" alt="The overview on a phone" width="260">

## Overview

```mermaid
flowchart LR
    source["What the app reads<br/>host, network, cloud"] --> app
    subgraph app["__NAME__"]
        service["Service"]
        data[("Private data")]
        page["Web page<br/>ingress, admins only"]
        service --> data
        data --> page
    end
    service -->|"MQTT discovery"| sensors["Problem sensors"]
    sensors --> automations["Your automations"]
```

One paragraph on the parts of the diagram. How each part works, with diagrams of the flows and states, is in [the documentation](__SLUG__/DOCS.md).

## Installation

1. Add the repository to your Home Assistant instance:

   [![Add the repository to My Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fn-schilling%2F__REPO__)

   Or add it manually: **Settings → Apps → Install app → ⋮ → Repositories**, then paste:

   ```text
   https://github.com/n-schilling/__REPO__
   ```

2. Install **__NAME__**, review the options and start it.

See [the documentation](__SLUG__/DOCS.md) for the options, the page, the sensors and troubleshooting. Changes are listed in the [changelog](__SLUG__/CHANGELOG.md).

## Development

Where the code lives (services, page, libraries). The page's look comes from the stylesheet shared by these apps, [`ha.css`](__SLUG__/rootfs/usr/local/share/ha-app/ha.css), its language from the script shared by them, [`ha-lang.js`](__SLUG__/rootfs/usr/local/share/ha-app/ha-lang.js), and its place in Home Assistant's frame (narrow, a phone's notch, the menu button) from [`ha-frame.js`](__SLUG__/rootfs/usr/local/share/ha-app/ha-frame.js); all three stay identical in every app.

```bash
scripts/check.sh
```

`scripts/check.sh` runs what CI runs (changelog, shellcheck, ruff, the image built for this machine with the tests inside it, the page of that image in a browser, and the test against a real Mosquitto broker). The page check and the screenshots are one script, `scripts/screenshots.py` (see its header for the setup): it starts the built image with made-up data (`scripts/page/serve.py`) in a throwaway container behind a stand-in for Home Assistant's ingress, checks the page with headless Chromium and, without `--check`, takes the pictures. The page check is not part of CI: run `scripts/check.sh` before a release that changes the page.

Releases: work on `dev`, raise `version` in `__SLUG__/config.yaml` and add its section to the changelog. CI runs on `dev` (amd64 and aarch64 each on a runner of its own kind); once it is green, push that commit to `main`. CI does not run again there: the release workflow checks that CI passed for the commit, then tags the version and publishes the release with that section.

## Support

Questions, bugs and ideas: [open an issue](https://github.com/n-schilling/__REPO__/issues/new/choose) in this repository. Security problems: see [SECURITY.md](SECURITY.md).

## License

[Apache License 2.0](LICENSE)
