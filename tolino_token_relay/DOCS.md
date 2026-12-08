# tolino Token Relay

Dieses Add-on nimmt die tolino-Token-Anfragen des Servers, auf dem die
TRMNL-Anzeige läuft, entgegen und schickt sie über den Heimanschluss an
`https://thalia.de/auth/oauth2/token`. Alles andere (Bücherliste, Lesestand)
holt der Server weiterhin selbst.

Es leitet **nur** diese eine Adresse weiter, nur mit dem richtigen Secret,
nur für Anfragen über Tailscale, und protokolliert keine Tokens.

## Voraussetzungen

- Das Tailscale-Add-on läuft, Home Assistant ist im selben Tailnet wie der Server.
- Port 8787 **nicht** im Router freigeben. Der Server erreicht ihn über Tailscale.

## Einrichten

1. Einstellungen → Add-ons → Add-on-Store → ⋮ → „Repositories“:
   `https://github.com/Neverhaver/trmnl-home-assistant` hinzufügen (falls
   „TRMNL HA (Custom)“ schon von dort kommt, ist es bereits da).
2. ⋮ → „Nach Updates suchen“, dann „tolino Token Relay“ → Installieren.
   Home Assistant baut das Image selbst aus dem `Dockerfile`, ein
   vorgebautes Image gibt es nicht.
3. Tab „Konfiguration“: `secret` setzen, mindestens 24 Zeichen, z. B. erzeugt mit
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
   Derselbe Wert kommt auf dem Server in `TOLINO_TOKEN_RELAY_SECRET`.
4. Starten, „Beim Booten starten“ an lassen. Im Log steht
   `tolino token relay listening on :8787, admitting 172.30.32.1/32`.
5. Auf dem Server `TOLINO_TOKEN_RELAY_URL=http://<Tailscale-IP von HA>:8787`
   setzen.

## Umzug vom lokalen Add-on

Wer das Relay vorher als lokales Add-on aus `/addons/tolino_token_relay`
installiert hatte: das lokale Add-on stoppen und deinstallieren (beide wollen
Port 8787), dann wie oben aus dem Repository installieren und dasselbe
`secret` eintragen. Auf dem Server ändert sich nichts. Danach den Ordner
`/addons/tolino_token_relay` löschen.

## Nur über Tailscale (`allowed_clients`)

Das Relay nimmt nur Anfragen von den Adressen in `allowed_clients` an.
Das Tailscale-Add-on reicht Verbindungen aus dem Tailnet über den Host an den
Port weiter, sie kommen deshalb vom Docker-Gateway von Home Assistant,
`172.30.32.1` (so steht es auch im Log). Geräte im Heimnetz behalten ihre
eigene Adresse (z. B. `192.168.178.22`) und bekommen 407. Deshalb ist
`172.30.32.1` der Standard.

Einträge sind IP-Adressen oder Netze (`192.168.178.0/24`). Eine leere Liste
lässt alle Adressen zu, dann schützt nur noch das Secret.

## Updates

Nach einer Änderung an `relay.py` die `version` in `config.yaml` erhöhen,
sonst bietet Home Assistant kein Update an.

## Prüfen

Vom Server aus: `curl http://<Tailscale-IP von HA>:8787/health` → `{"ok": true}`.

## Antworten des Relays

| Status | Bedeutung |
|---|---|
| wie von Thalia | Anfrage wurde weitergeleitet, Antwort unverändert |
| 407 | falsches oder fehlendes Secret, oder Absender nicht in `allowed_clients` |
| 502 | thalia.de vom Heimanschluss aus nicht erreichbar |
| 404 / 413 | falscher Pfad / zu große Anfrage |
