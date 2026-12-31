# Embedding Lab in OnboardMimic

English · [简体中文](embedding.md)

OM displays Lab's recording and replay page in an iframe. Source lives in the same repository, but the web service and Collector run independently and communicate through public interfaces. Neither side duplicates the other's UI or imports its internal Python modules.

## Addresses and origins

For direct IPv4 LAN access on one device, the installer sets `--lab-embed-url auto` on OM and `--embed-origin auto` on Lab. Both use the local address of each connection with ports 8769 and 8773. After a network change, reopen OM at its new IP. Controller requests use loopback.

The unified installer configures the iframe URL and allowed Lab embed origins from `--access` and `--origin`. Ordinary installations do not require the manual command below; these options are for custom deployments.

```bash
onboardmimic-lab-console --host 0.0.0.0 --port 8773 \
  --embed-origin http://ROBOT_IP:8769
```

OM's `GET /api/console-config` provides `lab_embed.enabled` and `lab_embed.url`. The iframe normally uses `http://ROBOT_IP:8773/embed`. Specify a reachable address rather than hard-coding a robot IP. Lab must use a separate origin; if OM uses HTTPS, Lab must also use HTTPS.

`--embed-origin` is the full OM origin in the browser address bar: scheme, host and port. It may be specified multiple times. Paths, wildcards and credentials are rejected. Embedding is disabled when no origin is configured; the standalone `/` page always disallows embedding. For SSH forwarding, configure the actual forwarded origin seen by the browser and forward the Lab port too.

## Page readiness, placeholder and retry

The iframe starts hidden with a placeholder. OM sends `{type:"onboardmimic.lab.probe", version:1, nonce:"<random value for this probe>"}` to the exact configured origin. After the page, styles and collection controls load, Lab replies with `onboardmimic.lab.ready` and the same nonce. Both sides check origin and window identity; OM also checks version and nonce.

The iframe appears only after valid confirmation. A `load` event alone is insufficient. OM probes every 2 seconds; after 8 seconds without confirmation it restores the placeholder, offering reconnection or opening Lab separately. Reconnection only recreates the embedded page. OM's console layout controls its height.

Page confirmation proves only that the UI loaded, not that Collector, camera, robot state or recording are ready. Probes control display, not recording/replay leases; loss of the page does not cancel active backend tasks.

## Language

When the iframe loads or OM's language changes, OM sends this message to the exact origin:

```json
{"type":"onboardmimic.lab.language","version":1,"language":"zh-CN"}
```

English uses `en`. Lab accepts messages only from the parent window and an allowed origin. Language changes neither reload the page nor change recording. Standalone Lab defaults to the browser language. UI errors are explained in the selected language; original technical text can be expanded.

## Authentication and lifecycle

`frame-ancestors` determines who may embed Lab; it grants no permission to call Lab APIs. Lab writes still require its own same-origin Origin and web-session token. OM gateway tokens, control tickets and epoch values are not shared through iframe messages.

Closing the browser, refreshing OM, reloading the iframe or restarting Lab's web service does not stop independent Collector recording. OM owns active physical replay. After a disconnection, the page queries status before doing anything else and does not automatically start again. See [independent services](independent-services_en.md) and the [replay protocol](../../docs/SONIC_REFERENCE_REPLAY_en.md) for configuration and stop rules.
