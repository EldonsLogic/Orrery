# check=skip=InvalidDefaultArgInFrom
# Development engine image for the platform (ERP-001)
# Extends official Frappe ERPNext v15 with pinned Frappe HRMS and change_engine
# ERP-040: the pins live in engine-pins.json, the base image digest included. Compose passes it from there;
# a plain `docker build` must pass --build-arg ENGINE_BASE_IMAGE. Never give this ARG a default: without a
# value the build stops, and the licence gate (QA-028) refuses one. The gate resolves the FROM from the manifest.
ARG ENGINE_BASE_IMAGE
FROM ${ENGINE_BASE_IMAGE} AS bench

# First step on the base: refuse a build argument that is not the manifest's digest-pinned value.
ARG ENGINE_BASE_IMAGE
COPY --chown=1000:0 engine-pins.json /home/frappe/engine-pins.json
RUN python -c 'import json, os, re, sys; pin = json.load(open("/home/frappe/engine-pins.json"))["services"]["engine"]["build"]["args"]["ENGINE_BASE_IMAGE"]; sys.exit(None if os.environ.get("ENGINE_BASE_IMAGE") == pin and re.fullmatch("[^@]+@sha256:[0-9a-f]{64}", pin) else "ENGINE_BASE_IMAGE is not the digest pinned in engine-pins.json")'

