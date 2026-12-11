(function () {
    "use strict";

    document.documentElement.classList.add("js");

    var revealItems = document.querySelectorAll(".reveal");

    function revealAll() {
        Array.prototype.forEach.call(revealItems, function (item) {
            item.classList.add("is-visible");
        });
    }

    window.addEventListener("error", revealAll);
    window.addEventListener("unhandledrejection", revealAll);

    var STATUS_LABELS = {
        ready: "Ready to check",
        validating: "Checking your video",
        downloading: "Saving your file",
        completed: "Download complete",
        failed: "Needs attention"
    };

    var pinForm = document.getElementById("pin-form");
    var pinUrlInput = document.getElementById("pin-url");
    var pinFormMessage = document.getElementById("pin-form-message");
    var getVideoButton = document.getElementById("get-video-button");
    var pinResult = document.getElementById("pin-result");
    var pinResultTitle = document.getElementById("pin-result-title");
    var pinResultUrl = document.getElementById("pin-result-url");
    var pinStatusBadge = document.getElementById("pin-status-badge");
    var openPinButton = document.getElementById("open-pin-button");
    var copyPinButton = document.getElementById("copy-pin-button");
    var copyFeedback = document.getElementById("copy-feedback");

    var mediaForm = document.getElementById("media-form");
    var mediaUrlInput = document.getElementById("media-url");
    var mediaFormMessage = document.getElementById("media-form-message");
    var mediaCheckButton = document.getElementById("media-check-button");
    var downloadButton = document.getElementById("download-button");
    var mediaPreview = document.getElementById("media-preview");
    var mediaVideo = document.getElementById("media-video");
    var previewMedia = document.getElementById("preview-media");
    var mediaFilename = document.getElementById("media-filename");
    var mediaType = document.getElementById("media-type");
    var mediaSize = document.getElementById("media-size");

    var statusPanel = document.getElementById("status-panel");
    var statusLabel = document.getElementById("status-label");
    var statusDetail = document.getElementById("status-detail");
    var progressTrack = document.getElementById("progress-track");
    var progressBar = document.getElementById("progress-bar");

    var navToggle = document.querySelector(".nav-toggle");
    var primaryNav = document.getElementById("primary-navigation");
    var currentMedia = null;

    function setStatus(state, detail) {
        if (!statusPanel || !statusLabel || !statusDetail) {
            return;
        }
        statusPanel.dataset.state = state;
        statusPanel.setAttribute(
            "aria-busy",
            state === "validating" || state === "downloading" ? "true" : "false"
        );
        statusLabel.textContent = STATUS_LABELS[state] || STATUS_LABELS.ready;
        statusDetail.textContent = detail || "";
    }

    function setProgress(percent) {
        if (!progressTrack || !progressBar) {
            return;
        }
        if (typeof percent !== "number" || !isFinite(percent)) {
            progressTrack.hidden = true;
            progressBar.style.width = "0%";
            progressBar.setAttribute("aria-valuenow", "0");
            progressBar.setAttribute("aria-valuetext", "0%");
            return;
        }
        var value = Math.min(100, Math.max(0, Math.round(percent)));
        progressTrack.hidden = false;
        progressBar.style.width = value + "%";
        progressBar.setAttribute("aria-valuenow", String(value));
        progressBar.setAttribute("aria-valuetext", value + "%");
    }

    function setLoading(button, isLoading) {
        if (!button) {
            return;
        }
        button.classList.toggle("is-loading", isLoading);
        button.disabled = isLoading;
        button.setAttribute("aria-busy", isLoading ? "true" : "false");
    }

    function showMessage(element, text, variant) {
        if (!element) {
            return;
        }
        element.textContent = text || "";
        element.classList.remove("is-error", "is-success");
        if (variant === "error") {
            element.classList.add("is-error");
        } else if (variant === "success") {
            element.classList.add("is-success");
        }
    }

    function formatBytes(bytes) {
        if (typeof bytes !== "number" || isNaN(bytes) || bytes < 0) {
            return "Unknown";
        }
        if (bytes < 1024) {
            return bytes + " B";
        }
        var units = ["KB", "MB", "GB", "TB"];
        var value = bytes / 1024;
        var unitIndex = 0;
        while (value >= 1024 && unitIndex < units.length - 1) {
            value /= 1024;
            unitIndex += 1;
        }
        return value.toFixed(value >= 10 ? 0 : 1) + " " + units[unitIndex];
    }

    function friendlyError(error, context) {
        var code = error && error.code ? error.code : "";
        var pinMessages = {
            empty_url: "Paste a Pinterest video link to continue.",
            malformed_url: "That link does not look quite right. Check it and try again.",
            unsupported_scheme: "Use an http:// or https:// Pinterest link.",
            unsupported_domain: "Please use a Pinterest Pin or pin.it link.",
            malformed_pin_url: "Please paste a Pinterest Pin link, such as https://www.pinterest.com/pin/123456789012345678/.",
            malformed_short_link: "Please paste a pin.it short link, such as https://pin.it/AbCd12."
        };
        var mediaMessages = {
            empty_url: "Paste an authorized direct video link to continue.",
            malformed_url: "That media link does not look quite right. Check it and try again.",
            insecure_scheme: "Use a secure HTTPS link for authorized media.",
            invalid_hostname: "That media host name is not valid.",
            blocked_address: "For your security, links to local or private networks cannot be downloaded.",
            invalid_path: "That media link contains an unsafe path.",
            no_authorized_sources: "Direct media downloads are not currently available on this site.",
            domain_not_allowed: "This media host is not approved for downloads on this site.",
            dns_error: "We could not find that media host. Check the link and try again.",
            connection_failed: "We could not connect to that media host. Please try again.",
            invalid_redirect: "The media source returned an invalid response. Please try another link.",
            too_many_redirects: "The media source redirected too many times. Please use a direct link.",
            unsafe_redirect: "The media source redirected to a link that is not approved.",
            not_found: "That media file could not be found.",
            access_denied: "The media source did not allow access to that file.",
            rate_limited: "The media source is busy right now. Please try again later.",
            upstream_error: "The media source could not provide that file right now.",
            unsupported_media_type: "That link does not point to a supported media file.",
            missing_content_type: "The media source did not provide enough information to prepare the file.",
            file_too_large: "That file is larger than the download limit for this site.",
            download_timeout: "The download took too long and was stopped. Please try again.",
            download_failed: "The download was interrupted. Please try again.",
            download_expired: "That prepared download expired. Please start it again."
        };
        var sharedMessages = {
            invalid_request: "We could not read that request. Please refresh and try again.",
            invalid_json: "We could not read that request. Please refresh and try again.",
            server_error: "Something went wrong on our side. Please try again in a moment.",
            request_timeout: "This request took too long. Please try again.",
            network_error: "We couldn't reach PinSave. Check your connection and try again."
        };
        var messages = context === "media" ? mediaMessages : pinMessages;
        if (sharedMessages[code]) {
            return sharedMessages[code];
        }
        if (messages[code]) {
            return messages[code];
        }
        return context === "media"
            ? "We could not prepare that media file. Please check the link and try again."
            : "We could not check that Pinterest link. Please try again.";
    }

    function createApiError(message, code) {
        var error = new Error(message || "The request could not be completed.");
        error.code = code || "request_failed";
        return error;
    }

    async function requestJson(endpoint, body, timeoutMilliseconds) {
        var controller = null;
        var timeoutId = null;
        if (typeof AbortController !== "undefined") {
            controller = new AbortController();
            timeoutId = window.setTimeout(function () {
                controller.abort();
            }, timeoutMilliseconds || 130000);
        }

        try {
            var response = await fetch(endpoint, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "Accept": "application/json"
                },
                body: JSON.stringify(body),
                signal: controller ? controller.signal : undefined
            });

            var payload = null;
            try {
                payload = await response.json();
            } catch (error) {
                payload = null;
            }

            if (!response.ok || !payload || payload.ok === false) {
                throw createApiError(payload && payload.error, payload && payload.code);
            }
            return payload;
        } catch (error) {
            if (error && error.code) {
                throw error;
            }
            if (error && error.name === "AbortError") {
                throw createApiError("This request took too long.", "request_timeout");
            }
            throw createApiError("We couldn't reach PinSave.", "network_error");
        } finally {
            if (timeoutId !== null) {
                window.clearTimeout(timeoutId);
            }
        }
    }

    function validatePinterestInput(rawValue) {
        var value = (rawValue || "").trim();
        if (!value) {
            return { valid: false, message: "Paste a Pinterest video link to continue." };
        }
        if (value.startsWith("//")) {
            value = "https:" + value;
        } else if (!/^https?:\/\//i.test(value)) {
            return { valid: false, message: "Include https:// before the Pinterest link." };
        }

        var parsed;
        try {
            parsed = new URL(value);
        } catch (error) {
            return { valid: false, message: "That does not look like a complete link. Check it and try again." };
        }

        if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
            return { valid: false, message: "Use an http:// or https:// Pinterest link." };
        }
        if (parsed.username || parsed.password) {
            return { valid: false, message: "That link is malformed. Check it and try again." };
        }
        if (parsed.port && parsed.port !== "80" && parsed.port !== "443") {
            return { valid: false, message: "That Pinterest link uses an unsupported port." };
        }
        return { valid: true, value: value };
    }

    function scrollToResult() {
        if (!pinResult || !pinResultTitle) {
            return;
        }
        var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        window.requestAnimationFrame(function () {
            pinResult.scrollIntoView({
                behavior: reduceMotion ? "auto" : "smooth",
                block: "center"
            });
            pinResultTitle.focus({ preventScroll: true });
        });
    }

    async function copyText(value) {
        if (navigator.clipboard && window.isSecureContext) {
            await navigator.clipboard.writeText(value);
            return;
        }
        var helper = document.createElement("textarea");
        helper.value = value;
        helper.setAttribute("readonly", "");
        helper.style.position = "fixed";
        helper.style.opacity = "0";
        document.body.appendChild(helper);
        helper.select();
        var copied = document.execCommand("copy");
        helper.remove();
        if (!copied) {
            throw new Error("Copy was not available.");
        }
    }

    if (pinForm) {
        pinForm.addEventListener("submit", async function (event) {
            event.preventDefault();

            var originalValue = pinUrlInput.value.trim();
            var validation = validatePinterestInput(originalValue);
            pinUrlInput.setAttribute("aria-invalid", validation.valid ? "false" : "true");

            if (!validation.valid) {
                showMessage(pinFormMessage, validation.message, "error");
                if (pinResult) {
                    pinResult.hidden = true;
                }
                pinUrlInput.focus();
                return;
            }

            setLoading(getVideoButton, true);
            showMessage(pinFormMessage, "Checking your Pinterest link…", "");

            try {
                var payload = await requestJson(
                    pinForm.dataset.validateEndpoint,
                    { url: validation.value },
                    30000
                );
                if (pinUrlInput.value.trim() !== originalValue) {
                    showMessage(pinFormMessage, "The link changed. Check the new link when you are ready.", "");
                    return;
                }
                pinResultUrl.textContent = payload.url;
                pinResultUrl.href = payload.url;
                openPinButton.href = payload.url;
                pinStatusBadge.textContent = payload.type === "short_link" ? "Short link recognized" : "Pin link recognized";
                pinResult.hidden = false;
                showMessage(pinFormMessage, "Your Pinterest link is ready.", "success");
                scrollToResult();
            } catch (error) {
                if (pinUrlInput.value.trim() !== originalValue) {
                    return;
                }
                if (pinResult) {
                    pinResult.hidden = true;
                }
                showMessage(pinFormMessage, friendlyError(error, "pin"), "error");
            } finally {
                setLoading(getVideoButton, false);
            }
        });
    }

    if (pinUrlInput) {
        pinUrlInput.addEventListener("input", function () {
            pinUrlInput.setAttribute("aria-invalid", "false");
            if (pinResult) {
                pinResult.hidden = true;
            }
            showMessage(pinFormMessage, "", "");
            showMessage(copyFeedback, "", "");
        });
    }

    if (copyPinButton) {
        copyPinButton.addEventListener("click", async function () {
            var value = pinResultUrl ? pinResultUrl.textContent : "";
            if (!value) {
                showMessage(copyFeedback, "Check a Pinterest link first, then copy it.", "error");
                return;
            }
            try {
                await copyText(value);
                showMessage(copyFeedback, "Link copied to your clipboard.", "success");
            } catch (error) {
                showMessage(copyFeedback, "Copy failed. Select the link and copy it manually.", "error");
            }
        });
    }

    function validateMediaInput(rawValue) {
        var value = (rawValue || "").trim();
        if (!value) {
            return { valid: false, message: "Paste an authorized direct video link to continue." };
        }
        if (!/^https:\/\//i.test(value)) {
            return { valid: false, message: "Use a secure HTTPS link for authorized media." };
        }

        var parsed;
        try {
            parsed = new URL(value);
        } catch (error) {
            return { valid: false, message: "That does not look like a complete link. Check it and try again." };
        }
        if (parsed.protocol !== "https:") {
            return { valid: false, message: "Use a secure HTTPS link for authorized media." };
        }
        if (parsed.username || parsed.password) {
            return { valid: false, message: "That media link is malformed. Check it and try again." };
        }
        if (!parsed.hostname) {
            return { valid: false, message: "That media link is missing a host name." };
        }
        if (parsed.port && parsed.port !== "443") {
            return { valid: false, message: "That media link uses an unsupported port." };
        }
        return { valid: true, url: parsed.href };
    }

    function clearMediaPreview() {
        currentMedia = null;
        if (mediaPreview) {
            mediaPreview.hidden = true;
        }
        if (mediaVideo) {
            mediaVideo.dataset.active = "false";
            mediaVideo.pause();
            mediaVideo.removeAttribute("src");
            mediaVideo.load();
        }
        if (previewMedia) {
            previewMedia.classList.remove("no-preview");
        }
    }

    function renderMediaPreview(media) {
        mediaFilename.textContent = media.filename || "Unknown";
        mediaType.textContent = media.content_type || "Unknown";
        mediaSize.textContent = formatBytes(media.size_bytes);

        if (previewMedia) {
            previewMedia.classList.toggle("no-preview", !media.preview_supported);
        }

        if (media.preview_supported) {
            mediaVideo.dataset.active = "true";
            mediaVideo.setAttribute("aria-label", "Preview of " + (media.filename || "authorized video"));
            mediaVideo.src = media.url;
            mediaVideo.load();
        } else {
            mediaVideo.dataset.active = "false";
            mediaVideo.pause();
            mediaVideo.removeAttribute("src");
            mediaVideo.load();
        }

        mediaPreview.hidden = false;
    }

    if (mediaUrlInput) {
        mediaUrlInput.addEventListener("input", function () {
            mediaUrlInput.setAttribute("aria-invalid", "false");
            clearMediaPreview();
            setProgress(null);
            setStatus("ready", "Enter an authorized direct video link to begin.");
            showMessage(mediaFormMessage, "", "");
        });
    }

    if (mediaForm) {
        mediaForm.addEventListener("submit", async function (event) {
            event.preventDefault();

            var originalValue = mediaUrlInput.value.trim();
            var validation = validateMediaInput(originalValue);
            mediaUrlInput.setAttribute("aria-invalid", validation.valid ? "false" : "true");

            if (!validation.valid) {
                showMessage(mediaFormMessage, validation.message, "error");
                clearMediaPreview();
                setProgress(null);
                setStatus("failed", validation.message);
                mediaUrlInput.focus();
                return;
            }

            setLoading(mediaCheckButton, true);
            setProgress(null);
            setStatus("validating", "Checking the media source and reading its details…");
            showMessage(mediaFormMessage, "Checking your authorized video…", "");

            try {
                var payload = await requestJson(
                    mediaForm.dataset.metadataEndpoint,
                    { url: validation.url },
                    60000
                );
                if (mediaUrlInput.value.trim() !== originalValue) {
                    showMessage(mediaFormMessage, "The media link changed. Check the new link when you are ready.", "");
                    return;
                }
                if (!payload.media || !payload.media.url) {
                    throw createApiError("No media details were returned.", "server_error");
                }
                currentMedia = payload.media;
                renderMediaPreview(currentMedia);
                showMessage(mediaFormMessage, "Your authorized video is ready to preview or save.", "success");
                setStatus("ready", "Video confirmed. Preview it or start the download when you are ready.");
            } catch (error) {
                if (mediaUrlInput.value.trim() !== originalValue) {
                    return;
                }
                clearMediaPreview();
                var message = friendlyError(error, "media");
                showMessage(mediaFormMessage, message, "error");
                setStatus("failed", message);
            } finally {
                setLoading(mediaCheckButton, false);
            }
        });
    }

    async function readBlobWithProgress(response, totalBytes) {
        if (!response.body || typeof response.body.getReader !== "function") {
            var simpleBlob = await response.blob();
            if (totalBytes > 0) {
                setProgress(100);
            }
            return simpleBlob;
        }

        var reader = response.body.getReader();
        var chunks = [];
        var received = 0;

        while (true) {
            var step = await reader.read();
            if (step.done) {
                break;
            }
            chunks.push(step.value);
            received += step.value.length;
            if (totalBytes > 0) {
                setProgress((received / totalBytes) * 100);
            }
        }

        return new Blob(chunks, {
            type: response.headers.get("Content-Type") || "application/octet-stream"
        });
    }

    function saveBlob(blob, filename) {
        var objectUrl = URL.createObjectURL(blob);
        var link = document.createElement("a");
        link.href = objectUrl;
        link.download = filename || "pinsave-download";
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.setTimeout(function () {
            URL.revokeObjectURL(objectUrl);
        }, 2000);
    }

    if (downloadButton) {
        downloadButton.addEventListener("click", async function () {
            if (!currentMedia) {
                showMessage(mediaFormMessage, "Preview an authorized video before downloading it.", "error");
                setStatus("failed", "No authorized media file has been selected.");
                return;
            }

            setLoading(downloadButton, true);
            setProgress(null);
            setStatus("downloading", "Preparing the file from the authorized source…");
            showMessage(mediaFormMessage, "Preparing your download…", "");

            try {
                var payload = await requestJson(
                    mediaForm.dataset.downloadEndpoint,
                    { url: currentMedia.url },
                    150000
                );
                var fileEndpoint = mediaForm.dataset.fileEndpoint.replace(
                    "__download_id__",
                    encodeURIComponent(payload.download_id)
                );
                var fileResponse = await fetch(fileEndpoint, {
                    headers: { Accept: "application/octet-stream" }
                });

                if (!fileResponse.ok) {
                    var failureMessage = "The file could not be delivered to your browser.";
                    var errorPayload = null;
                    try {
                        errorPayload = await fileResponse.json();
                        failureMessage = errorPayload.error || failureMessage;
                    } catch (error) {
                        errorPayload = null;
                    }
                    throw createApiError(
                        failureMessage,
                        errorPayload && errorPayload.code
                    );
                }

                var totalBytes = Number(fileResponse.headers.get("Content-Length")) || 0;
                var blob = await readBlobWithProgress(fileResponse, totalBytes);
                saveBlob(blob, payload.filename);

                if (totalBytes > 0) {
                    setProgress(100);
                } else {
                    setProgress(null);
                }
                setStatus("completed", "Download completed: " + payload.filename);
                showMessage(mediaFormMessage, "Your video is ready and the download has started.", "success");
            } catch (error) {
                var message = friendlyError(error, "media");
                setStatus("failed", message);
                showMessage(mediaFormMessage, message, "error");
            } finally {
                setLoading(downloadButton, false);
            }
        });
    }

    if (mediaVideo) {
        mediaVideo.addEventListener("error", function () {
            if (mediaVideo.dataset.active !== "true") {
                return;
            }
            mediaVideo.dataset.active = "false";
            setStatus("failed", "This video could not be previewed in your browser. You can still try the download.");
            showMessage(mediaFormMessage, "Preview is unavailable in this browser, but the download may still work.", "error");
        });
    }

    function setNavOpen(isOpen) {
        if (!navToggle || !primaryNav) {
            return;
        }
        primaryNav.classList.toggle("is-open", isOpen);
        navToggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
        document.body.classList.toggle("nav-open", isOpen && window.innerWidth <= 900);
    }

    if (navToggle && primaryNav) {
        navToggle.addEventListener("click", function () {
            setNavOpen(!primaryNav.classList.contains("is-open"));
        });

        primaryNav.addEventListener("click", function (event) {
            if (event.target.closest("a")) {
                setNavOpen(false);
            }
        });

        document.addEventListener("click", function (event) {
            if (!primaryNav.classList.contains("is-open")) {
                return;
            }
            if (!primaryNav.contains(event.target) && !navToggle.contains(event.target)) {
                setNavOpen(false);
            }
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && primaryNav.classList.contains("is-open")) {
                setNavOpen(false);
                navToggle.focus();
            }
        });

        window.addEventListener("resize", function () {
            if (window.innerWidth > 900) {
                setNavOpen(false);
            }
        });
    }

    if (primaryNav) {
        var navLinks = Array.prototype.slice.call(primaryNav.querySelectorAll('a[href^="#"]'));
        var activeNavUpdatePending = false;

        function setActiveNavLink(activeLink) {
            navLinks.forEach(function (link) {
                if (link === activeLink) {
                    link.setAttribute("aria-current", "location");
                } else {
                    link.removeAttribute("aria-current");
                }
            });
        }

        function updateActiveNavLink() {
            activeNavUpdatePending = false;
            var markerPosition = window.scrollY + 140;
            var activeLink = navLinks[0] || null;
            var activeTargetTop = -1;

            navLinks.forEach(function (link) {
                var targetSelector = link.getAttribute("href");
                if (!targetSelector || targetSelector === "#") {
                    return;
                }
                var target = document.querySelector(targetSelector);
                if (!target) {
                    return;
                }
                var targetTop = target.getBoundingClientRect().top + window.scrollY;
                if (targetTop <= markerPosition && targetTop > activeTargetTop) {
                    activeLink = link;
                    activeTargetTop = targetTop;
                }
            });

            setActiveNavLink(activeLink);
        }

        function scheduleActiveNavUpdate() {
            if (activeNavUpdatePending) {
                return;
            }
            activeNavUpdatePending = true;
            window.requestAnimationFrame(updateActiveNavLink);
        }

        navLinks.forEach(function (link) {
            link.addEventListener("click", function () {
                setActiveNavLink(link);
            });
        });

        window.addEventListener("scroll", scheduleActiveNavUpdate, { passive: true });
        window.addEventListener("resize", scheduleActiveNavUpdate);
        updateActiveNavLink();
    }

    if ("IntersectionObserver" in window) {
        var observer = new IntersectionObserver(function (entries) {
            entries.forEach(function (entry) {
                if (entry.isIntersecting) {
                    entry.target.classList.add("is-visible");
                    observer.unobserve(entry.target);
                }
            });
        }, { threshold: 0.1, rootMargin: "0px 0px -32px 0px" });

        Array.prototype.forEach.call(revealItems, function (item) {
            observer.observe(item);
        });
    } else {
        revealAll();
    }

    var yearElement = document.getElementById("current-year");
    if (yearElement) {
        yearElement.textContent = String(new Date().getFullYear());
    }
})();
