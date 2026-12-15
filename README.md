# Binance Bot Multi-Agent Assistant

Sistem **multi-agent 6 peran** berbasis **LangGraph** (`StateGraph` + checkpointing) yang dirancang khusus untuk membantu pengembangan kode (*coding*) dan rekayasa sistem *trading* pada repositori [`binance-bot.py`](https://github.com/ruhyatnar/binance-bot.py).

Dirancang **agy-native tanpa membutuhkan API key provider eksternal** — secara default setiap peran dijalankan lewat sesi `agy` CLI (Antigravity CLI) lokal yang sudah terautentikasi, dengan akses penuh ke tool workspace dan MCP (`codegraph`, `context7`, `playwright`). Dukungan provider eksternal (`google`, `openai`, `anthropic`) tetap tersedia sebagai opsi tambahan.

---

## Fitur Utama

- **Zero External API Keys (Default `--provider agy`)**: Memanfaatkan sesi lokal `agy CLI` secara langsung tanpa perlu `GOOGLE_API_KEY`, `OPENAI_API_KEY`, atau `ANTHROPIC_API_KEY`.
- **6 Agent Spesialis dengan Least-Privilege**: Pemisahan tegas antara peran *read-only* (`architecture`, `researcher`, `planner`, `reviewer`) dan peran *write/test* (`executor`, `debugger_tester`).
- **Orkestrasi LangGraph `StateGraph`**: Mendukung mode `plan-only` (audit & rencana tanpa mengubah file) serta mode `full` lengkap dengan *feedback loop* otomatis dari `reviewer` kembali ke `executor` (dibatasi `--max-iterations`) dan *checkpointing* (`InMemorySaver`).
- **Guardrails Keselamatan Trading & Rahasia**: Menjaga independensi `exchange.testnet` vs `risk.paper_trading`, melarang aktivasi `armed_for_live_orders` pada default/test, serta memblokir akses ke `.env`, `keys/`, `config/config.yaml`, dan `data/bot_audit.db`.
- **Dual Workflow**: Dapat dipakai secara **interaktif langsung di dalam `agy CLI`** (via 6 custom agent + skill `binance-bot-multiagent`) maupun secara **terstruktur lewat CLI LangGraph (`binance-assistant`)** dan **Python API**.
- **Template Siap Pasang**: Menyertakan salinan portabel `.agents/` beserta skrip instalasi (`scripts/install_agy_templates.sh`) dan skrip verifikasi aman (`verify_bot.sh`).
- **Siap Digunakan dengan Codex**: Menyertakan `AGENTS.md` untuk repo ini dan skill Codex `binance-bot-codex` untuk repo target, lengkap dengan installer user-scope atau project-scope.

---

## Arsitektur 6 Agent

```mermaid
flowchart LR
    START([START]) --> architecture
    architecture --> researcher
    researcher --> planner
    planner -- "mode = plan-only" --> END([END])
    planner -- "mode = full" --> executor
    executor --> debugger_tester
    debugger_tester --> reviewer
    reviewer -- "APPROVED atau iteration >= max_iterations" --> END
    reviewer -- "CHANGES_REQUESTED (iteration < max_iterations)" --> executor
```

| Tahap | Node LangGraph | Custom Agent `agy` | Hak Akses | Tanggung Jawab Utama |
| :---: | :--- | :--- | :--- | :--- |
| 1 | `architecture` | `bot-architecture` | Read-only (`--mode=plan`) | Audit batas modul (`core/`, `strategy/`, `server/`, `webui/`, `config/`) dan invarian keselamatan trading |
| 2 | `researcher` | `bot-researcher` | Read-only (`--mode=plan`) | Telusuri codebase via Codegraph, cek kontrak library eksternal via Context7, petakan test & fixture |
| 3 | `planner` | `bot-planner` | Read-only (`--mode=plan`) | Susun rencana implementasi minimal (Ponytail YAGNI), checklist risiko trading, dan perintah verifikasi `./venv/bin/python` |
| 4 | `executor` | `bot-executor` | Write + Command | Terapkan perubahan bedah (`edit_file`) & tambah unit/regression test; tangani feedback retry dari tester & reviewer |
| 5 | `debugger_tester` | `bot-debugger-tester` | Read + Command | Jalankan `pytest`, `compileall`, `check_env_drift.py`, `doctor --skip-rest --skip-port`, `npm run check:js` / `verify_bot.sh` |
| 6 | `reviewer` | `bot-reviewer` | Read-only + `git diff` snapshot | Audit diff, keselamatan trading, higienitas rahasia, dan bukti test -> `APPROVED:` atau `CHANGES_REQUESTED:` |

---

## Prasyarat

- **Python** `>= 3.11`
- **[`uv`](https://docs.astral.sh/uv/)** (package & virtualenv manager)
- **`agy` CLI** terpasang di `PATH` dan sudah terautentikasi (untuk mode default `--provider agy`)
- Repositori target **[`binance-bot.py`](https://github.com/ruhyatnar/binance-bot.py)** (default dicari di `~/binance-bot.py`, dapat diubah lewat `--repo` atau `BINANCE_BOT_REPO`)

---

## Instalasi Cepat

### 1. Clone & Install Dependensi

```bash
git clone https://github.com/ruhyatnar/binance-bot-assistant.git
cd binance-bot-assistant
uv sync --dev
```

### 2. Pasang Template 6 Agent & Skill ke `binance-bot.py`

Skrip ini menyalin 6 custom agent (`bot-*.md`) dan skill `binance-bot-multiagent` (termasuk `verify_bot.sh`) ke folder `.agents/` milik repo `binance-bot.py` tanpa menimpa agent lain yang sudah ada:

```bash
# Preview terlebih dahulu (opsional)
./scripts/install_agy_templates.sh --dry-run ~/binance-bot.py

# Pasang ke ~/binance-bot.py (atau ganti dengan path repo Anda)
./scripts/install_agy_templates.sh ~/binance-bot.py
```

### 2a. Pasang Skill Codex (Opsional)

Skill Codex dapat dipasang untuk semua repo milik pengguna atau hanya ke repo target. Installer menjaga file yang sudah ada; gunakan `--force` untuk menyinkronkan file skill dari template terbaru.

```bash
# Pasang ke profil Codex pengguna: $HOME/.agents/skills/binance-bot-codex
./scripts/install_codex_skill.sh --user

# Atau pasang sebagai skill project di repo binance-bot.py
./scripts/install_codex_skill.sh ~/binance-bot.py

# Preview dan sinkronisasi pembaruan
./scripts/install_codex_skill.sh --dry-run --user
./scripts/install_codex_skill.sh --force --user
```

Mulai ulang sesi Codex agar skill baru dimuat. Untuk Codex di repo assistant ini, `AGENTS.md` sudah berlaku otomatis.

### 3. Verifikasi Kesiapan Environment

```bash
uv run binance-assistant --check --repo ~/binance-bot.py
```

Output sehat akan menampilkan status `[OK]` untuk `agy` CLI, target repo, virtualenv `./venv/bin/python`, skill, `verify_bot.sh`, seluruh 6 custom agent, dan kompilasi LangGraph `StateGraph`.

---

## Cara Penggunaan

### Opsi 1: Langsung di Dalam `agy CLI` (Interaktif)

Buka `agy` dari direktori repositori `binance-bot.py`:

```bash
cd ~/binance-bot.py
agy
```

Di dalam sesi `agy`, seluruh custom agent dan skill otomatis terdeteksi:
- Lihat daftar agent terdaftar: `/agents` atau dari shell `agy agents`.
- Jalankan orkestrasi 6 agent lewat skill:
  > *"Gunakan skill binance-bot-multiagent untuk mengaudit validasi stop-loss dan risk limit di core/risk_manager.py"*
- Atau panggil 1 agent spesialis secara langsung:
  ```bash
  agy --agent bot-reviewer "Audit perubahan lokal di working tree terhadap keselamatan trading"
  ```

### Opsi 2: Orkestrasi LangGraph CLI (`binance-assistant`, Default `--provider agy`)

Jalankan pipeline `StateGraph` LangGraph dari terminal (tetap **tanpa API key eksternal**):

```bash
# Cetak diagram Mermaid dari StateGraph terkompilasi
uv run binance-assistant --show-graph

# Mode read-only (audit + riset + rencana saja, tidak mengubah file)
uv run binance-assistant --mode plan-only \
  "Audit penanganan stale WebSocket dan reconnect di core/depth_manager.py"

# Mode full 6-agent pipeline (architecture -> researcher -> planner -> executor -> debugger_tester -> reviewer)
uv run binance-assistant \
  "Tambahkan validasi batas slippage di strategy/trade_policy.py beserta unit test"

# Override model, reasoning effort, atau max iterasi reviewer -> executor
uv run binance-assistant \
  --model gemini-4-neon-high \
  --effort medium \
  --max-iterations 3 \
  --mode plan-only \
  "Review arsitektur reconciliation order di core/executor.py"
```

### Opsi 3 (Opsional): Menggunakan External LLM Provider

Jika ingin menggunakan API provider eksternal langsung dengan workspace tools bawaan (`src/binance_bot_assistant/tools.py`):

```bash
uv sync --extra google      # butuh GOOGLE_API_KEY
uv sync --extra openai      # butuh OPENAI_API_KEY
uv sync --extra anthropic   # butuh ANTHROPIC_API_KEY

uv run binance-assistant --provider google --mode plan-only "Audit core/risk_manager.py"
```

---

## Referensi Cepat CLI & Makefile

### Flag CLI Utama (`uv run binance-assistant --help`)

| Flag | Default | Keterangan |
| :--- | :--- | :--- |
| `task` | *(interaktif / stdin)* | Tugas atau prompt untuk tim 6 agent |
| `--repo PATH` | `$BINANCE_BOT_REPO` atau `~/binance-bot.py` | Path ke repositori `binance-bot.py` |
| `--provider` | `$LLM_PROVIDER` atau `agy` | Backend: `agy`, `google`, `openai`, `anthropic` |
| `--mode` | `full` | `full` (6 agent + loop review) atau `plan-only` (read-only 3 agent awal) |
| `--model NAME` | `None` | Override nama model untuk `agy` atau LLM eksternal |
| `--effort LEVEL` | `None` | Reasoning effort untuk `agy`: `none`, `low`, `medium`, `high`, `xhigh`, `max` |
| `--agy-write-mode` | `auto` | Mode eksekusi `agy` untuk peran write/test: `auto`, `accept-edits`, `plan` |
| `--dangerously-skip-permissions` | `False` | Teruskan flag skip permission ke `agy` khusus peran write/test (gunakan hati-hati) |
| `--timeout SECONDS` | `300` | Batas waktu per agent untuk panggilan `agy` |
| `--max-iterations N` | `2` | Batas maksimum siklus `executor -> debugger_tester -> reviewer` (`>= 1`) |
| `--thread-id ID` | *(auto-generated)* | Thread ID untuk checkpointer LangGraph (`InMemorySaver`) |
| `--check` | `False` | Verifikasi kesiapan environment, `agy`, template `.agents/`, dan kompilasi graph |
| `--show-graph` | `False` | Cetak diagram Mermaid dari `StateGraph` dan keluar |

### Target Makefile

```bash
make format             # Format & auto-fix lint dengan ruff
make lint               # Cek lint & format dengan ruff
make test               # Jalankan seluruh unit test (pytest)
make check              # Jalankan self-check environment (REPO=~/binance-bot.py)
make install-templates  # Pasang template .agents/ ke REPO (default ~/binance-bot.py)
make install-codex-skill # Pasang skill Codex project-scope ke REPO
```

---

## Struktur Repositori

```text
binance_bot_assistant/
├── README.md                                  # Ringkasan & quickstart (dokumen ini)
├── LICENSE                                    # Lisensi MIT
├── Makefile                                   # Shortcut format, lint, test, check, dan installer
├── pyproject.toml                             # Konfigurasi paket standalone, ruff, dan pytest
├── uv.lock                                    # Lockfile dependensi PyPI
├── docs/
│   ├── ARCHITECTURE.md                        # Desain StateGraph, state schema, AgyRunner & LLM loop
│   ├── USAGE_GUIDE.md                         # Panduan pemakaian detail, resep skenario, & Python API
│   ├── SAFETY_AND_SECURITY.md                 # Invarian trading, matriks hak akses, & guardrails
│   └── DEVELOPMENT.md                         # Panduan pengembangan, testing, & troubleshooting
├── scripts/
│   ├── install_agy_templates.sh               # Installer custom agent dan skill agy
│   └── install_codex_skill.sh                 # Installer skill Codex user/project-scope
├── templates/
│   └── .agents/
│       ├── agents/                            # 6 definisi custom agent agy (bot-*.md)
│       ├── skills/binance-bot-multiagent/     # Skill agy, referensi arsitektur, & verify_bot.sh
│       └── skills/binance-bot-codex/          # Skill Codex, referensi arsitektur, & verify_bot.sh
├── src/binance_bot_assistant/
│   ├── __init__.py                            # Public Python API exports
│   ├── state.py                               # TypedDict AssistantState & literal types
│   ├── prompts.py                             # Role order, mapping agent, & domain system prompts
│   ├── agy_runner.py                          # Zero-API-key runner berbasis agy --print JSON
│   ├── tools.py                               # Workspace-scoped tools + path/secret guards
│   ├── agents.py                              # 6 node factory, git snapshot, verdict parser, tool loop
│   ├── graph.py                               # Kompilasi LangGraph StateGraph & routing kondisional
│   └── cli.py                                 # Entrypoint CLI binance-assistant & self-check
└── tests/
    ├── test_agy_runner.py                     # Unit test AgyRunner, JSON parser, & timeout
    ├── test_cli.py                            # Unit test argparser, --show-graph, & --check
    ├── test_graph.py                          # Unit test StateGraph routing, retry loop, & git snapshot
    └── test_tools.py                          # Unit test path-traversal, secret guard, & surgical edit
```

---

## Dokumentasi Lengkap

- **[Arsitektur & Desain Teknis (`docs/ARCHITECTURE.md`)](docs/ARCHITECTURE.md)** — detail `StateGraph`, skema `AssistantState`, cara kerja `AgyRunner`, *tool loop* provider eksternal, dan alur data antar-node.
- **[Panduan Penggunaan & Python API (`docs/USAGE_GUIDE.md`)](docs/USAGE_GUIDE.md)** — panduan langkah demi langkah, resep skenario coding & trading nyata, referensi lengkap CLI & env vars, serta integrasi programmatic.
- **[Keselamatan Trading & Keamanan (`docs/SAFETY_AND_SECURITY.md`)](docs/SAFETY_AND_SECURITY.md)** — invarian wajib `binance-bot.py`, matriks hak akses *least-privilege*, proteksi path & rahasia 2 lapis.
- **[Pengembangan, Pengujian & Troubleshooting (`docs/DEVELOPMENT.md`)](docs/DEVELOPMENT.md)** — setup dev, arsitektur unit test, konvensi kode, dan solusi kendala umum.

---

## Lisensi

Dirilis di bawah lisensi [MIT](LICENSE).
