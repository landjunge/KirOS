# KirOS und der 4AllPass-Broker (S5)

Stand: 30.11.2026. Gelesen: 4AllPass `bae4cc28` (main). Umsetzung: `src/kiros/keys.py`,
Tests: `tests/test_keys.py` (lokaler Mock-Broker auf 127.0.0.1).

## Kurzfassung

KirOS fragt den OpenRouter-Schlüssel einmal pro Sitzung in dieser Reihenfolge ab
(SPEC Abschnitt 4):

1. 4AllPass-Loopback-Broker, nur wenn `FOURALLPASS_BROKER_TOKEN` gesetzt ist
2. Keychain `KiraBridge.OpenRouter` / Account `openrouter`
3. OpenCode `~/.local/share/opencode/auth.json` (Dateiprüfungen von KiraBridge)
4. `OPENROUTER_API_KEY`, nur mit `KIROS_ALLOW_ENV_KEY=1` (für CI)

Eine Verweigerung durch den Broker beendet die Sitzung, bevor eine andere Quelle
gelesen oder eine Provider-Anfrage gesendet wird (SPEC 7, S5). Ist der Broker nicht
erreichbar oder meldet er, dass gerade keine Übergabe möglich ist, nimmt KirOS die
nächste Quelle.

**Wichtig:** Der aktuelle 4AllPass-Quellstand gibt Maschinen keine Schlüssel mehr
heraus. `POST /v1/access/request` antwortet nach den Token- und Origin-Prüfungen
immer mit `{"status":"denied","reason":"handoff_unavailable"}`, auch nach einem
Allow in der Oberfläche (`docs/local-access-broker.md`, `docs/security-boundary.md`
§7, `backend/app/broker.py` `access_request` und `broker_decide`,
`packages/broker/src/relay.mjs`). KirOS wertet das als „gerade nicht verfügbar“ und
nimmt die Keychain. Der Weg über 4AllPass liefert erst dann einen Schlüssel, wenn
4AllPass wieder eine Übergabeart freigibt. Das entscheidet 4AllPass, nicht KirOS.

## Endpunkt und Portsuche

| Punkt | Wert | Quelle |
|---|---|---|
| Standardadresse | `http://127.0.0.1:8788` (Python-Sidecar, Desktop-App) | 4AllPass `backend/app/local.py` `LOCAL_PORT`, `packages/access/src/client.ts` `DEFAULT_BROKER_URL` |
| Node-Entwicklungsrelais | `http://127.0.0.1:8787` (`FOURALLPASS_BROKER_PORT`) | `packages/broker/src/relay.mjs` `DEFAULT_PORT` |
| Andere Adresse | `FOURALLPASS_BROKER_URL`, z. B. `http://127.0.0.1:8787` | wie `client.ts` `readUrl` |

KirOS sucht keinen Port und fragt keinen anderen Endpunkt ab. Der Endpunkt
`GET /api/v1/local/broker` (gibt das Token an die angemeldete Oberfläche) wird
nicht benutzt.

Adressprüfung (`keys.broker_endpoint`): nur `http`, Host als IP-Literal `127.0.0.1`
oder `::1` (`http://[::1]:8787`), keine Zugangsdaten, kein Pfad außer `/`, keine
Query. `localhost`, andere Hosts, `https` oder ein ungültiger Port werden abgelehnt,
ohne eine Verbindung aufzubauen; die Sitzung endet dann mit Exit-Code 2.
Proxy-Variablen gelten nicht (`http.client` direkt), Weiterleitungen werden nicht
verfolgt.

## Anfrage

```
POST /v1/access/request HTTP/1.1
Host: 127.0.0.1:8788
Authorization: Bearer <FOURALLPASS_BROKER_TOKEN>
Content-Type: application/json
Accept: application/json

{"application":"kiros","provider":"openrouter","credential":"personal",
 "scope":["credential.use"],"ttl":3600,"handoff":"raw_secret"}
```

- Kein `Origin`-Header: der Broker weist Browser-Origins auf diesem Pfad mit 403 ab
  (`broker.py` `browser_grant_origin`).
- Das Pairing-Token kommt nur aus `FOURALLPASS_BROKER_TOKEN`. Es ist kein
  Tresorschlüssel (`local.py`: Umgebungsvariable oder `broker.token` im
  Datenverzeichnis, Rechte 0600). KirOS liest die Datei nicht. Ein Token mit
  Leer- oder Steuerzeichen wird vor jeder Verbindung abgelehnt und nie ausgegeben.
- Felder wie im 4AllPass-Client `packages/access/src/client.ts` (`application`,
  `provider`, `credential`, `scope`, `ttl`, `handoff`). `handoff:"raw_secret"`
  verlangt die Übergabe des Werts in den Speicher (SPEC 4). Die Richtlinie von
  4AllPass vertraut heute nur `n8n` (`packages/core/src/policy/types.ts`
  `TRUSTED_APPLICATIONS`); `kiros` müsste dort ergänzt werden.
