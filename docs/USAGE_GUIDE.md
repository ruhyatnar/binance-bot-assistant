# Panduan Penggunaan & Python API

Dokumen ini membahas instalasi template, penggunaan sehari-hari baik lewat **native `agy CLI`** maupun **LangGraph CLI (`binance-assistant`)**, resep skenario nyata untuk `binance-bot.py`, hingga pemakaian secara programmatic lewat **Python API**.

---

## 1. Setup & Verifikasi Awal

### Instalasi Paket

```bash
git clone https://github.com/ruhyatnar/binance-bot-assistant.git
cd binance-bot-assistant
uv sync --dev
```

### Pemasangan Template Custom Agents & Skill ke `binance-bot.py`

Template yang disertakan di `templates/.agents/` mencakup:
- 6 custom agent: `bot-architecture.md`, `bot-researcher.md`, `bot-planner.md`, `bot-executor.md`, `bot-debugger-tester.md`, `bot-reviewer.md`
- 1 skill orkestrasi: `binance-bot-multiagent/` (`SKILL.md`, `references/binance-bot-architecture.md`, `scripts/verify_bot.sh`)

Jalankan skrip instalasi:

```bash
# Cek daftar file yang akan disalin (tidak menulis apa pun)
./scripts/install_agy_templates.sh --dry-run ~/binance-bot.py

# Pasang template ke repo target
./scripts/install_agy_templates.sh ~/binance-bot.py
```

Atau menggunakan `Makefile`:

```bash
make install-templates REPO=~/binance-bot.py
```

Skrip ini hanya menulis file `bot-*.md` dan folder `binance-bot-multiagent/`; custom agent lain (mis. `orchestrator.md`) tidak akan tersentuh.

### Self-Check Environment

```bash
uv run binance-assistant --check --repo ~/binance-bot.py
```

Pemeriksaan yang dilakukan `--check`:
1. Ketersediaan binary `agy` di `PATH` (jika `--provider agy`).
2. Keberadaan direktori repositori target (`--repo`).
3. Keberadaan virtualenv target `<repo>/venv/bin/python`.
4. Keberadaan `<repo>/.agents/skills/binance-bot-multiagent/SKILL.md`.
5. Keberadaan & izin eksekusi `<repo>/.agents/skills/binance-bot-multiagent/scripts/verify_bot.sh`.
6. Kelengkapan ke-6 custom agent `.agents/agents/bot-*.md`.
7. Kompilasi LangGraph `StateGraph` (memastikan 6 node terpasang dengan benar).

---

## 2. Penggunaan Native di dalam `agy CLI`

Mode ini cocok untuk pekerjaan **interaktif** — Anda bisa berdiskusi, meninjau rencana sebelum dieksekusi, atau memanggil satu spesialis saja.

### Memverifikasi Custom Agent di `agy`

```bash
cd ~/binance-bot.py
agy agents
```

Pastikan keenam agent (`bot-architecture`, `bot-researcher`, `bot-planner`, `bot-executor`, `bot-debugger-tester`, `bot-reviewer`) muncul di daftar.

### Menjalankan Full Pipeline atau Audit via Skill

Masuk ke `agy` di direktori `binance-bot.py`:

```bash
cd ~/binance-bot.py
agy
```

Contoh prompt di dalam `agy`:
- **Mode Audit / Plan-Only**:
  > *"Gunakan skill binance-bot-multiagent (mode Audit/Plan-Only) untuk menganalisis risiko race condition pada reconciliation order di core/executor.py."*
- **Mode Full Pipeline**:
  > *"Gunakan skill binance-bot-multiagent untuk menambahkan guard batas maksimum spread sebelum entry di strategy/trade_policy.py beserta unit test-nya."*

### Memanggil 1 Agent Spesialis Secara Langsung

