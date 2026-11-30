# Independent Lab services

English · [简体中文](independent-services.md)

The unified installer creates separate Python environments and services for OM and Lab. Lab can also be installed as an independent Python package. Its web service and Collector are separate processes. OM embeds the webpage in an iframe and provides status/execution services over HTTP and telemetry protocols. Neither side imports the other's internal Python modules.

For ordinary robot installation, use the [unified OM + Lab wizard](../README_en.md#v020-deployment-configuration), which generates configuration and starts both idle services. The commands below are for development or custom deployments; supply actual configuration paths.

```bash
onboardmimic-lab-collector --config /path/collection.json
onboardmimic-lab-console --host 127.0.0.1 --port 8773 --replay-root /path/data --real-replay-config /path/real.json
```

`real.json` specifies the local gateway and private token_file. Physical replay is disabled when real-replay-config is omitted. See [collection configuration](collection_en.md).

Collector defaults to `~/.local/state/onboardmimic-lab/collector.sock`. The directory must belong to the current user with mode 0700; the socket uses mode 0600. Collection management does not expose a TCP port. The socket has an exclusive lock, and the data directory retains its own exclusive lock. For a custom socket path, use `--socket` on the service and `--collector-socket` on the webpage process.

Collector's gateway adapter only calls `GET /api/controller`. Optional configuration fields are `gateway` (default `http://127.0.0.1:18921`) and private `token_file`. Control ticket/epoch values are not passed to the webpage, and gateway credentials are not exposed to the browser. When the gateway is absent, existing collection state remains queryable, but starting recording is rejected.

Web writes require a same-origin Origin and the web process's session token. Restarting the web service invalidates that token; the browser fetches a new one while Collector retains the recording. Lost responses never trigger automatic write retries. If the data service is unavailable, the page reports an error rather than starting another Collector.

## Lifecycle

- Closing the browser or restarting the Lab web service: recording continues.
- Stopping Collector: workers finish; restart follows existing failed/pending-review recovery rules and does not automatically resume recording.
- Loss of OM readiness or camera input: continuous checks still mark the recording failed.
- `systemd` templates are in `deploy/systemd/`. The console has no `PartOf` or `BindsTo` dependency binding Collector lifetime to the webpage. For a console link, append `--runtime-console-url` and the target machine's console URL to the web service ExecStart.
