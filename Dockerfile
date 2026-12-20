ARG DESKTOP=nousresearch/hermes-agent:v1.0.8-desktop@sha256:5b209dabce016bec5c3d251b758121cea6e7f91bad7cd6c69b725b51e614a784
FROM ${DESKTOP} AS full
USER root
WORKDIR /opt/hermes
RUN set -eu; mv manifest.json /tmp/original-hermes-manifest; export HERMES_HOME=/tmp/build-pm; for pkg in cua-driver gh pnpm just bws iron-proxy llamacpp-cpu; do \
    /usr/local/bin/python3 -c 'import sys; from pm import ensure,installed_package; from pathlib import Path; name=sys.argv[1]; ensure(name, explicit=True); p=installed_package(name); b=p.binary; assert b.is_relative_to("/opt/hermes/tools"); print(name,b,flush=True); Path("/usr/local/bin", "llama-server" if name=="llamacpp-cpu" else name).symlink_to(b)' "$pkg"; done; \
    mv /tmp/original-hermes-manifest manifest.json; rm -rf /tmp/build-pm; \
    chmod a+r /opt/hermes/tools/facts.json; \
    /usr/local/bin/python3 -c 'from pm import installed_package as p; import sys,subprocess; [subprocess.run(["chmod","-R","a+rX,go-w",str(p(s).path)],check=True) for s in sys.argv[1:]]' cua-driver gh pnpm just bws iron-proxy llamacpp-cpu; \
    for tool in /opt/hermes/tools/uv-*/uv /opt/hermes/tools/uv-*/uvx; do ln -s "$tool" /usr/local/bin/; done
RUN set -eux; export HERMES_HOME=/tmp/build-pm HERMES_PYTHON=/usr/local/bin/python3; \
    test -e /opt/hermes/.venv/bin/python; rm -rf /opt/hermes/.venv; /usr/local/bin/python3 -m pm.build_env --source /opt/hermes --python /usr/local/bin/python3 \
    --cache /tmp/fresh-uv --out /opt/hermes/.venv --no-install-project --sealed --record-selection \
    --extra all --extra messaging --extra otlp --extra anthropic --extra bedrock --extra azure-identity \
    --extra matrix --extra matrix-e2ee --extra google-chat --extra fal --extra documents \
    --extra computer-use --extra documents-pdf --extra exa --extra firecrawl --extra parallel-web --extra ddgs \
    --extra edge-tts --extra piper --extra tts-premium --extra voice --extra wake --extra silk \
    --extra slack --extra feishu --extra teams --extra mistral --extra vertex --extra modal --extra daytona \
    --extra vercel --extra keychain --extra trace-upload --extra doc-extract; \
    /opt/hermes/.venv/bin/python -m docker.build_agent; rm -rf /tmp/build-pm /tmp/fresh-uv; \
    chmod -R a+rX,go-w /opt/hermes/.venv; \
    chmod a+r /opt/hermes/tools/facts.json; \
    /opt/hermes/.venv/bin/python -c 'from tools.browser_use_cli import browser_exec_available; assert browser_exec_available()'
RUN set -eux; sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources; \
    apt-get -o Acquire::Retries=3 update; \
    (cd /tmp && apt-get download libeatmydata1 && dpkg-deb -x libeatmydata1_*.deb /tmp/bootstrap); \
    preload="$(find /tmp/bootstrap -name 'libeatmydata.so.1.*' -print -quit)"; test -f "$preload"; \
    DEBIAN_FRONTEND=noninteractive LD_PRELOAD="$preload" apt-get -o Acquire::Retries=3 install -y --no-install-recommends \
    fonts-noto-cjk fonts-noto-color-emoji fonts-liberation2 fonts-crosextra-carlito fonts-crosextra-caladea \
    xdotool xclip scrot at-spi2-core libxtst6 libxss1 libxdo3 thunar mousepad xdg-utils x11-apps \
    poppler-utils qpdf ghostscript libreoffice-core libreoffice-writer libreoffice-calc libreoffice-impress libreoffice-draw \
    pandoc tesseract-ocr tesseract-ocr-eng tesseract-ocr-chi-sim tesseract-ocr-chi-tra tesseract-ocr-osd imagemagick libimage-exiftool-perl \
    libportaudio2 libsndfile1 libopus0 espeak-ng alsa-utils sox libsox-fmt-all libgomp1 \
    wget file jq fd-find less nano vim-tiny rsync zip unzip p7zip-full sqlite3 tree git-lfs htop bsdextrautils libsecret-1-0 pulseaudio-utils zsh yq yt-dlp; \
    rm -rf /tmp/bootstrap /tmp/libeatmydata1_*.deb; dpkg --audit; apt-get check; \
    ln -s /usr/bin/fdfind /usr/local/bin/fd; fc-cache -f; rm -rf /var/lib/apt/lists/*
RUN set -eux; cd scripts/whatsapp-bridge; \
    npm ci --no-audit --no-fund --fetch-retries=3; \
    node --input-type=module -e "await import('@whiskeysockets/baileys'); await import('playwright-core')"; \
    sha256sum package.json | cut -c1-16 > node_modules/.hermes-pkg-hash; \
    chmod -R a+rX,go-w node_modules; npm cache clean --force

FROM full AS release
WORKDIR /opt/hermes
RUN --network=none --mount=type=bind,source=image,target=/checks,ro --mount=type=tmpfs,target=/tmp bash /checks/install.sh
ARG SOURCE
ARG REVISION
ARG UPSTREAM_VERSION
ARG UPSTREAM_DIGEST
LABEL org.opencontainers.image.source="$SOURCE" \
      org.opencontainers.image.revision="$REVISION" \
      org.opencontainers.image.version="$UPSTREAM_VERSION-full-r3" \
      org.opencontainers.image.base.digest="$UPSTREAM_DIGEST" \
      org.opencontainers.image.title="Docker Hermes" \
      local.hermes.tiers="all-v3"