- `kiros key status` sendet diese Anfrage nie. Es prüft nur `GET /health`
  (ohne Token, `backend/app/api/routes/health.py`), damit kein Freigabefenster
  erscheint.

## Freigabe und Antworten

Ablauf beim Broker (`broker.py`, Stand vor `7f01e66e` und `relay.mjs`): Die Anfrage
wird in eine Warteschlange gestellt, die entsperrte 4AllPass-Oberfläche holt sie
über `GET /v1/broker/poll`, der Mensch entscheidet, die Oberfläche meldet über
`POST /v1/broker/decide`. Der Broker wartet höchstens 60 s (`ACCESS_WAIT_SECONDS`).

| Antwort | Bedeutung | KirOS |
|---|---|---|
| `200 {"status":"approved","access_token":"…","expires_in":N}` | Mensch hat freigegeben (historische Form, `access.ts` `approvedResponse` vor `7f01e66e`) | Wert nur in den Speicher (`Credential`), Quelle `4allpass` |
| `denied` / `handoff_unavailable` | Übergabe gesperrt (heutiger Normalfall) | nächste Quelle |
| `denied` / `vault_locked` | keine entsperrte Oberfläche hört zu | nächste Quelle |
| `denied` / `broker_timeout` | keine Entscheidung in 60 s | nächste Quelle |
| `denied` / `denied_by_user`, `application_not_allowed`, `scope_not_permitted`, `expired`, `malformed_request` oder unbekannter Grund | Verweigerung | **Sitzung endet**, Exit 2, keine Provider-Anfrage, keine weitere Quelle |
| HTTP 401 / 403 | Token falsch oder Origin abgelehnt | Sitzung endet wie oben |
| HTTP 404 | Relais in diesem Profil aus (`app.state.broker` fehlt) | nächste Quelle |
| Verbindung abgelehnt / kein Listener | Broker läuft nicht | nächste Quelle |
| kein JSON, unbekannter Status, `approved` ohne gültigen `access_token` (1–4096 druckbare Zeichen ohne Leerraum) oder ohne `expires_in`, Antwort über 64 KiB, Transportfehler | Protokollfehler | Sitzung endet wie oben |

Rohtexte aus unbekannten Antworten werden nicht ausgegeben; die Meldung nennt nur
einen der bekannten Gründe oder `denied`.

## Zeitgrenzen und Größen

| Grenze | Wert |
|---|---|
| Verbindungsaufbau | 2 s (`CONNECT_TIMEOUT_S`) |
| Gesamtzeit bis zur Antwort | 70 s (`APPROVAL_TIMEOUT_S`; Broker wartet 60 s, 4AllPass-Client 70 s) |
| Ablauf der Gesamtzeit | wie `broker_timeout`: nächste Quelle |
| Antwortgröße | höchstens 64 KiB (`MAX_RESPONSE_BYTES`, wie `MAX_BODY` im Broker) |
| Statusprüfung `GET /health` | 1 s |

## Übergabe an den OpenRouter-Adapter

KiraBridge `_credential(config)` (`agent_manager/openrouter.py`) kannte nur
`environment` (liest `os.environ`) und `macos_keychain`. Beides passt nicht: die
Umgebung würde an Kindprozesse vererbt, und die Keychain-Quelle umgeht den Broker.
Gewählt wurde die kleinste saubere Ergänzung in KiraBridge (PR #356 „Add in-memory
OpenRouter credential source for KirOS“): Quelle `memory` liest
`config.openrouter_credential_provider`, eine Funktion ohne Argumente. Die Fassade
`kirabridge.kiros_api` exportiert dazu `OPENROUTER_MEMORY_CREDENTIAL_SOURCE`,
`keychain_status` und `opencode_credential`. Konfigurationsdateien können `memory`
nicht wählen.

KirOS übergibt ein `kiros.keys.Credential`: `repr()`/`str()` zeigen nur die Quelle,
Pickle ist gesperrt, die Sitzung führt es mit `repr=False`. Der Adapter baut den
`Authorization`-Header nur für die Anfrage und verwirft ihn danach. Der Wert kommt
nie in Argumente, `os.environ`, Ausgaben, Fehlermeldungen oder den Verlauf; die Tests
prüfen das mit einem Merkwert.

## Was noch fehlt

- Ein echter Durchlauf mit Freigabe durch einen Menschen braucht eine 4AllPass-Version,
  die wieder eine Übergabe an Maschinen erlaubt und `kiros` als Anwendung kennt.
  Der heutige Quellstand verweigert das bewusst.
- Broker-Adresse in `~/.config/kiros/config.toml` (SPEC 4) folgt mit der Konfiguration;
  bis dahin gilt `FOURALLPASS_BROKER_URL`.
