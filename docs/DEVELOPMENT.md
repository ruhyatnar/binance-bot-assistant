# Panduan Pengembangan, Pengujian & Troubleshooting

Dokumen ini ditujukan bagi pengembang yang ingin memodifikasi, memperluas, menguji, atau men-debug `binance_bot_assistant`.

---

## 1. Setup Lingkungan Pengembangan

```bash
git clone https://github.com/ruhyatnar/binance-bot-assistant.git
cd binance-bot-assistant
uv sync --dev
```

Jika Anda juga ingin menguji backend provider LLM eksternal secara lokal:

```bash
uv sync --dev --extra all-providers
```

---

## 2. Perintah Kualitas Kode & Verifikasi

Gunakan target `Makefile` sebelum setiap commit:

```bash
make format   # uv run ruff format src tests && uv run ruff check --fix src tests
make lint     # uv run ruff check src tests && uv run ruff format --check src tests
make test     # uv run pytest tests
make check    # uv run binance-assistant --check --repo ~/binance-bot.py
```

Menjalankan satu file test atau filter pytest tertentu:

```bash
TEST="tests/test_graph.py -k retry" make test
```

### Konvensi Kode

- **Python**: `>= 3.11` dengan `from __future__ import annotations` dan type hints lengkap.
- **Linter & Formatter**: `ruff` (`line-length = 100`, aturan `E`, `F`, `I`, `UP`, `B`, mengabaikan `E501`).
- **Docstring & Komentar**: Gunakan single backticks (`` `code` ``), bukan gaya Sphinx double backticks.

---

## 3. Arsitektur Test Suite

Seluruh unit test di `tests/` bersifat **offline, cepat (< 2 detik), dan deterministik** (tidak memerlukan panggilan API eksternal maupun eksekusi `agy` nyata):

| File Test | Cakupan Pengujian |
| :--- | :--- |
| `tests/test_agy_runner.py` | Parsing JSON output bersih & noisy, error handling (`empty`, `FAILED`, invalid JSON), pembentukan argumen CLI (`--mode=plan` untuk read-only, `--agent`, `--model`, `--effort`, `--print-timeout`, `--dangerously-skip-permissions`, `--print=...`), fallback prompt saat workspace agent absen, nonzero exit, timeout, dan `truncate_context` |
| `tests/test_cli.py` | Default `--provider agy` dan `--mode full`, `--show-graph` mencetak node Mermaid, `--check` pada repo valid, penolakan repo tidak ada & `--max-iterations < 1` |
| `tests/test_graph.py` | `parse_review_verdict` (berbagai format Markdown), `extract_message_text` (string & content-block list), alur happy-path 6 node + persistensi checkpoint `InMemorySaver`, mode `plan-only` berhenti setelah `planner`, loop `CHANGES_REQUESTED` meneruskan `test_results` & `review_feedback` ke `executor`, batas `max_iterations`, `_run_tool_loop` + final synthesis turn, `get_graph_mermaid`, dan injeksi `Workspace Git Snapshot` ke `reviewer` |
| `tests/test_tools.py` | Proteksi path traversal (`../binance-bot.py-evil` sibling-prefix bypass), blokir baca/tulis file sensitif (`.env`, `keys/`, `config/config.yaml`, `data/bot_audit.db`) sambil tetap mengizinkan `.env.example`, `edit_file` surgical replacement & deteksi ambigu, `search_code` dengan pola berawalan `-` & pengecualian `.env`, serta `run_command` cwd & timeout |

### Menulis Test Baru untuk Node / Graph

Gunakan injeksi `role_runner` pada `build_graph()` agar test tidak menyentuh `agy` atau jaringan:

```python
from pathlib import Path
from binance_bot_assistant.graph import build_graph, make_initial_state

def test_custom_scenario(tmp_path: Path) -> None:
    def fake_runner(role: str, prompt: str, repo_path: str) -> str:
        return "APPROVED: ok" if role == "reviewer" else f"{role}-ok"

    graph = build_graph(role_runner=fake_runner)
    result = graph.invoke(
        make_initial_state("Test task", str(tmp_path)),
        config={"configurable": {"thread_id": "t-1"}},
    )
    assert result["review_status"] == "approved"
```

