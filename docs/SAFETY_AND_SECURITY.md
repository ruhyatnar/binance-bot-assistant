# Keselamatan Trading & Keamanan Sistem

Karena `binance_bot_assistant` beroperasi pada repositori bot trading uang riil (`binance-bot.py`), keselamatan operasional (*trading safety*), isolasi rahasia (*secret hygiene*), dan prinsip hak akses minimal (*least privilege*) ditegakkan secara berlapis — baik di level prompt, definisi agent `agy`, maupun lapisan kode Python.

---

## 1. Invarian Keselamatan Trading (`binance-bot.py`)

Aturan berikut bersifat **non-negotiable** di seluruh 6 agent (tertanam di `SHARED_INVARIANTS` pada `src/binance_bot_assistant/prompts.py` dan di semua file `templates/.agents/agents/bot-*.md`):

1. **Independensi Flag `exchange.testnet` dan `risk.paper_trading`**:
   - `exchange.testnet` memilih endpoint Binance Testnet vs Mainnet.
   - `risk.paper_trading` memilih simulasi broker lokal (`core/paper_broker.py`) vs pengiriman order nyata ke bursa.
   - Keduanya **tidak saling menggantikan** dan tidak boleh disamakan dalam kode, konfigurasi, maupun test.
2. **Gerbang Live Arming (`armed_for_live_orders`)**:
   - Wajib tetap `false` di `config/config.example.yaml`, setup wizard, default kode, dan unit test.
   - Agent dilarang melonggarkan hard risk limits (batas posisi, drawdown, loss-streak, cooldown) demi memaksa entry atau meloloskan test.
3. **Integritas Backtest & Strategi**:
   - Perubahan pada `scripts/backtest.py` atau `strategy/validation.py` harus mempertahankan pemisahan train/test kronologis dan bebas dari *look-ahead bias* / *data leakage*.
4. **Isolasi Pengujian & Toolchain**:
   - Seluruh perintah Python verifikasi harus memakai `./venv/bin/python` milik target repo (bukan `python` atau `pytest` global).
   - Verifikasi `doctor` harus selalu dijalankan dengan `--skip-rest --skip-port` agar tidak menghubungi API Binance atau bentrok dengan port bot yang sedang aktif.
   - Playwright E2E (`npx playwright test`) hanya boleh menyasar instance disposable terisolasi lewat `BOT_E2E_URL`, **tidak pernah** ke bot trading yang sedang berjalan.
   - Agent dilarang menghapus `data/bot_audit.db`, `-wal`, `-shm`, atau file instance lock.

---

## 2. Matriks Hak Akses (Least-Privilege)

### A. Lapisan Native `agy` (`templates/.agents/agents/bot-*.md` + `AgyRunner`)

| Agent | `tools:` di `.agents/agents/` | `commandExecutionPolicy` | Mode `AgyRunner` | Akses MCP (`inheritMcp`) |
| :--- | :--- | :--- | :--- | :--- |
| `bot-architecture` | `read_file`, `search_web`, `send_message` | `"off"` | `plan` (terkunci) | `codegraph`, `context7`, `playwright` |
| `bot-researcher` | `read_file`, `search_web`, `send_message` | `"off"` | `plan` (terkunci) | `codegraph`, `context7`, `playwright` |
| `bot-planner` | `read_file`, `search_web`, `send_message` | `"off"` | `plan` (terkunci) | `codegraph`, `context7`, `playwright` |
| `bot-executor` | `read_file`, `edit_file`, `write_file`, `run_command`, `search_web`, `send_message` | `auto` | `--agy-write-mode` (default `auto`) | `codegraph`, `context7`, `playwright` |
| `bot-debugger-tester` | `read_file`, `run_command`, `search_web`, `send_message` | `auto` | `--agy-write-mode` (default `auto`) | `codegraph`, `context7`, `playwright` |
| `bot-reviewer` | `read_file`, `run_command` *(khusus git read-only)*, `search_web`, `send_message` | `auto` *(interaktif)* | `plan` (terkunci di LangGraph; git diff disuntikkan langsung) | `codegraph`, `context7`, `playwright` |

