# Security notes

This is a small home project. Here is what it exposes and how to keep it tidy.

## The secret calendar URL

- A Google Calendar "secret address in iCal format" gives **read-only** access to the events in that one calendar: titles, times, locations, descriptions. It does **not** give access to the Google account, so it can't be used to sign in, read email or change anything.
- It lives only in `renderer/config.json` on the machine running the renderer. That file is in `.gitignore`. On Termux, `setup.sh` creates it with `chmod 600`.
- It is **never sent to the Kindle**. The Kindle only knows the renderer's LAN address.
- Error messages are printed with URLs and the secret token redacted. Logs still contain LAN IP addresses (the server's and the Kindle's), so review a log before sharing it.
- If the URL ever leaks, reset it: *Google Calendar → Settings → (calendar) → Integrate calendar → Reset*. Google issues a new URL. Treat the old one as compromised and put the new one in `config.json`.

## The HTTP server

- It serves only generated content: the rendered PNG at `/dash.png` or `/` (GET and HEAD), the address check `/kindle/ping`, and the Kindle sync files `/kindle/manifest.txt` (GET) and `/kindle/frames.tar?id=N&p=K` (one small part per request). The only request values used are three integers (`batt`, `id`, `p`), range-checked. It never reads files named by the request and has no directory listing. Other paths return `404`, other methods `501`, and requests before the first render `503`. Idle connections are dropped after 60 seconds, and request lines are escaped before logging.
- It has **no authentication** and uses **plain HTTP**, because the Kindle 4's 2011 software can't do modern TLS. Anyone on the same network can view the image, which shows today's event titles.
  - Don't port-forward it to the internet.
  - If guests use your Wi-Fi, put them on a guest network with client isolation, or set `bind` in `config.json` to a specific interface address.

## The Kindle

- Jailbreaking installs a developer key that lets the Kindle run unsigned packages as root. Only install packages from sources you trust.
- With the default `hidebar.txt` = `1`, the dashboard stops the Kindle's UI framework while it runs. `stop.sh` (or a restart) brings it back.

## Reporting a problem

Open an issue describing the problem. **Never paste your `config.json`, calendar URL or logs from before this redaction existed.**
