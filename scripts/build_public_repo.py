
"""Build a public-safe copy of sat-mutagen-ui (no secrets, lab paths, or hardcoded ports)."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import tokenize
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
DST = SRC.parent / "Rhapsody2-ui"

SKIP_DIRS = {"node_modules", "dist", "dist-ssr", ".git", "__pycache__", ".pytest_cache", ".vite"}
SKIP_FILES = {
    ".env",
    ".env.backend",
    ".env.local",
    ".env.production",
    "start.sh",
    "stop.sh",
    "start-stack.sh",
    "RUNBOOK.md",
    "DEPLOYMENT.md",
    "README_DEPLOY.md",
    "RENDER_SETUP_SUMMARY.md",
    "TEST_STRATEGY.md",
    "VITEST_GUIDE.md",
    "render.yaml",
}

COPY_TOP = [
    "package.json",
    "package-lock.json",
    "vite.config.js",
    "index.html",
    "environment.yml",
]

COPY_DIRS = [
    "backend",
    "src",
    "scripts",
    "tests",
    "deploy",
    "public",
]

COPY_SCRIPTS = [
    "start-stack-systemd.sh",
    "stop-stack-systemd.sh",
]

REPLACEMENTS = [
    (re.compile(r"@REPO_ROOT@"), "@REPO_ROOT@"),
    (re.compile(r"@PYTHON_VENV@"), "@PYTHON_VENV@"),
    (re.compile(r"@DATA_ROOT@"), "@DATA_ROOT@"),
    (re.compile(r"/path/to/rhapsody2"']+"), "/path/to/rhapsody2"),
    (re.compile(r"/path/to/your/data"']+"), "/path/to/your/data"),
    (re.compile(r"\b129\.\d+\.\d+\.\d+\b"), "YOUR_SERVER_IP"),
    (re.compile(r"http://YOUR_SERVER_IP:\d+"), "http://YOUR_SERVER_IP"),
]


def strip_python_comments(text: str) -> str:
    try:
        out: list[tokenize.TokenInfo] = []
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                continue
            out.append(tok)
        return tokenize.untokenize(out)
    except Exception:
        return re.sub(r"^\s*#.*$", "", text, flags=re.MULTILINE)


def strip_js_comments(text: str) -> str:
    text = re.sub(r"/\*[\s\S]*?\*/", "", text)
    lines = []
    for line in text.splitlines(keepends=True):
        if re.match(r"^\s*//", line):
            continue
        s = line
        in_str = None
        i = 0
        while i < len(s):
            ch = s[i]
            if in_str:
                if ch == "\\" and i + 1 < len(s):
                    i += 2
                    continue
                if ch == in_str:
                    in_str = None
                i += 1
                continue
            if ch in ("'", '"', "`"):
                in_str = ch
                i += 1
                continue
            if ch == "/" and i + 1 < len(s) and s[i + 1] == "/":
                s = s[:i] + ("\n" if s.endswith("\n") else "")
                break
            i += 1
        lines.append(s)
    return "".join(lines)


def strip_vue(text: str) -> str:
    text = re.sub(r"<!--[\s\S]*?-->", "", text)

    def repl_script(match: re.Match) -> str:
        body = match.group(2) or ""
        return match.group(1) + strip_js_comments(body) + match.group(3)

    return re.sub(
        r"(<script[^>]*>)([\s\S]*?)(</script>)",
        repl_script,
        text,
        flags=re.IGNORECASE,
    )


def strip_shell_comments(text: str) -> str:
    lines = []
    for line in text.splitlines(keepends=True):
        if re.match(r"^\s*#", line):
            continue
        lines.append(line)
    return "".join(lines)


def sanitize(text: str, rel: str) -> str:
    for pat, repl in REPLACEMENTS:
        text = pat.sub(repl, text)
    if rel.endswith(".py"):
        text = strip_python_comments(text)
    elif rel.endswith((".js", ".mjs", ".cjs")):
        text = strip_js_comments(text)
    elif rel.endswith(".vue"):
        text = strip_vue(text)
    elif rel.endswith(".sh"):
        text = strip_shell_comments(text)
    return text


def write_public_config(dst_backend: Path) -> None:
    cfg = dst_backend / "config.py"
    if not cfg.is_file():
        return
    text = cfg.read_text(encoding="utf-8")
    text = re.sub(
        r'os\.getenv\(\s*"([^"]+)"\s*,\s*"[^"]*"\s*\)',
        r'os.getenv("\1", "")',
        text,
    )
    text = re.sub(
        r'os\.getenv\(\s*"DATA_ROOT"\s*,\s*"[^"]*"\s*\)',
        'os.getenv("DATA_ROOT", os.path.join(os.getcwd(), "data"))',
        text,
    )
    text = re.sub(
        r'REDIS_URL = os\.getenv\("REDIS_URL", "[^"]*"\)',
        'REDIS_URL = os.getenv("REDIS_URL", "redis://localhost/0")',
        text,
    )
    cfg.write_text(strip_python_comments(text), encoding="utf-8")


def write_public_vite(dst: Path) -> None:
    p = dst / "vite.config.js"
    content = """import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

