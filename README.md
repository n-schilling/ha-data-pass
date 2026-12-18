# ha-repo-template

The shared standard and the starting skeletons for every Home Assistant app and custom integration of `n-schilling`.

- [`STANDARD.md`](STANDARD.md): how every repository is built — rules, security, documentation, pages, the dashboard card, CI, quality scale, releases, the interface for automations. ADR-0031 refers to it.
- [`app/`](app/): skeleton of an app repository (Dockerfile pinned by tag and digest, `config.yaml`, CI and release workflows, Dependabot, `scripts/check.sh`, the shared `ha.css`, `ha-lang.js` and `ha-frame.js`, README and DOCS outline, test skeletons).
- [`integration/`](integration/): skeleton of an integration repository (CI, release workflow, Dependabot, `pytest-homeassistant`, `pytest.ini`, `mypy.ini`, `scripts/check.sh`, `scripts/panel/` page and card checks, panel, dashboard card and `frontend.py`, `quality_scale.yaml` outline, README outline).

The skeletons are taken from the finished repositories (apps: ha-app-time-server, ha-app-crash-guard; integration: ha-guest-access, the reference, also for the dashboard card, and for the page ha-ble-floorplan). They are a starting point, not a working app or integration: the code itself comes from the new repository.

## Start a new repository

```bash
scripts/new-repo.sh integration ../ha-door-log ha-door-log "Door Log" door_log door-log
scripts/new-repo.sh app ../ha-app-demo ha-app-demo "Demo" demo
```

The script copies the skeleton and fills in the placeholders in file contents and names:

| Placeholder | Meaning | Example |
| --- | --- | --- |
| `__REPO__` | GitHub repository name | `ha-door-log` |
| `__NAME__` | Display name | `Door Log` |
| `__SLUG__` | App slug, folder of the app (apps only) | `demo` |
| `__DOMAIN__` | Integration domain (integrations only) | `door_log` |
| `__PANEL__` | Sidebar path and panel element prefix (integrations only) | `door-log` |

Then:

1. `git init -b main`, set the commit author locally, create the GitHub repository and push `main` and `dev`.
2. Fill in what is marked as outline: README and DOCS text, the dashboard card (what it reads and shows), `quality_scale.yaml` (every `todo` becomes `done` or `exempt` with a reason), the tests, the CI file lists, the `Dockerfile` packages, the `config.yaml` options and rights.
3. Protect `main` with the CI jobs as required checks (`enforce_admins`). The page check is not a CI job (STANDARD §8).
4. Work on `dev`; when CI is green there, push that commit to `main`, where the release workflow checks CI's result and releases (see STANDARD.md, section 10).

## Changing the standard

Change `STANDARD.md` or a skeleton here first, then carry the change into the repositories. `ha.css`, `ha-lang.js`, `ha-frame.js` and `.github/scripts/ci-passed.sh` stay byte for byte identical in every repository that has them: change them here and copy them everywhere. Keep pins current with each Home Assistant release (`pytest-homeassistant`, `homeassistant`, `home-assistant-frontend`, base image tag and digest, pinned actions).
