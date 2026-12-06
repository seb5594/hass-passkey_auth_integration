# Home Assistant Passkey Auth

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2021.10.0%2B-18BCF2.svg)](https://www.home-assistant.io/)
[![WebAuthn](https://img.shields.io/badge/Authentifizierung-WebAuthn%20%2F%20FIDO2-84bd00.svg)](https://www.w3.org/TR/webauthn-2/)
[![Lizenz: MIT](https://img.shields.io/badge/Lizenz-MIT-green.svg)](LICENSE)
[![Vorabversion Dev-Build 31](https://img.shields.io/badge/Vorabversion-Dev--Build%2031%20%7C%202026.12.06.6-E69500.svg)](https://github.com/seb5594/hass-passkey_fido2_auth_integration/releases)

> **Vorabversion · Dev-Build 31: `2026.12.06.6`**

> Passwortloses Anmelden bei Home Assistant mit WebAuthn-Passkeys und FIDO2-Sicherheitsschlüsseln. Die Integration ergänzt einen nativen Home-Assistant-Authentifizierungsanbieter. Der eingebaute Anbieter für Benutzername und Passwort bleibt als Fallback erhalten.

> Passkey-Unterstützung von [seb5594](https://github.com/seb5594).

**Dokumentation:** [Deutsch](README.de.md) · [English](README.md)

Der Einrichtungsablauf der Integration, Dienste, Passkey-Verwaltung und Passkey-Anmeldeseite sind in allen 65 Sprachcodes verfügbar, die Home Assistant Core derzeit aufführt. Die ergänzten Texte wurden maschinell übersetzt und können noch sprachliche Fehler enthalten.

## Funktionen

- Nativer Home-Assistant-`AuthProvider` mit einem eigenen Passkey-Anmeldeablauf.
- Unterstützt Plattform-Passkeys (zum Beispiel Face ID, Touch ID, Android und Windows Hello) sowie WebAuthn-fähige Sicherheitsschlüssel wie YubiKeys über USB oder NFC.
- Unterstützt Passkeys in Bitwarden. Wähle bei Registrierung oder Anmeldung Bitwarden in der Browser- oder Systemabfrage aus. Prüfe Bitwardens ausgeschlossene Domains, falls dort kein Passkey angeboten wird.
- Bietet in den Integrationsoptionen eine Auswahl zwischen allen auffindbaren Passkeys und ausschließlich externen Sicherheitsschlüsseln. Die Benutzerverifikation ist standardmäßig optional, damit Schlüssel ohne FIDO2-PIN per Berührung funktionieren können.
- Erhält die normale Home-Assistant-Anmeldung mit Benutzername und Passwort.
- Speichert registrierte Zugangsdaten in Home Assistants `.storage`-Verzeichnis. Sie können über Integrationsdienste aufgelistet und widerrufen werden.
- Verwendet einmalige, kurzlebige Challenges und prüft WebAuthn-Antworten serverseitig.

## Voraussetzungen

- Home Assistant **2021.10.0 oder neuer** (niedrigste bestandene Version in der rückwärts gerichteten Kompatibilitätsprüfung).
- Die Übergabe von S256-PKCE über die dedizierte Passkey-Seite erfordert Home Assistant Core **2026.10.0 oder neuer**. Die Einschränkung bei der Auswahl des Providers auf `/auth/authorize` unter Core 2026.12.0 wird weiter unten beschrieben.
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

## Zulässige Passkey-Arten auswählen

Öffne in der Integration **Optionen**, um zwischen **Alle Passkeys und Sicherheitsschlüssel** und **Nur externe Sicherheitsschlüssel** zu wählen. Standardmäßig sind alle Passkeys erlaubt. Bei der Registrierung werden auffindbare Anmeldedaten verlangt. Die Anmeldung verwendet eine Passkey-Abfrage, über die Browser und Betriebssysteme Bitwarden und andere Passkey-Anbieter anbieten können. Registriere dafür einen eigenen Passkey in Bitwarden für deine Home-Assistant-Domain. Ein YubiKey-Credential kann nicht von Bitwarden verwendet werden, sofern es nicht dort registriert wurde.

Die Option für externe Schlüssel fordert plattformübergreifende Authenticatoren an und lehnt Antworten ab, die der Browser als Plattform-Authenticator meldet. Ältere, nicht auffindbare Sicherheitsschlüssel bleiben in diesem Modus nutzbar. Ein Smartphone mit QR-Übergabe kann ebenfalls als plattformübergreifend gelten. Der vom Browser gemeldete Typ ist keine kryptografische Hardwareattestierung. Welche Anbieter im WebAuthn-Dialog erscheinen, hängt weiterhin von Browser und Betriebssystem ab.

## Passkey in der Companion App registrieren

Melde dich in der Home-Assistant-Companion-App an und öffne in der Seitenleiste **Passkeys**. Gib dem Schlüssel einen leicht erkennbaren Namen und tippe auf **Passkey hinzufügen**. Wenn der Browser fragt, wo der Passkey gespeichert werden soll, wähle Bitwarden, den integrierten Passkey-Manager deines Geräts oder einen Sicherheitsschlüssel. Bitwarden beschreibt unterstützte Plattformen und die Einrichtung in der Anleitung [Passkeys speichern und automatisch ausfüllen](https://bitwarden.com/help/storing-passkeys/).

Das Seitenleisten-Panel **Passkeys** zeigt nur Passkeys des aktuell angemeldeten Home-Assistant-Benutzers. Du kannst Einträge dort auch entfernen. Home Assistant stellt keine öffentliche Integrations-API bereit, um Passkey-Verwaltung in **Profil → Sicherheit** einzubauen. Passkeys werden deshalb in diesem Panel verwaltet; die optionale MFA-Anmeldung erscheint separat in den nativen Sicherheitseinstellungen.

Das Passkeys-Panel und die Passkey-Anmeldeseite enthalten vollständige Texte für alle 65 Sprachcodes, die Home Assistant Core derzeit aufführt. Die neu ergänzten Übersetzungen wurden maschinell erstellt und sollten von Muttersprachlern geprüft werden.

Die Integration stellt unter `/.well-known/assetlinks.json` die Digital-Asset-Links für die Signaturzertifikate der offiziellen Android-Companion-App bereit. Zusätzlich muss die Companion App WebAuthn in ihrem eingebetteten WebView aktivieren. App-Versionen ohne diese Unterstützung benötigen weiterhin einen Systembrowser wie Chrome. WebView-Passkeys setzen voraus, dass die RP-Domain diese Datei direkt über HTTPS ausliefert.

## Mit einem Passkey anmelden

Core liefert `/auth/authorize` aus einer eigenen statischen Vorlage aus und lädt dort normale Frontend-Module von Integrationen nicht. Deshalb ergänzt die Integration diese Antwort über einen lokalen Routen-Hook um eine kleine Brücke. Wenn du **Passkey** auswählst, startet WebAuthn direkt aus diesem Klick und erhält OAuth- und PKCE-Parameter. Der zusätzliche Klick auf der Passkey-Seite ist normalerweise nicht mehr nötig. Wenn die Browseraktivierung abläuft, der Vorgang fehlschlägt oder Core den Hook ändert, bleibt die dedizierte Passkey-Seite unten als Rückfallmöglichkeit verfügbar. Der Hook verwendet Core's privaten Aiohttp-Routenhandler; eine zukünftige Core-Änderung kann den automatischen Start daher deaktivieren, ohne die direkte Seite zu entfernen.

Wenn die Weiterleitung nicht verfügbar ist, öffne die Passkey-Seite direkt:

`https://<dein-home-assistant-host>/auth/passkey_fido2_auth`

Speichere diese Adresse auf jedem Gerät als Lesezeichen. Die Seite behält ihre eigene Schaltfläche **Mit Passkey fortfahren** und übergibt ein erfolgreiches Ergebnis an Home Assistants normalen Anmeldeablauf. Der Home-Assistant-Passwortanbieter bleibt auf der üblichen Anmeldeseite verfügbar.

Wenn eine App den normalen OAuth-Ablauf unter `/auth/authorize?…` startet, ersetze nur `/auth/authorize` durch `/auth/passkey_fido2_auth` und behalte die gesamte Query-Zeichenfolge bei. Die Passkey-Seite erhält `client_id`, `redirect_uri`, `state` und PKCE und kehrt nach der Anmeldung zum ursprünglichen Callback zurück. Für die Systemabfrage in der Companion App muss deren eingebettetes WebView WebAuthn unterstützen.

WebAuthn benötigt einen sicheren Kontext. Wenn dein Browser oder das eingebettete WebView der Android-Companion-App WebAuthn als nicht verfügbar meldet, öffne dieselbe Adresse in einem aktuellen Systembrowser wie Chrome oder Safari.

## Passkey als zweite Anmeldestufe (MFA)

Wenn du zusätzlich zum Passwort eine zweite Anmeldestufe möchtest, kannst du Passkey-WebAuthn als MFA für den eingebauten Home-Assistant-Passwortanbieter aktivieren. Der Compatibility-Workflow prüft die MFA-Einrichtung und den Passwortanmeldeablauf für jeden verfügbaren monatlichen Core-Release innerhalb des gleitenden Fünfjahreszeitraums. Zusätzlich wird die Bridge für `/auth/authorize` direkt gegen die tatsächliche Core-Route getestet.

1. Melde dich mit Benutzername und Passwort an und registriere zuerst mindestens einen Passkey im Seitenleisten-Panel **Passkeys**.
2. Öffne **Profil → Sicherheit → Multi-Faktor-Authentifizierung**.
3. Aktiviere **Passkey / WebAuthn**. Home Assistant prüft dabei, dass für dein Konto bereits ein Passkey registriert ist.
4. Melde dich ab und wieder an. Nach dem Passwort fragt Home Assistants MFA-Ablauf nach dem Passkey. Wenn du mehrere MFA-Methoden aktiviert hast, wähle **Passkey / WebAuthn**.

Der Passkey-Dialog startet direkt auf Home Assistants Autorisierungsseite. Beim Abbrechen bleibt diese Anmeldung geöffnet; du kannst den Passkey erneut versuchen oder eine andere aktivierte MFA-Methode auswählen. Der separate passwortlose **Passkey**-Anbieter bleibt zusätzlich verfügbar.

**Technischer Hinweis:** Core stellt das MFA-Modulprotokoll im gesamten unterstützten Fünfjahreszeitraum bereit, bietet benutzerdefinierten Integrationen aber keine öffentliche Registrierungs-API. Die Integration registriert ihr MFA-Modul deshalb im vorhandenen Core-Manager und ergänzt die WebAuthn-Schaltfläche auf `/auth/authorize`. Ältere Core-Versionen verwenden für MFA-Schemas `voluptuous`, neuere `probatio`; die Integration wählt die jeweils verfügbare Core-Implementierung. Home Assistant Core validiert Manifest-Versionen als Kalender- oder semantische Versionen. Ein PEP-440-Suffix wie `.dev` verhindert deshalb, dass ältere Core-Versionen die Integration laden. Dev-Builds behalten eine numerische Manifest-Version und werden stattdessen auf GitHub als Vorabversion markiert. Die Registrierung und die Bridge der Autorisierungsseite nutzen interne Core-Schnittstellen. Deshalb prüft die monatliche Matrix den nativen MFA-Ablauf und den normalen Loginpfad für jede Zielversion. Siehe Core [`mfa_modules`](https://github.com/home-assistant/core/blob/2021.11.5/homeassistant/auth/mfa_modules/__init__.py), [`loader`](https://github.com/home-assistant/core/blob/2021.11.5/homeassistant/loader.py) und [`login_flow`](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/auth/login_flow.py).

Die native MFA-Auswahl und ihr Einrichtungsdialog verwenden den Übersetzungsnamensraum `auth` von Home Assistant Core. Core bietet benutzerdefinierten MFA-Modulen derzeit keine öffentliche Möglichkeit, eigene Texte zu diesem Namensraum beizusteuern. Diese Core-Ansicht ist deshalb nicht Teil der 65 Integration-Sprachen.

Aktive Passkey-MFA muss in **Profil → Sicherheit** für alle Benutzer deaktiviert werden, bevor du die Integration entfernst oder ihre Konfiguration neu lädst. Solange MFA aktiv ist, verhindert die Integration auch das Entfernen des letzten registrierten Passkeys dieses Benutzers. Halte mindestens eine weitere MFA-Methode, zum Beispiel TOTP, und einen angemeldeten Wiederherstellungszugang bereit, falls ein Passkey verloren geht.

## Dienste

| Dienst | Felder | Beschreibung |
| --- | --- | --- |
| `passkey_fido2_auth.list_credentials` | Optionales `user_id` | Liefert öffentliche Metadaten registrierter Zugangsdaten. Das gespeicherte öffentliche Schlüsselmaterial ist nicht enthalten. Ohne Benutzer-ID werden Zugangsdaten aller Benutzer ausgegeben. |
| `passkey_fido2_auth.revoke_credential` | Erforderliche `credential_id` | Löscht die Zugangsdaten mit dieser ID. |

Die authentifizierte HTTP-API stellt außerdem Endpunkte für Registrierungsoptionen, Registrierungsprüfung und die Liste des aktuellen Benutzers unter `/api/passkey_fido2_auth/` bereit. Die Anmeldeseite und der Endpunkt für Anmeldeoptionen sind nicht authentifiziert, damit der Browser WebAuthn starten kann, bevor eine Home-Assistant-Sitzung besteht. Solange keine Passkeys registriert sind, gibt der Endpunkt keine Optionen zurück.

## Sicherheit und Betrieb

- Home Assistant prüft Challenge, Origin, RP-ID, Signatur und Authenticator-Antwort auf dem Server.
- Registrierungs- und Anmelde-Challenges sind zufällig, einmalig verwendbar und laufen nach 120 Sekunden ab.
- Die Integration speichert Credential-ID, COSE-Public-Key, Signaturzähler und Geräteinformationen in `.storage/passkey_fido2_auth.credentials`. Sichere den `.storage`-Ordner wie den übrigen Home-Assistant-Datenbestand.
- Ein Passkey ist an seine RP-ID gebunden. Nach einer Änderung des Hostnamens oder der RP-ID können bestehende Schlüssel unbrauchbar werden. Registriere daher einen Ersatzschlüssel, bevor du deine URL änderst.
- Behalte eine funktionierende Passwortanmeldung und mindestens einen zweiten Authenticator, bevor du einen Schlüssel entfernst oder austauschst.
- `require_user_verification` ist standardmäßig deaktiviert, damit YubiKeys funktionieren, die nur eine Berührung erfordern. Aktiviere die Option, wenn Browser oder Authenticator zusätzlich eine PIN oder Biometrie verlangen sollen.

## Entwicklung und Tests

Dieses Repository folgt dem Integrationsschema von [`seb5594/hass-workflows`](https://github.com/seb5594/hass-workflows):

- `.github/tests/` enthält schnelle Unit- und Repository-Vertragstests.
- `.github/ha_tests/` enthält Tests mit einem echten Home-Assistant-Core.
- `.github/tests_support/` enthält gemeinsame Mess- und Testhilfen beider Test-Suiten.
- `.github/workflows/compat.yml` prüft den jeweils neuesten stabilen Core-Release jedes verfügbaren Monats in einem gleitenden Fünfjahreszeitraum. Auf dem Standard-Branch testet der Workflow anschließend ältere Monate einzeln bis zum ersten fehlgeschlagenen Release und aktualisiert die verifizierte Mindestversion.
- `.github/workflows/ci.yml` delegiert Linting, HACS-Prüfungen, Paketbau, Releases und die Aktualisierung der README-Badges an die gemeinsame Workflow-Engine.

Der Compatibility-Workflow führt beide Testsuiten für seine Home-Assistant-Matrix aus. Für lokale pytest-Läufe werden die Entwicklungsabhängigkeiten und die in `manifest.json` deklarierten Pakete benötigt. Mit dem Kompatibilitäts-Runner der Workflow-Engine kannst du gezielt eine bestimmte Home-Assistant-Version prüfen.

## Lizenz und Mitwirkende

MIT-lizenziert. Entwickelt und betreut von [Sebastian Schmidt (@seb5594)](https://github.com/seb5594).

> Passkey-Unterstützung von [seb5594](https://github.com/seb5594).