const apiProxy = process.env.VITE_DEV_API_PROXY

export default defineConfig({
  plugins: [vue()],
  optimizeDeps: {
    include: ['molstar/lib/apps/viewer/app.js', 'react', 'react-dom', 'react-dom/client'],
  },
  build: {
    chunkSizeWarningLimit: 6000,
  },
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: apiProxy
    ? {
        proxy: {
          '/api': { target: apiProxy, changeOrigin: true },
        },
      }
    : {},
  preview: apiProxy
    ? {
        host: true,
        proxy: {
          '/api': { target: apiProxy, changeOrigin: true },
        },
      }
    : { host: true },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./tests/setup.js'],
    coverage: {
      provider: 'v8',
      reporter: ['text', 'json', 'html'],
      exclude: ['node_modules/', 'tests/', '**/*.config.js', '**/dist/**'],
    },
  },
})
"""
    p.write_text(content, encoding="utf-8")


def write_env_examples(dst: Path) -> None:
    (dst / ".env.example").write_text(
        """VITE_DEV_API_PROXY=
VITE_API_BASE=
""",
        encoding="utf-8",
    )
    (dst / "backend" / ".env.example").write_text(
        """DATA_ROOT=./data
REDIS_URL=redis://localhost/0

COMMON_RESIDUES_SCRIPT=
RHAPSODY_SCRIPT=
RHAPSODY_DIR=
PDB_LIB_DIR=
MSA_LIB_DIR=
FRAGMENT_BASE_PATH=

DIAMOND_BIN=diamond
DIAMOND_DB=
PDB_TO_FASTA_SCRIPT=
DIAMOND_TO_SEQMSA_SCRIPT=
DIAMOND_THREADS=6

CORS_ORIGINS=
CORS_CREDENTIALS=false
CORS_METHODS=*
CORS_HEADERS=*

METRICS_TOKEN=

API_HOST=127.0.0.1
API_PORT=
UVICORN_EXTRA_ARGS=

REDIS_BIND=127.0.0.1
REDIS_PORT=
""",
        encoding="utf-8",
    )
    (dst / "deploy" / "systemd" / "sat-mutagen.env.example").write_text(
        """REPO_ROOT=@REPO_ROOT@
PYTHON_VENV=@PYTHON_VENV@
DATA_ROOT=@DATA_ROOT@
API_HOST=127.0.0.1
API_PORT=
REDIS_BIND=127.0.0.1
REDIS_PORT=
""",
        encoding="utf-8",
    )


def write_systemd_units(dst_deploy: Path) -> None:
    dst_deploy.mkdir(parents=True, exist_ok=True)
    units = {
        "sat-mutagen-api.service": """[Unit]
Description=SAT-Mutagen FastAPI (uvicorn)
After=network-online.target sat-mutagen-redis.service
Wants=sat-mutagen-redis.service

[Service]
Type=simple
User=%i
WorkingDirectory=@REPO_ROOT@/backend
EnvironmentFile=-@REPO_ROOT@/.env.backend
EnvironmentFile=-/etc/sat-mutagen/environment
ExecStart=@REPO_ROOT@/deploy/systemd/run-api.sh
Restart=on-failure
RestartSec=5

[Install]
WantedBy=sat-mutagen.target
""",
        "sat-mutagen-redis.service": """[Unit]
Description=SAT-Mutagen Redis (loopback)
After=network.target

[Service]
Type=simple
EnvironmentFile=-/etc/sat-mutagen/environment
ExecStart=/usr/bin/redis-server --bind ${REDIS_BIND} --port ${REDIS_PORT}
Restart=on-failure

[Install]
WantedBy=sat-mutagen.target
""",
        "sat-mutagen-celery.service": """[Unit]
Description=SAT-Mutagen Celery worker
After=network-online.target sat-mutagen-redis.service
Wants=sat-mutagen-redis.service