```bash
cd ~/binance-bot.py

# Review perubahan git yang belum di-commit
agy --agent bot-reviewer "Review perubahan lokal saat ini untuk keselamatan trading dan regression risk"

# Riset cepat lokasi simbol & test terkait
agy --agent bot-researcher "Petakan semua caller check_order_limits di core/ dan tests/"

# Jalankan verifikasi penuh lewat debugger/tester
agy --agent bot-debugger-tester "Jalankan verify_bot.sh dan laporkan jika ada test yang gagal"
```

---

## 3. Penggunaan LangGraph CLI (`binance-assistant`)

Mode ini cocok untuk menjalankan alur **terstruktur dan deterministik** berbasis `StateGraph` LangGraph dengan streaming output tiap tahap dan *retry loop* otomatis.

### Referensi Lengkap Argumen CLI

| Argumen | Tipe / Pilihan | Default | Deskripsi |
| :--- | :--- | :--- | :--- |
| `task` | `str` (opsional) | prompt stdin / TTY | Deskripsi tugas. Jika dikosongkan di terminal interaktif, CLI akan menanyakan input; jika di-pipe (`echo "..." \| ...`), CLI membaca dari `stdin` |
| `--repo` | `PATH` | `$BINANCE_BOT_REPO` atau `~/binance-bot.py` | Path direktori repositori `binance-bot.py` |
| `--provider` | `agy`, `google`, `openai`, `anthropic` | `$LLM_PROVIDER` atau `agy` | Backend model. `agy` tidak butuh API key |
| `--mode` | `full`, `plan-only` | `full` | `plan-only` berhenti setelah `planner` (100% read-only); `full` menjalankan seluruh 6 agent + loop review |
| `--model` | `str` | `None` | Override model (contoh untuk `agy`: `gemini-4-neon-high`, `gemini-4-hydrogen-low`) |
| `--effort` | `none`, `low`, `medium`, `high`, `xhigh`, `max` | `None` | Tingkat reasoning effort untuk backend `agy` |
| `--agy-write-mode` | `auto`, `accept-edits`, `plan` | `auto` | Mode `agy` untuk peran write/test (`executor`, `debugger_tester`). Peran read-only selalu menggunakan `plan` |
| `--dangerously-skip-permissions` | flag boolean | `False` | Meneruskan `--dangerously-skip-permissions` ke `agy` hanya untuk peran write/test |
| `--timeout` | `int` (detik) | `300` | Timeout per pemanggilan agent `agy` |
| `--max-iterations` | `int` (`>= 1`) | `2` | Batas iterasi maksimum loop `executor -> debugger_tester -> reviewer` |
| `--thread-id` | `str` | `binance-bot-<8 hex>` | ID thread untuk checkpointer LangGraph |
| `--check` | flag boolean | `False` | Jalankan self-check environment lalu keluar |
| `--show-graph` | flag boolean | `False` | Cetak diagram Mermaid dari `StateGraph` lalu keluar |

### Exit Codes

| Kode | Arti |
| :---: | :--- |
| `0` | Sukses (workflow selesai, `--check` lulus, atau `--show-graph` tercetak) |
| `1` | Error konfigurasi, task kosong, `--check` gagal, atau error runtime (`AgyRunnerError` / `RuntimeError`) |
| `2` | Argumen tidak valid (mis. `--repo` tidak ditemukan atau `--max-iterations < 1`) |

### Environment Variables

| Variabel | Dipakai Oleh | Keterangan |
| :--- | :--- | :--- |
| `BINANCE_BOT_REPO` | CLI & `tools.py` | Default path repositori target bila `--repo` tidak diberikan |
| `LLM_PROVIDER` | CLI | Default nilai `--provider` (fallback: `agy`) |
| `GEMINI_MODEL` | `--provider google` | Default model Google Gemini (fallback: `gemini-2.5-flash`) |
| `OPENAI_MODEL` | `--provider openai` | Default model OpenAI (fallback: `gpt-4o`) |
| `ANTHROPIC_MODEL` | `--provider anthropic` | Default model Anthropic (fallback: `claude-3-5-sonnet-latest`) |
| `GOOGLE_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` | Provider eksternal opsional | **Tidak diperlukan** saat memakai default `--provider agy` |