# INF-006: take the Debian security fixes released after the base image was built, so the image scan
# (.github/workflows/engine-image-vulnerabilities.yml) sees no OS finding that already has a fix. This makes
# the OS packages depend on the build day; the pinned engine apps and runtimes do not change.
# restic is removed: nothing in the engine or the platform uses it, and its Go runtime carries fixed findings
# that Debian has not rebuilt.
USER root
RUN apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get -y upgrade && \
    DEBIAN_FRONTEND=noninteractive apt-get -y purge restic && \
    apt-get -y autoremove && \
    rm -rf /var/lib/apt/lists/*

USER frappe

# INF-006: the npm bundled with the base image's Node carries fixed findings in its own dependencies;
# a pinned newer npm clears most of them. npm, esbuild and node_modules are build tooling: the headless
# stage below removes them; the development image keeps them.
RUN npm install -g --no-fund --no-audit npm@11.21.3 && npm --version

# Ensure bench virtual environment is primary in PATH
ENV PATH="/home/frappe/frappe-bench/env/bin:${PATH}"

# Clone Frappe HRMS at the tag pinned in the manifest, check the pinned commit and
# install into the bench virtualenv in editable mode. A missing pin stops the build.
RUN hrms_pin="$(python -c 'import json; pin = json.load(open("/home/frappe/engine-pins.json"))["x-pins"]["apps"]["hrms"]; print(pin["version"], pin["commit"])')" && \
    git clone --depth 1 --branch "v${hrms_pin% *}" https://github.com/frappe/hrms.git /home/frappe/frappe-bench/apps/hrms && \
    actual_commit="$(git -C /home/frappe/frappe-bench/apps/hrms rev-parse HEAD)" && \
    if [ "${actual_commit}" != "${hrms_pin#* }" ]; then \
      echo "HRMS commit mismatch" >&2; exit 1; \
    fi && \
    pip install --no-cache-dir -e /home/frappe/frappe-bench/apps/hrms

# CMP-005: the entrypoint installs change_engine with --no-deps (and the headless
# stage has no package index), so its Hijri dependency must ship in the image.
# Same pin as apps/engine/change_engine/pyproject.toml; the wheel has no dependencies.
RUN pip install --no-cache-dir --no-deps \
    'https://files.pythonhosted.org/packages/87/8f/189391314015883f2a1a308d5692fc269ea0675dfcd61fa12be4024b2080/hijridate-2.6.0-py3-none-any.whl#sha256=290db60c7780acc2a7e2112fada70847e3c11c0030b998606db77ecf126c305b'

# INF-006: Frappe pins pypdf 6.21.4, which GHSA-vxwm-8m4v-3m2w (High, a crafted PDF uses too much memory) affects.
# No Frappe v15 release has moved the pin yet, so the fixed version is installed over it. Remove this step once the
# base image ships pypdf 7.2.0 or later.
RUN pip install --no-cache-dir --no-deps \
    'https://files.pythonhosted.org/packages/0c/27/855f823c6d03844599493065fe6128070150f623bd009eb1cb6c5aa9f7b3/pypdf-7.3.1-py3-none-any.whl#sha256=2068a8b29c28e498eb1c1fe531c53ef8f9be323252cb42fb9b3d1d3190ea91c3'

# INF-006: Frappe pins pyarrow 25.0, whose bundled Brotli decoder GHSA-9v8h-qqgm-4m35 (Critical, on CISA's list of exploited flaws)
# affects; only 26.0.1 and later are fixed. Frappe uses pyarrow only for its optional DuckDB copy of the ledger, which
# we do not switch on. Remove this step once the base image ships 26.0.1 or later; Frappe v15 has not moved its pin.
RUN pip install --no-cache-dir --no-deps \
    'https://files.pythonhosted.org/packages/e6/87/6bf528898ef82dc3e8d762cbec7b42ae127a543895cc78c5df26a1f497f5/pyarrow-26.0.1-cp311-cp311-manylinux_2_28_x86_64.whl#sha256=39cb0f2418282c24bea6ceda77b03e5a8f0a5766b63a8bf194d4e2a2c423548c'

# Compile the HRMS Arabic catalogue next to the base image's compiled catalogues
# (assets/locale), reached through the sites/assets link the entrypoint creates.
RUN cd /home/frappe/frappe-bench && \
    ln -sfn /home/frappe/frappe-bench/assets sites/assets && \
    bench compile-po-to-mo --app hrms --locale ar && \
    test -s assets/locale/ar/LC_MESSAGES/hrms.mo

# Copy entrypoint script
COPY --chown=1000:0 entrypoint.sh /home/frappe/entrypoint.sh
RUN chmod +x /home/frappe/entrypoint.sh

WORKDIR /home/frappe/frappe-bench

ENTRYPOINT ["/home/frappe/entrypoint.sh"]
CMD ["start"]

# The headless runtime has no outbound network. Its declared build backend must
# already be installed so mounting the app never needs package-index access.
FROM bench AS headless
RUN pip install --no-cache-dir --no-deps \
    'https://files.pythonhosted.org/packages/f2/65/b6ba90634c984a4fcc02c7e3afe523fef500c4980fec67cc27536ee50acf/flit_core-3.12.0-py3-none-any.whl#sha256=e7a0304069ea895172e3c7bb703292e992c5d1555dd1233ab7b5621b5b69e62c'
ENV ENGINE_OFFLINE_INSTALL=1

# INF-006: the headless runtime ships no curl and no git. It has no outbound network and does not need
# them: they are build tooling (Frappe reads app versions through git and shows them empty without it), and git is the only other user of libcurl, which carries unfixed Critical and High findings.
# vim goes as well: nobody edits files in there, and it carries an unfixed High finding.
# The simulated purge must name exactly these packages, so a new dependency on them stops the build.
USER root
RUN set -eu; \
    pkgs="curl git git-man libcurl3-gnutls libcurl4 vim vim-common vim-runtime"; \
    removed="$(apt-get -s purge ${pkgs} | awk '$1 == "Purg" {print $2}' | sort | xargs)"; \
    [ "${removed}" = "${pkgs}" ] || { echo "purge would also remove: ${removed}" >&2; exit 1; }; \
    DEBIAN_FRONTEND=noninteractive apt-get -y purge ${pkgs}; \
    if command -v curl || command -v git || command -v vim; then echo "curl, git or vim is still in the image" >&2; exit 1; fi
USER frappe
# The bench command imports GitPython, which stops at import when there is no git binary unless told not to.
ENV GIT_PYTHON_REFRESH=quiet
RUN bench --version

# INF-006 (Eldon review item 5): the headless runtime ships no JavaScript build tooling. The base image's assets
# are prebuilt and no headless path we serve builds them or runs Node (no socket.io service). Engine features
# that call Node, such as compiling a custom Website Theme (needs sass), fail here; the route guard blocks them.
# Removed: npm, corepack and yarn with their command shims, the npm cache, erpnext's node_modules and frappe's
# node_modules (esbuild and its Go binaries included) except five packages (ace-builds, frappe-gantt, html5-qrcode,
# js-sha256, qz-tray). These five are kept only as a precaution (Eldon review item 5/L1): the Desk serves them from
# /assets/frappe/node_modules, but the headless route guard blocks /app and /assets (HEADLESS.md), so nothing here
# serves them, and they carry no scan findings. The removed files stay in the pinned base image's lower layers;
# a fresh stage copying only runtime files would drop the FROM digest pin and the licence gate's layer check, so
# they are removed here instead.
RUN set -eu; \
    apps=/home/frappe/frappe-bench/apps; \
    keep="ace-builds frappe-gantt html5-qrcode js-sha256 qz-tray"; \
    mkdir "${apps}/frappe/node_modules.keep"; \
    for pkg in ${keep}; do mv "${apps}/frappe/node_modules/${pkg}" "${apps}/frappe/node_modules.keep/"; done; \
    rm -rf "${apps}/frappe/node_modules" "${apps}/erpnext/node_modules" "${apps}/erpnext/erpnext/public/node_modules"; \
    mv "${apps}/frappe/node_modules.keep" "${apps}/frappe/node_modules"; \
    for node_dir in /home/frappe/.nvm/versions/node/*; do \
      rm -rf "${node_dir}/lib/node_modules"; \
      rm -f "${node_dir}/bin/npm" "${node_dir}/bin/npx" "${node_dir}/bin/corepack" "${node_dir}/bin/yarn" \
        "${node_dir}/bin/yarnpkg" "${node_dir}/bin/pnpm" "${node_dir}/bin/pnpx"; \
    done; \
    rm -rf /home/frappe/.npm; \
    for pkg in ${keep}; do test -d "${apps}/frappe/node_modules/${pkg}"; done; \
    test ! -e "${apps}/frappe/node_modules/esbuild"; \
    ! command -v npm

# Preserve the existing developer image as the default build target.
FROM bench AS development