[Service]
Type=simple
WorkingDirectory=@REPO_ROOT@/backend
EnvironmentFile=-@REPO_ROOT@/.env.backend
EnvironmentFile=-/etc/sat-mutagen/environment
Environment=PATH=@PYTHON_VENV@/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=@PYTHON_VENV@/bin/python -m celery -A tasks worker --loglevel=info
Restart=on-failure
RestartSec=10

[Install]
WantedBy=sat-mutagen.target
""",
        "sat-mutagen-celery-beat.service": """[Unit]
Description=SAT-Mutagen Celery beat (Diamond batch)
After=sat-mutagen-redis.service sat-mutagen-celery.service

[Service]
Type=simple
WorkingDirectory=@REPO_ROOT@/backend
EnvironmentFile=-@REPO_ROOT@/.env.backend
EnvironmentFile=-/etc/sat-mutagen/environment
Environment=PATH=@PYTHON_VENV@/bin:/usr/local/bin:/usr/bin:/bin
ExecStartPre=/usr/bin/mkdir -p @DATA_ROOT@/celery
ExecStart=@PYTHON_VENV@/bin/python -m celery -A celery_app beat --loglevel=info --schedule=@DATA_ROOT@/celery/beat-schedule
Restart=on-failure

[Install]
WantedBy=sat-mutagen.target
""",
        "sat-mutagen-frontend.service": """[Unit]
Description=SAT-Mutagen Vite frontend
After=network-online.target sat-mutagen-api.service

[Service]
Type=simple
WorkingDirectory=@REPO_ROOT@
EnvironmentFile=-/etc/sat-mutagen/environment
ExecStart=@REPO_ROOT@/deploy/systemd/run-frontend-preview.sh
Restart=on-failure

[Install]
WantedBy=sat-mutagen.target
""",
        "sat-mutagen.target": """[Unit]
Description=SAT-Mutagen stack
Requires=sat-mutagen-redis.service sat-mutagen-celery.service sat-mutagen-celery-beat.service sat-mutagen-api.service sat-mutagen-frontend.service

[Install]
WantedBy=multi-user.target
""",
    }
    for name, body in units.items():
        (dst_deploy / name).write_text(body.strip() + "\n", encoding="utf-8")

    (dst_deploy / "run-api.sh").write_text(
        """#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
set -a
[[ -f "$REPO/.env.backend" ]] && source "$REPO/.env.backend"
[[ -f /etc/sat-mutagen/environment ]] && source /etc/sat-mutagen/environment
set +a
: "${PYTHON_VENV:?Set PYTHON_VENV in /etc/sat-mutagen/environment}"
: "${API_HOST:=127.0.0.1}"
: "${API_PORT:?Set API_PORT in .env.backend or /etc/sat-mutagen/environment}"
cd "$REPO/backend"
exec "$PYTHON_VENV/bin/python" -m uvicorn main:app --host "$API_HOST" --port "$API_PORT" ${UVICORN_EXTRA_ARGS:-}
""",
        encoding="utf-8",
    )

    (dst_deploy / "install.sh").write_text(
        """#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$DIR/../.." && pwd)"
PYTHON_VENV="${SAT_MUTAGEN_VENV:-$HOME/venvs/sat-mutagen-backend}"
DATA_ROOT="${DATA_ROOT:-$REPO_ROOT/data}"

if [[ ! -x "$PYTHON_VENV/bin/python" ]]; then
  echo "Python venv not found: $PYTHON_VENV" >&2
  exit 1
fi

sudo mkdir -p /etc/sat-mutagen
if [[ ! -f /etc/sat-mutagen/environment ]]; then
  sudo cp "$DIR/sat-mutagen.env.example" /etc/sat-mutagen/environment
  sudo sed -i "s|@REPO_ROOT@|$REPO_ROOT|g" /etc/sat-mutagen/environment
  sudo sed -i "s|@PYTHON_VENV@|$PYTHON_VENV|g" /etc/sat-mutagen/environment
  sudo sed -i "s|@DATA_ROOT@|$DATA_ROOT|g" /etc/sat-mutagen/environment
  echo "Edit /etc/sat-mutagen/environment (API_PORT, REDIS_PORT, etc.) then re-run install."
fi

subst() {
  sed -e "s|@REPO_ROOT@|$REPO_ROOT|g" \\
      -e "s|@PYTHON_VENV@|$PYTHON_VENV|g" \\
      -e "s|@DATA_ROOT@|$DATA_ROOT|g"
}