---

## 4. Resep Skenario Nyata

### Skenario A — Audit Risiko & Rencana Perubahan (Aman, Read-Only)

Gunakan `--mode plan-only` sebelum melakukan perubahan sensitif di `core/risk_manager.py` atau `core/executor.py`:

```bash
uv run binance-assistant --mode plan-only \
  "Audit interaksi daily_loss_limit, cooldown, dan armed_for_live_orders di core/risk_manager.py"
```

### Skenario B — Implementasi Fitur + Regression Test End-to-End

```bash
uv run binance-assistant --mode full --max-iterations 2 \
  "Tambahkan guard validasi min_notional sebelum submit order di core/risk_manager.py beserta unit test di tests/"
```

### Skenario C — Memasok Prompt Panjang via Stdin / File

```bash
cat <<'EOF' | uv run binance-assistant --mode plan-only
Analisis kemungkinan look-ahead bias pada scripts/backtest.py dan strategy/validation.py:
1. Periksa pemisahan data train/test kronologis.
2. Periksa kalkulasi indikator agar tidak memakai candle masa depan.
3. Susun rencana perbaikan minimal beserta test verifikasinya.
EOF
```

### Skenario D — Menjalankan Skrip Verifikasi `binance-bot.py` Secara Mandiri

Setelah template terpasang di `~/binance-bot.py`, Anda juga dapat menjalankan `verify_bot.sh` kapan saja tanpa memanggil agent:

```bash
cd ~/binance-bot.py

# Cek cepat (compileall + env drift + doctor --skip-rest --skip-port + JS check)
./.agents/skills/binance-bot-multiagent/scripts/verify_bot.sh --fast

# Cek cepat + targeted pytest
./.agents/skills/binance-bot-multiagent/scripts/verify_bot.sh tests/test_risk_manager_enhancements.py

# Verifikasi penuh (termasuk seluruh test suite pytest)
./.agents/skills/binance-bot-multiagent/scripts/verify_bot.sh
```

---

## 5. Penggunaan Programmatic (Python API)

Paket ini mengekspor fungsi utama dari `binance_bot_assistant`:

### Menjalankan Graph dengan Backend `agy` Default

```python
from binance_bot_assistant import build_graph, make_initial_state

graph = build_graph(
    provider="agy",
    model=None,          # warisi model default agy
    timeout_seconds=300,
)

state = make_initial_state(
    task="Audit retry/backoff REST client di core/rest_client.py",
    repo_path="/path/to/binance-bot.py",
    workflow_mode="plan-only",
    max_iterations=2,
)
config = {"configurable": {"thread_id": "audit-rest-001"}}

final_state = graph.invoke(state, config=config)
print(final_state["plan"])

# Inspeksi state tersimpan dari InMemorySaver
snapshot = graph.get_state(config)
print("Iterasi:", snapshot.values["iteration"])
```

### Streaming Update per Node

```python
for event in graph.stream(state, config=config, stream_mode="updates"):
    for node_name, update in event.items():
        print(f"=== {node_name.upper()} ===")
        for msg in update.get("messages", []):
            print(msg.content)
```

### Menyuntikkan Custom `role_runner` atau Checkpointer Kustom

```python
from langgraph.checkpoint.memory import InMemorySaver
from binance_bot_assistant import build_graph, get_graph_mermaid, make_initial_state

def custom_runner(role: str, prompt: str, repo_path: str) -> str:
    if role == "reviewer":
        return "APPROVED: verified by custom runner"
    return f"[{role}] processed {len(prompt)} chars in {repo_path}"

graph = build_graph(role_runner=custom_runner, checkpointer=InMemorySaver())
result = graph.invoke(
    make_initial_state("Dry run", "/path/to/binance-bot.py"),
    config={"configurable": {"thread_id": "custom-1"}},
)
assert result["review_status"] == "approved"

# Ekspor definisi Mermaid dari compiled graph
print(get_graph_mermaid())
```
