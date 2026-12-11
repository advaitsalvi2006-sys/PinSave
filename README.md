# PinSave

PinSave is a modern, beginner-friendly, Pinterest-inspired web application built with Flask. It gives users a
clean way to validate Pinterest Pin links and to download media **only** from a source they own or are explicitly
authorized to use.

PinSave deliberately does **not** scrape Pinterest, extract Pinterest-hosted videos, bypass logins, bypass
anti-bot protections, or use unauthorized downloader APIs. When a Pinterest link is submitted, the app validates the
URL and offers an **Open Original Pin** button so the user can continue on Pinterest's own site.

## Features

- Premium, responsive red-and-white interface that works on mobile, tablet and desktop.
- Pinterest Pin URL validation for `pinterest.com/pin/...`, `www.pinterest.com/pin/...` and `pin.it` short links.
- Frontend and backend validation with friendly, non-technical error messages.
- Clear status interface with **Ready**, **Validating**, **Downloading**, **Completed** and **Failed** states.
- Real progress indicator — shown only when the actual content length is known (no fake progress).
- Authorized direct-media workflow with an HTTPS-only, operator-configured domain allow-list.
- SSRF protections: no IP-literal URLs, no private/loopback/link-local addresses, and every redirect target is
  re-validated before it is followed.
- Safe temporary file handling, file-size limits, connect/read/total timeouts and secure filename handling.
- No invented video titles, thumbnails, durations or metadata for Pinterest links.

## Technology Stack

- Python 3.10+
- Flask 3.x
- HTML5
- CSS3
- Vanilla JavaScript
- Python standard library (`http.client`, `ssl`, `socket`, `ipaddress`) for the hardened media client

No React, Next.js, Node.js or other frameworks are used.

## Installation

### 1. Clone or open the project

```bash
cd PinSave
```

### 2. Create and activate the virtual environment

If the `venv` folder already exists, simply activate it:

```powershell
venv\Scripts\activate
```

On macOS / Linux:

```bash
source venv/bin/activate
```

To create it from scratch (only if it does not exist yet):

```bash
python -m venv venv
```

### 3. Install the dependencies

```bash
pip install -r requirements.txt
```

## How to Run the Application

```bash
python app.py
```

Then open **http://127.0.0.1:5000** (or **http://localhost:5000**) in your browser.

Stop the server with `Ctrl + C`.

Alternative, using the Flask CLI:

```bash
flask --app app run
```

For auto-reload while developing (development only):

```bash
set FLASK_DEBUG=1
python app.py
```

## Project Structure

```text
PinSave/
│
├── app.py                 # Flask app, URL validation, SSRF-safe media client, download endpoints
├── requirements.txt       # Python dependencies
├── README.md              # This guide
├── .gitignore             # Virtual environment, caches and local files
│
├── templates/
│   └── index.html         # Homepage markup (hero, how it works, about, FAQ, footer)
│
└── static/
    ├── css/
    │   └── style.css      # Responsive premium theme
    └── js/
        └── script.js      # Client-side validation, status UI and download flow
```

## Usage

1. **Analyze a Pin** — paste a link such as `https://www.pinterest.com/pin/123456789012345678/` or a `pin.it`
   short link into the hero form and select **Analyze Pin**. A confirmation card appears with an
   **Open Original Pin** button.
2. **Authorized download** — scroll to **Download from a media source you own**, paste a direct HTTPS media URL that
   belongs to a host you are allowed to download from, and select **Check Media**.
3. **Download** — when the file details and preview appear, select **Download File**. The status panel moves through
   Validating → Downloading → Completed, and the progress bar appears only when the real file size is known.

### Configuring authorized media domains

Downloads are limited to domains listed in the `PINSAVE_ALLOWED_MEDIA_DOMAINS` environment variable (comma
separated). The default value is `media.w3.org`, which hosts public sample media and is useful for trying the app
out.

PowerShell:

```powershell
$env:PINSAVE_ALLOWED_MEDIA_DOMAINS = "media.w3.org,your-own-domain.com"
python app.py
```

macOS / Linux:

```bash
export PINSAVE_ALLOWED_MEDIA_DOMAINS="media.w3.org,your-own-domain.com"
python app.py
```

Subdomains of an allowed domain are accepted (for example `cdn.your-own-domain.com`). IP addresses are never
accepted, and setting the variable to an empty value disables direct downloads entirely.

### Optional settings

| Environment variable               | Default | Description                                            |
| ---------------------------------- | ------- | ------------------------------------------------------ |
| `PINSAVE_ALLOWED_MEDIA_DOMAINS`    | `media.w3.org` | Comma-separated allow-list of authorized media hosts. |
| `PINSAVE_MAX_DOWNLOAD_MB`          | `100`   | Maximum download size in megabytes.                    |
| `PINSAVE_CONNECT_TIMEOUT`          | `10`    | Connection timeout in seconds.                         |
| `PINSAVE_READ_TIMEOUT`             | `30`    | Socket read timeout in seconds.                        |
| `PINSAVE_TOTAL_TIMEOUT`            | `120`   | Maximum total time for one download.                   |
| `PINSAVE_MAX_REDIRECTS`            | `3`     | Maximum number of safe redirects that are followed.    |
| `PINSAVE_DOWNLOAD_TTL_SECONDS`      | `3600`  | How long a prepared download stays available.          |
| `PORT`                             | `5000`  | Port used by `python app.py`.                          |

### API endpoints

| Method | Endpoint                 | Purpose                                                     |
| ------ | ------------------------ | ----------------------------------------------------------- |
| `GET`  | `/`                      | Homepage.                                                    |
| `POST` | `/api/validate-pin`      | Validates a Pinterest Pin or `pin.it` URL. Body: `{"url": "..."}`. |
| `POST` | `/api/media/metadata`    | Validates an authorized media URL and returns file details. |
| `POST` | `/api/media/download`    | Downloads an authorized file to a safe temporary location.  |
| `GET`  | `/api/media/files/<id>`  | Delivers a prepared temporary file to the browser exactly once. |

## Copyright and Permission Disclaimer

PinSave is an independent project and is **not affiliated with, endorsed by, or sponsored by Pinterest**. All
trademarks, including "Pinterest", belong to their respective owners.

Only download media that you own, created, or have explicit permission to download. Respect copyright law, creator
rights, privacy, and the terms of service of the site hosting the original content. The responsibility for every
download performed through your deployment of PinSave rests with the person operating it and the person using it.

## Current Limitations

- Pinterest links are **validated only**. PinSave cannot and will not extract Pinterest-hosted videos.
- `pin.it` short links are validated but not resolved by the server, so no redirect target is fetched or previewed.
- Direct downloads only work for hosts on the configured allow-list, over HTTPS, using standard ports.
- Video previews are shown for browser-friendly formats (`video/mp4`, `video/webm`, `video/ogg`, `video/x-m4v`).
  Other media types show file details only.
- Progress is hidden when the source server does not report a content length — PinSave never simulates progress.
- Downloads are temporary: the server stores the file in a private temporary directory, serves it once, and then
  deletes it.
- There is no user account, history, search or storage feature; this project focuses on a small, honest workflow.

## License

This project is provided for educational and personal use. Add your own license file if you plan to distribute it.