for f in "$DIR"/sat-mutagen-*.service "$DIR"/sat-mutagen.target "$DIR"/sat-mutagen-cleanup.timer; do
  [[ -f "$f" ]] || continue
  subst < "$f" | sudo tee "/etc/systemd/system/$(basename "$f")" > /dev/null
done

chmod +x "$DIR/run-api.sh" "$DIR/run-frontend-preview.sh" "$DIR/cleanup-old-jobs.sh"
sudo systemctl daemon-reload
echo "Installed. Set ports in /etc/sat-mutagen/environment, then:"
echo "  sudo systemctl enable --now sat-mutagen.target"
""",
        encoding="utf-8",
    )

    (dst_deploy / "INSTALL.txt").write_text(
        """SAT-Mutagen systemd install

1. Create Python venv and install backend/requirements.txt
2. Copy backend/.env.example to .env.backend and set paths + API_PORT + REDIS_PORT
3. Copy deploy/systemd/sat-mutagen.env.example to /etc/sat-mutagen/environment (install.sh does this)
4. bash deploy/systemd/install.sh
5. sudo systemctl enable --now sat-mutagen.target

Placeholders @REPO_ROOT@ @PYTHON_VENV@ @DATA_ROOT@ are substituted at install time.
Do not commit .env.backend to git.
""",
        encoding="utf-8",
    )

    preview_src = SRC / "deploy" / "systemd" / "run-frontend-preview.sh"
    if preview_src.is_file():
        t = sanitize(preview_src.read_text(encoding="utf-8"), "run-frontend-preview.sh")
        t = re.sub(r"\$HOME/\.conda/envs/[^\s\"']+", "${CONDA_FRONTEND_ENV}", t)
        (dst_deploy / "run-frontend-preview.sh").write_text(t, encoding="utf-8")

    cleanup_src = SRC / "deploy" / "systemd" / "cleanup-old-jobs.sh"
    if cleanup_src.is_file():
        t = sanitize(cleanup_src.read_text(encoding="utf-8"), "cleanup-old-jobs.sh")
        t = re.sub(
            r'DEFAULT_DATA_ROOT="[^"]*"',
            'DEFAULT_DATA_ROOT="${DATA_ROOT:-@DATA_ROOT@}"',
            t,
        )
        (dst_deploy / "cleanup-old-jobs.sh").write_text(t, encoding="utf-8")

    for extra in ("sat-mutagen-cleanup.service", "sat-mutagen-cleanup.timer"):
        src_f = SRC / "deploy" / "systemd" / extra
        if src_f.is_file():
            t = sanitize(src_f.read_text(encoding="utf-8"), extra)
            (dst_deploy / extra).write_text(t, encoding="utf-8")


def write_nginx_example(dst_nginx: Path) -> None:
    dst_nginx.mkdir(parents=True, exist_ok=True)
    (dst_nginx / "sat-mutagen.conf.example").write_text(
        """server {
    listen 80;
    root @REPO_ROOT@/dist;
    index index.html;
    client_max_body_size 50m;

    location ^~ /api {
        proxy_pass http://sat_mutagen_api;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location / {
        try_files $uri $uri/ /index.html;
    }
}

upstream sat_mutagen_api {
    server 127.0.0.1:__API_PORT__;
}
""",
        encoding="utf-8",
    )


def patch_package_json(dst: Path) -> None:
    pkg = dst / "package.json"
    if not pkg.is_file():
        return
    data = json.loads(pkg.read_text(encoding="utf-8"))
    data["name"] = "rhapsody2-ui"
    data["private"] = False
    scripts = data.get("scripts") or {}
    scripts["preview"] = "vite preview --host"
    data["scripts"] = scripts
    pkg.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def write_readme(dst: Path) -> None:
    (dst / "README.md").write_text(
        """# Rhapsody2 UI

Web interface for saturation mutagenesis analysis (legacy UniProt lookups, custom PDB + Rhapsody2, and Diamond BLAST batching).


- Python 3.10+
- Node.js 20+ (for the frontend build)
- Redis and Celery (for long-running custom jobs)
- Rhapsody2 and Diamond tooling (configure paths in `.env.backend`)


```bash
cp backend/.env.example .env.backend


python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
export VITE_DEV_API_PROXY=http://127.0.0.1:$API_PORT   # set API_PORT in .env.backend first
npm ci && npm run dev
```

In another terminal, start Redis, Celery worker, and Celery beat per your deployment docs.


See `deploy/systemd/INSTALL.txt`.


```bash
python3 scripts/aggregate_metrics.py --data-root ./data
```

Optional admin API: set `METRICS_TOKEN` in `.env.backend`, then `GET /api/admin/metrics` with header `X-Metrics-Token`.


