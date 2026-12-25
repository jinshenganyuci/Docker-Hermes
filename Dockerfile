# CI overrides the manual rolling default with the resolved release tag and digest.
ARG DESKTOP=docker.io/nousresearch/hermes-agent:latest-desktop
FROM ${DESKTOP} AS full
USER root
WORKDIR /opt/hermes
RUN set -eu; mv manifest.json /tmp/original-hermes-manifest; export HERMES_HOME=/tmp/build-pm; for pkg in cua-driver gh pnpm just bws iron-proxy llamacpp-cpu; do \
    /usr/local/bin/python3 -c 'import sys; from pm import ensure,installed_package; from pathlib import Path; name=sys.argv[1]; ensure(name, explicit=True); p=installed_package(name); b=p.binary; assert b.is_relative_to("/opt/hermes/tools"); print(name,b,flush=True); Path("/usr/local/bin", "llama-server" if name=="llamacpp-cpu" else name).symlink_to(b)' "$pkg"; done; \
    mv /tmp/original-hermes-manifest manifest.json; rm -rf /tmp/build-pm; \
    chmod a+r /opt/hermes/tools/facts.json; \
    /usr/local/bin/python3 -c 'from pm import installed_package as p; import sys,subprocess; [subprocess.run(["chmod","-R","a+rX,go-w",str(p(s).path)],check=True) for s in sys.argv[1:]]' cua-driver gh pnpm just bws iron-proxy llamacpp-cpu; \
    for tool in /opt/hermes/tools/uv-*/uv /opt/hermes/tools/uv-*/uvx; do ln -s "$tool" /usr/local/bin/; done
# Desktop supplies the sealed environment, command shims and PM selection.
# Rebuilding it (or chmod -R) stores another copy over the base layers.
RUN --network=none --mount=type=bind,source=image,target=/checks,ro --mount=type=tmpfs,target=/tmp \
    HOME=/tmp HERMES_HOME=/tmp/check HERMES_DISABLE_LAZY_INSTALLS=1 \
    /opt/hermes/.venv/bin/python -B /checks/check_venv.py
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

# Resolve only the original locked workspace online. Apply the source-checked
# WeChat changes and build the Webapp without network or user/phone data.
FROM ${DESKTOP} AS wechat_source
USER root
RUN --mount=type=bind,source=ci,target=/input/ci,ro \
    --mount=type=bind,source=wechat-native.lock.json,target=/input/wechat-native.lock.json,ro \
    set -eu; set --; archive=/input/ci/source/wechat-native.tar.gz; \
    if [ -e "$archive" ] || [ -L "$archive" ]; then set -- --archive "$archive"; fi; \
    /usr/local/bin/python3 -I -B /input/ci/fetch_wechat_native.py "$@" --output /locked; \
    /usr/local/bin/python3 -I -B /input/ci/wechat_checks.py /locked /checks --host-only

FROM full AS web_deps
RUN node apps/desktop/scripts/build-webapp.mjs --deps-only
# Mirroring over a prepared lower layer triggers thousands of per-file copy-ups.
# Populate a disposable workspace, keeping the frozen install out of the product.
FROM full AS wechat
RUN --network=none --mount=type=bind,from=wechat_source,source=/checks/extensions/wechat-native,target=/extension,ro \
    --mount=type=bind,from=web_deps,source=/opt/hermes/.build/webapp-workspace,target=/web-deps,ro \
    --mount=type=tmpfs,target=/opt/hermes/.build \
    set -eu; echo WECHAT_NATIVE_BUILD_BEGIN; \
    cp -a /web-deps .build/webapp-workspace; \
    python3 -B /extension/runtime/cron_patch.py /opt/hermes /output/runtime; \
    test "$(find /output/runtime -type f | wc -l)" -eq 10; \
    for file in cron/jobs.py cron/job_definition.py cron/scheduler.py cron/scheduler_prompt.py \
        cron/scheduler_delivery.py hermes_cli/web_server_cron.py gateway/session_recovery.py \
        gateway/run_turn.py gateway/session_execution.py tui_gateway/methods_projects.py; do \
        test -s "/output/runtime/$file"; done; \
    python3 -B /extension/ui/apply.py apps/desktop; \
    cmp /extension/ui/WechatGroups.tsx apps/desktop/src/app/messaging/WechatGroups.tsx; \
    rm -rf apps/desktop/dist-webapp; \
    node apps/desktop/scripts/build-webapp.mjs --no-install; \
    test -s apps/desktop/dist-webapp/index.html; \
    test -s /extension/plugin/wechat_native/compatibility.json; \
    test -s /extension/plugin/wechat_native/updates/manifest.json; \
    cp -R /extension/plugin/wechat_native /output/plugin; \
    grep -qx 'kind: platform' /output/plugin/plugin.yaml; \
    sed -i 's/^kind: platform$/kind: standalone/' /output/plugin/plugin.yaml; \
    chmod -R a+rX,go-w /output apps/desktop/dist-webapp; \
    echo WECHAT_NATIVE_BUILD_PASSED

FROM full AS release
# Keep the eight host originals needed to reproduce the ten runtime overlays.
# A standalone bundle registers the platform only after explicit opt-in + pairing.
RUN --network=none set -eu; test ! -e plugins/wechat_native; \
    mkdir /opt/wn-upstream; cp --parents cron/jobs.py cron/job_definition.py cron/scheduler_delivery.py \
        hermes_cli/web_server_cron.py gateway/session_recovery.py gateway/run_turn.py \
        gateway/session_execution.py tui_gateway/methods_projects.py /opt/wn-upstream/; \
    chmod -R a+rX,go-w /opt/wn-upstream; \
    rm -rf apps/desktop/dist-webapp; echo 1 > .wechat-native-builtin
COPY --chmod=0644 wechat-native.lock.json /opt/hermes/wechat-native.lock.json
COPY --from=wechat /output/plugin/ /opt/hermes/plugins/wechat_native/
COPY --from=wechat /output/runtime/ /opt/hermes/
COPY --from=wechat /opt/hermes/apps/desktop/dist-webapp/ /opt/hermes/apps/desktop/dist-webapp/
ENV WN_OWNER_HOME=/opt/data WN_DEVICE=/opt/data/wechat-native-private/device \
    WN_STATE=/opt/data/wechat-native-private/state WN_CRON_HOME=owner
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
      local.hermes.wechat-native="builtin-v1" \
      local.hermes.tiers="all-v3"