> **Catatan teknis `agy`**:
> - `AgyRunner` selalu menambahkan `--disable-slash-commands` untuk mencegah ekspansi perintah tidak terduga dari konten prompt.
> - Untuk seluruh peran di `READ_ONLY_ROLES` (`architecture`, `researcher`, `planner`, `reviewer`), `AgyRunner` **memaksa `--mode=plan`** dan **tidak pernah** meneruskan `--dangerously-skip-permissions`.
> - Saat `bot-reviewer` dijalankan oleh `LangGraph`, `reviewer_node` mengumpulkan snapshot `git status --short` dan `git diff` secara read-only di sisi Python lalu menyuntikkannya ke prompt reviewer — sehingga reviewer tetap melihat diff aktual tanpa membutuhkan izin shell mutatif.

### B. Lapisan External LLM (`src/binance_bot_assistant/tools.py`)

Saat memakai `--provider google|openai|anthropic`, setiap peran hanya mendapat *toolset* sesuai tingkat risikonya:
- **`read`** (`architecture`, `researcher`, `planner`, `reviewer`): `list_files`, `read_file`, `search_code`, `git_status`, `git_diff`.
- **`test`** (`debugger_tester`): seluruh tool `read` + `run_command`.
- **`write`** (`executor`): seluruh tool `read` + `edit_file`, `write_file`, `run_command`.

---

## 3. Proteksi Path & Rahasia di `tools.py`

### Pencegahan Path Traversal (`resolve_safe_path`)

Setiap operasi file memvalidasi path target dengan `Path.resolve()` diikuti `target.is_relative_to(base)`. Pendekatan ini secara khusus menutup celah *sibling-prefix bypass* (misalnya `../binance-bot.py-evil/secret.txt` terhadap root `binance-bot.py`).

### Daftar File Sensitif yang Diblokir

| Operasi | Path / Pola yang Diblokir | Pengecualian Aman |
| :--- | :--- | :--- |
| **Read (`read_file`)** | `.env`, `.envrc`, `.env.*`, `keys/**`, `secrets/**`, `*.pem`, `*.key` | `.env.example` diizinkan untuk dibaca |
| **Write / Edit (`write_file`, `edit_file`)** | Semua yang diblokir Read **+** `config/config.yaml`, `data/**`, `*.db`, `*.db-wal`, `*.db-shm` | `config/config.example.yaml` diizinkan untuk diedit bila diperlukan |
| **Search (`search_code`)** | Mengecualikan `.git`, `venv`, `.venv`, `node_modules`, `__pycache__`, `.codegraph`, `keys`, `data`, `.env`, `*.pem`, `*.key`, serta selalu memakai `--` sebelum pola grep agar pola berawalan `-` tidak ditafsirkan sebagai flag | — |

### Pengaman Tambahan

- **Surgical Edit Guard (`edit_file`)**: Menolak perubahan jika `old_text` kosong, tidak ditemukan (`0` match), atau ambigu (`> 1` match), mencegah penimpaan tak sengaja pada file besar seperti `core/executor.py` (~274 KB) atau `server/app.py` (~100 KB).
- **Bounded Command Timeout (`run_command`)**: Timeout dibatasi pada rentang `[1, 300]` detik dan output dipotong pada 4.000 karakter terakhir untuk `stdout` dan `stderr`.

---

## 4. Panduan Aman Sebelum Menjalankan Mode `full`

1. **Pastikan working tree `binance-bot.py` bersih** (atau buat branch khusus terlebih dahulu, mis. `git checkout -b feat/risk-guard`) agar semua perubahan dari `executor` mudah di-review dan di-revert bila perlu.
2. **Mulai dari `--mode plan-only`** untuk tugas berisiko tinggi (order execution, risk manager, auth, database) sebelum menjalankan `--mode full`.
3. **Hindari `--dangerously-skip-permissions`** kecuali Anda menjalankan di lingkungan sandbox/terisolasi yang sudah dipahami risikonya; default `--agy-write-mode auto` sudah mencukupi untuk mayoritas tugas development.
4. **Selalu tinjau `git diff` dan `git status`** setelah pipeline selesai sebelum melakukan `git commit` di repo `binance-bot.py` — pastikan tidak ada file rahasia atau konfigurasi lokal yang ikut berubah.