See LICENSE file. Third-party components (Mol*, Plotly, etc.) have their own licenses.
""",
        encoding="utf-8",
    )


def write_gitignore(dst: Path) -> None:
    (dst / ".gitignore").write_text(
        """node_modules/
dist/
dist-ssr/
*.local
.env
.env.backend
.env.local
.env.production
data/
__pycache__/
*.pyc
.pytest_cache/
.vscode/
.idea/
.DS_Store
*.log
""",
        encoding="utf-8",
    )


def should_skip(path: Path, rel: str = "") -> bool:
    parts = set(path.parts)
    if parts & SKIP_DIRS:
        return True
    if path.name in SKIP_FILES:
        return True
    if path.suffix in (".pyc", ".pyo"):
        return True
    rel = rel or (path.relative_to(SRC).as_posix() if path.is_relative_to(SRC) else path.as_posix())
    if rel == "src/assets/background_color.py":
        return True
    if rel.startswith("backend/demo_data/"):
        return True
    return False


def copy_tree(src_rel: str) -> None:
    src_dir = SRC / src_rel
    if not src_dir.exists():
        return
    for root, dirs, files in os.walk(src_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        root_path = Path(root)
        for name in files:
            src_file = root_path / name
            rel = src_file.relative_to(SRC).as_posix()
            if should_skip(src_file, rel):
                continue
            if rel.startswith("deploy/"):
                continue
            dst_file = DST / rel
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            raw = src_file.read_text(encoding="utf-8", errors="replace")
            dst_file.write_text(sanitize(raw, rel), encoding="utf-8")


def main() -> None:
    if DST.exists():
        shutil.rmtree(DST)
    DST.mkdir(parents=True)

    for name in COPY_TOP:
        src = SRC / name
        if src.is_file():
            rel = name
            raw = src.read_text(encoding="utf-8", errors="replace")
            (DST / name).write_text(sanitize(raw, rel), encoding="utf-8")

    for d in COPY_DIRS:
        copy_tree(d)

    for name in COPY_SCRIPTS:
        src = SRC / name
        if src.is_file():
            raw = src.read_text(encoding="utf-8", errors="replace")
            text = sanitize(raw, name)
            text = re.sub(r"http://\$\{IP\}:[0-9]+", "http://${IP}", text)
            text = re.sub(r":[0-9]+/api/health", "/api/health", text)
            (DST / name).write_text(text, encoding="utf-8")

    pub = SRC / "public"
    if pub.is_dir():
        if (DST / "public").exists():
            shutil.rmtree(DST / "public")
        shutil.copytree(pub, DST / "public", ignore=shutil.ignore_patterns(*SKIP_DIRS))

    write_public_vite(DST)
    write_systemd_units(DST / "deploy" / "systemd")
    write_nginx_example(DST / "deploy" / "nginx")
    write_env_examples(DST)
    write_public_config(DST / "backend")
    agg = DST / "scripts" / "aggregate_metrics.py"
    if agg.is_file():
        t = agg.read_text(encoding="utf-8")
        t = re.sub(
            r'default=os\.getenv\("DATA_ROOT", "[^"]*"\)',
            'default=os.getenv("DATA_ROOT", "./data")',
            t,
        )
        agg.write_text(strip_python_comments(t), encoding="utf-8")

    patch_package_json(DST)
    write_readme(DST)
    write_gitignore(DST)

    if (SRC / "LICENSE").is_file():
        shutil.copy2(SRC / "LICENSE", DST / "LICENSE")
    else:
        (DST / "LICENSE").write_text(
            "MIT License\n\nCopyright (c) 2026 SAT-Mutagen contributors\n\n"
            "Permission is hereby granted, free of charge, to any person obtaining a copy "
            "of this software and associated documentation files (the \"Software\"), to deal "
            "in the Software without restriction, including without limitation the rights "
            "to use, copy, modify, merge, publish, distribute, sublicense, and/or sell "
            "copies of the Software, and to permit persons to whom the Software is furnished "
            "to do so, subject to the following conditions:\n\n"
            "The above copyright notice and this permission notice shall be included in all "
            "copies or substantial portions of the Software.\n\n"
            "THE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR "
            "IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, "
            "FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE "
            "AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, "
            "WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN "
            "CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.\n",
            encoding="utf-8",
        )

    print(f"Public repo written to: {DST}")
    print("Next: cd Rhapsody2-ui && git init && git add . && git commit -m 'Initial public release'")


if __name__ == "__main__":
    main()
