# Home Assistant Passkey Auth

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2025.12.4%2B-18BCF2.svg)](https://www.home-assistant.io/)
[![WebAuthn](https://img.shields.io/badge/Authentifizierung-WebAuthn%20%2F%20FIDO2-84bd00.svg)](https://www.w3.org/TR/webauthn-2/)
[![Lizenz: MIT](https://img.shields.io/badge/Lizenz-MIT-green.svg)](LICENSE)
[![Status: Vorabversion](https://img.shields.io/badge/Status-Vorabversion-orange.svg)](https://github.com/seb5594/hass-passkey_fido2_auth_integration/releases)

> **Vorabversion: `2026.12.05.dev1`** — Dieser Entwicklungsstand ist zum Testen gedacht und kann sich bis zur stabilen Veröffentlichung noch ändern.

> Passwortloses Anmelden bei Home Assistant mit WebAuthn-Passkeys und FIDO2-Sicherheitsschlüsseln. Die Integration ergänzt einen nativen Home-Assistant-Authentifizierungsanbieter. Der eingebaute Anbieter für Benutzername und Passwort bleibt als Fallback erhalten.

> Passkey-Unterstützung von [seb5594](https://github.com/seb5594).

**Dokumentation:** [Deutsch](README.de.md) · [English](README.md)

Die Texte für Einrichtung und Dienste sind neben Englisch in Deutsch, Spanisch, Französisch, Italienisch, Niederländisch, Polnisch und brasilianischem Portugiesisch verfügbar.

## Funktionen

- Nativer Home-Assistant-`AuthProvider` mit einem eigenen Passkey-Anmeldeablauf.
- Unterstützt Plattform-Passkeys (zum Beispiel Face ID, Touch ID, Android und Windows Hello) sowie WebAuthn-fähige Sicherheitsschlüssel wie YubiKeys über USB oder NFC.
- Unterstützt auffindbare und nicht auffindbare Zugangsdaten. Die Benutzerverifikation ist standardmäßig optional, damit Schlüssel ohne FIDO2-PIN per Berührung funktionieren können.
- Erhält die normale Home-Assistant-Anmeldung mit Benutzername und Passwort.
- Speichert registrierte Zugangsdaten in Home Assistants `.storage`-Verzeichnis. Sie können über Integrationsdienste aufgelistet und widerrufen werden.
- Verwendet einmalige, kurzlebige Challenges und prüft WebAuthn-Antworten serverseitig.

## Voraussetzungen

- Home Assistant **2025.12.4 oder neuer** (Mindestversion laut `hacs.json`).
- Ein Browser mit WebAuthn-Unterstützung.
- Ein sicherer Browserkontext: Home Assistant muss über HTTPS mit einem vertrauenswürdigen Zertifikat aufgerufen werden. `http://localhost` ist für lokale Entwicklung zulässig; eine unverschlüsselte LAN-Adresse ist kein sicherer WebAuthn-Kontext.
- Die RP-ID muss dem Hostnamen entsprechen, über den Home Assistant geöffnet wird. Jeder erlaubte Origin muss das Schema und bei Bedarf den Port enthalten. Mehrere Origins werden durch Kommas getrennt.

## Installation mit HACS

1. Öffne in Home Assistant **HACS → Integrationen → ⋮ → Benutzerdefinierte Repositories**.
2. Füge [`seb5594/hass-passkey_fido2_auth_integration`](https://github.com/seb5594/hass-passkey_fido2_auth_integration) hinzu und wähle **Integration** als Kategorie.
3. Installiere **Passkey / FIDO2 / WebAuthn Auth Provider** und starte Home Assistant neu.
4. Öffne **Einstellungen → Geräte & Dienste → Integration hinzufügen** und wähle **Passkey / WebAuthn Auth Provider**.
5. Trage als **Relying Party ID** den Hostnamen ein (zum Beispiel `ha.example.com`), als **Allowed origins** den genauen Browser-Origin (zum Beispiel `https://ha.example.com`) und wähle, ob eine PIN oder biometrische Verifikation erforderlich ist.

Für eine manuelle Installation kopierst du `custom_components/passkey_fido2_auth` in das `custom_components`-Verzeichnis von Home Assistant, startest Home Assistant neu und fügst die Integration unter **Geräte & Dienste** hinzu.

### Aktualisierung von `passkey_auth`

Die Integrations-Domain wurde in `passkey_fido2_auth` umbenannt. Entferne den alten Config-Entry **Passkey / WebAuthn Auth Provider**, aktualisiere das HACS-Repository, starte Home Assistant neu und füge die Integration erneut hinzu. Bei der ersten Einrichtung werden Zugangsdaten aus `.storage/passkey_auth.credentials` gelesen und nach `.storage/passkey_fido2_auth.credentials` kopiert. Home-Assistant-Benutzer-IDs und registrierte Passkeys bleiben erhalten. Die Einstellungen des alten Config-Entries werden nicht übernommen; gib RP-ID, Anzeigenamen und erlaubte Origins erneut ein.

## Passkey in der Companion App registrieren

Melde dich in der Home-Assistant-Companion-App an und öffne in der Seitenleiste **Passkeys**. Gib dem Schlüssel einen leicht erkennbaren Namen und tippe auf **Passkey hinzufügen**. Folge anschließend der Systemabfrage, zum Beispiel mit Face ID, Fingerabdruck, Geräte-PIN oder einem Sicherheitsschlüssel.

Die Liste zeigt nur Passkeys des aktuell angemeldeten Home-Assistant-Benutzers. Du kannst einen Eintrag dort auch entfernen. Ein Passwort-Login bleibt als Fallback verfügbar.

Die Passkey-Abfrage funktioniert nur, wenn der eingebettete Browser der Companion App WebAuthn unterstützt. Falls die Oberfläche diese Funktion als nicht verfügbar meldet, öffne Home Assistant über dieselbe HTTPS-Adresse in einem aktuellen Systembrowser wie Chrome oder Safari. Die Integration kann fehlende WebAuthn-Unterstützung der App selbst nicht aktivieren.

## Mit einem Passkey anmelden

1. Öffne die Home-Assistant-Anmeldeseite über den eingerichteten HTTPS-Origin.
2. Wähle im Anbieter-Auswahlfeld **Passkey / YubiKey (WebAuthn)**.
3. Folge der Passkey-Abfrage im Browser oder bestätige den Sicherheitsschlüssel.

**Vorabversionshinweis:** Home Assistant lädt Erweiterungsskripte derzeit nicht auf seiner separaten `/auth/authorize`-Anmeldeseite. Daher kann der Anbieter in der Liste erscheinen, ohne dass der Browser die Passkey-Abfrage startet. Ein Core-Neustart behebt das nicht. Die Anmeldung mit Benutzername und Passwort bleibt verfügbar.

## Dienste

| Dienst | Felder | Beschreibung |
| --- | --- | --- |
| `passkey_fido2_auth.list_credentials` | Optionales `user_id` | Liefert öffentliche Metadaten registrierter Zugangsdaten. Das gespeicherte öffentliche Schlüsselmaterial ist nicht enthalten. Ohne Benutzer-ID werden Zugangsdaten aller Benutzer ausgegeben. |
| `passkey_fido2_auth.revoke_credential` | Erforderliche `credential_id` | Löscht die Zugangsdaten mit dieser ID. |

Die authentifizierte HTTP-API stellt außerdem Endpunkte für Registrierungsoptionen, Registrierungsprüfung und die Liste des aktuellen Benutzers unter `/api/passkey_fido2_auth/` bereit. Der Endpunkt für Anmeldeoptionen ist nicht authentifiziert, damit die Anmeldeseite eine WebAuthn-Anfrage starten kann. Solange keine Passkeys registriert sind, gibt er keine Optionen zurück.

## Sicherheit und Betrieb

- Home Assistant prüft Challenge, Origin, RP-ID, Signatur und Authenticator-Antwort auf dem Server.
- Registrierungs- und Anmelde-Challenges sind zufällig, einmalig verwendbar und laufen nach 120 Sekunden ab.
- Die Integration speichert Credential-ID, COSE-Public-Key, Signaturzähler und Geräteinformationen in `.storage/passkey_fido2_auth.credentials`. Beim Update importiert sie Zugangsdaten aus `.storage/passkey_auth.credentials`. Sichere den `.storage`-Ordner wie den übrigen Home-Assistant-Datenbestand.
- Ein Passkey ist an seine RP-ID gebunden. Nach einer Änderung des Hostnamens oder der RP-ID können bestehende Schlüssel unbrauchbar werden. Registriere daher einen Ersatzschlüssel, bevor du deine URL änderst.
- Behalte eine funktionierende Passwortanmeldung und mindestens einen zweiten Authenticator, bevor du einen Schlüssel entfernst oder austauschst.
- `require_user_verification` ist standardmäßig deaktiviert, damit YubiKeys funktionieren, die nur eine Berührung erfordern. Aktiviere die Option, wenn Browser oder Authenticator zusätzlich eine PIN oder Biometrie verlangen sollen.

## Entwicklung und Tests

Dieses Repository folgt dem Integrationsschema von [`seb5594/hass-workflows`](https://github.com/seb5594/hass-workflows):

- `.github/tests/` enthält schnelle Unit- und Repository-Vertragstests.
- `.github/ha_tests/` enthält Tests mit einem echten Home-Assistant-Core.
- `.github/workflows/compat.yml` prüft unterstützte Home-Assistant-Versionen ab der Mindestversion in `hacs.json` und aktualisiert nach erfolgreichen Standard-Branch-Läufen die verifizierte Mindestversion.
- `.github/workflows/ci.yml` delegiert Linting, HACS-Prüfungen, Paketbau, Releases und die Aktualisierung der README-Badges an die gemeinsame Workflow-Engine.

Der Compatibility-Workflow führt beide Testsuiten für seine Home-Assistant-Matrix aus. Für lokale pytest-Läufe werden die Entwicklungsabhängigkeiten und die in `manifest.json` deklarierten Pakete benötigt. Mit dem Kompatibilitäts-Runner der Workflow-Engine kannst du gezielt eine bestimmte Home-Assistant-Version prüfen.

## Lizenz und Mitwirkende

MIT-lizenziert. Entwickelt und betreut von [Sebastian Schmidt (@seb5594)](https://github.com/seb5594).

> Passkey-Unterstützung von [seb5594](https://github.com/seb5594).
