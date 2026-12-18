# __NAME__

One paragraph on what the app does and for whom. Requires Home Assistant 2026.12 or later.

<!--
Same headings in the same order in every app; leave out what does not apply.
The overview diagram is in the repository README; flow and state diagrams
(sequenceDiagram, stateDiagram-v2) belong here.
-->

## Requirements

What the app needs: hardware, other apps (e.g. the Mosquitto broker), protection mode.

### What the app may do

Every right in config.yaml and why it is needed (only for apps with far-reaching rights).

## Options

| Option | Default | Meaning |
| --- | --- | --- |
| `log_level` | `info` | How much the app logs. |

<!--
Encrypted connections: certificate checked by name and validity by default;
a switch to turn the check off for self-signed certificates (default on);
pinning only as an option.
-->

## Web page

What the page shows, for administrators only. Its last line shows the app's name and version. It speaks the language of the Home Assistant interface (German, else English) and follows a change of it the next time it is opened, reloading once.

## Sensors

| Entity | Meaning |
| --- | --- |
| `binary_sensor.<name>_problem` | `on` while … |

## Example automations

```yaml
# A problem sensor reported through your own notification automation
```

## Troubleshooting

## Known limitations

## Removing the app

What stays behind (MQTT entities, data) and how to remove it.

## Support

Questions, bugs and ideas: open an issue at https://github.com/n-schilling/__REPO__/issues. Security problems: see SECURITY.md in the repository.