---

## 4. Menyinkronkan Template `.agents/` dengan `binance-bot.py`

Jika Anda memperbarui definisi agent atau skill di `templates/.agents/`, terapkan pembaruan tersebut ke checkout lokal `binance-bot.py` dengan:

```bash
./scripts/install_agy_templates.sh ~/binance-bot.py
```

Lalu verifikasi dengan:

```bash
uv run binance-assistant --check --repo ~/binance-bot.py
cd ~/binance-bot.py && agy agents
```

---

## 5. Memasang Skill Codex

Skill Codex tersedia sebagai template terpisah dari skill `agy`:

```bash
# Instal per-user agar tersedia dari semua repositori
./scripts/install_codex_skill.sh --user

# Atau instal hanya ke checkout target
./scripts/install_codex_skill.sh ~/binance-bot.py
```

Installer menyediakan `--dry-run` untuk preview. File yang sudah ada dilewati secara default; gunakan `--force` untuk memperbarui file skill dari template. Buka ulang sesi Codex setelah pemasangan agar skill terdeteksi. Skill project menggunakan jalur `.agents/skills/binance-bot-codex/`, sedangkan instruksi Codex repo ini berada di `AGENTS.md`.

---

## 6. Menguji Melawan Checkout Lokal Monorepo `langgraph` (Opsional)

Paket ini memakai rilis `langgraph` dari PyPI secara default agar dapat di-clone dan dijalankan secara mandiri. Bila Anda sedang mengembangkan perubahan pada checkout lokal monorepo `langgraph` dan ingin mengujinya bersama paket ini tanpa mengubah `pyproject.toml`, jalankan:

```bash
uv pip install -e /path/to/langgraph/libs/checkpoint -e /path/to/langgraph/libs/langgraph
```

---

## 7. Troubleshooting

| Gejala | Penyebab Umum | Solusi |
| :--- | :--- | :--- |
| `[FAIL] agy CLI tidak ditemukan di PATH` | Binary `agy` belum terpasang atau tidak ada di `PATH` | Pastikan `which agy` mengembalikan path valid dan sesi `agy` sudah terautentikasi |
| `[WARN] Custom agent belum lengkap` saat `--check` | Template `.agents/` belum dipasang di repo `binance-bot.py` | Jalankan `./scripts/install_agy_templates.sh ~/binance-bot.py` |
| `[WARN] Virtualenv target belum ditemukan` | Repo `binance-bot.py` belum memiliki `./venv/bin/python` | Masuk ke repo `binance-bot.py` dan jalankan setup venv (`./install.sh` atau `python3 -m venv venv && ./venv/bin/pip install -r requirements-dev.txt`) |
| `agy timed out after 300s while running role ...` | Tugas terlalu luas atau test suite lambat | Persempit scope prompt, gunakan `--mode plan-only` lebih dulu, atau naikkan batas waktu dengan `--timeout 600` |
| Reviewer terus mengulang hingga `max_iterations` | Perubahan masih melanggar salah satu cek atau output reviewer tidak diawali `APPROVED:` | Periksa output `[Reviewer]` dan `[Debugger/Tester]` di log terminal; jalankan `verify_bot.sh` secara langsung untuk melihat error eksak |
| `Install optional extra 'google'/'openai'/'anthropic'` | Memakai `--provider` eksternal tanpa memasang optional dependency | Jalankan `uv sync --extra <provider>` dan pastikan API key terkait sudah diekspor, atau kembali ke default `--provider agy` |
| `Error: repository tidak ditemukan` | Path `--repo` / `BINANCE_BOT_REPO` salah | Arahkan `--repo /path/ke/binance-bot.py` atau ekspor `export BINANCE_BOT_REPO=/path/ke/binance-bot.py` |
