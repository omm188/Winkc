# Security Policy

## Supported Versions

Only the latest minor release line receives security fixes and build updates:

| Version | Supported |
| ------- | --------- |
| `v1.3.x` | :white_check_mark: Supported |
| `< v1.3.0` | :x: Unsupported — please upgrade to the latest release |

---

## Privacy & Zero-Storage Security Guarantees

**Winkc** is engineered as a strictly offline, zero-storage desktop utility:

- **100% Local Processing:** All document conversions, PDF edits, compression, page organization, and `AES-256` encryption/decryption execute locally on your Windows machine.
- **No Telemetry or Cloud Uploads:** Files are never transmitted over the network. The frontend UI (`ui.html`) contains zero external CDN scripts, stylesheets, or tracking pixels.
- **In-Memory & Ephemeral Handling:** Pillow image transforms, pandas tabular conversions, and PyMuPDF / `pypdf` PDF workflows operate directly in RAM (`io.BytesIO`). External CLI engines (`pypandoc`, `ffmpeg`) execute strictly inside short-lived temporary directories (`tempfile.TemporaryDirectory`) that are cleaned up immediately after processing.
- **No Persistent Output History:** Winkc never maintains a background document database or saved conversion history. Outputs are written only to the path you explicitly pick in the Windows Save dialog, and password fields are cleared immediately after security operations complete.
- **Updater Transport:** The only outbound network requests initiated by Winkc are explicit or startup version checks against `https://api.github.com/repos/omm188/Winkc/releases/latest` and downloading the matching `Winkc.exe` release asset from GitHub Releases when requested by the user.

---

## Verifiable CI Build Provenance

All official binaries distributed through [GitHub Releases](https://github.com/omm188/Winkc/releases) are built transparently from tagged commits using GitHub Actions:

- **Workflow Definition:** [`.github/workflows/build.yml`](.github/workflows/build.yml)
- **Runner Environment:** Clean, ephemeral Microsoft-hosted `windows-latest` runners
- **Signing Governance:** No private keys, `.pfx`, or `.cer` certificates exist in this repository or on developer machines. Unsigned CI artifacts (`winkc-unsigned`) and tagged release binaries are structured for HSM-backed **SignPath Foundation** Authenticode code signing.

---

## Reporting a Vulnerability

Please **do not open public GitHub issues** for undisclosed security vulnerabilities (such as arbitrary file write bugs, path traversal, updater hijacking, WebView2 script injection, or PDF parser exploits).

Instead, report vulnerabilities privately:

1. Open a private report via **[GitHub Security Advisories](https://github.com/omm188/Winkc/security/advisories/new)** on `omm188/Winkc`.
2. Include:
   - The Winkc version (`v1.3.x` or commit SHA) and Windows version (Windows 10/11)
   - A clear description of the vulnerability and potential impact
   - Minimal reproduction steps or a proof-of-concept file
3. You should expect an initial acknowledgment within **72 hours**, followed by coordinated triage, remediation, and disclosure once a patched release is available.
