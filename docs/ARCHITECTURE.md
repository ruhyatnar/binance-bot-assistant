# Arsitektur & Desain Teknis

Dokumen ini menjelaskan desain internal `binance_bot_assistant`: bagaimana orkestrasi **LangGraph `StateGraph`** bekerja, struktur state bersama, kontrak data antar-6 node, serta dua backend eksekusi (`AgyRunner` sebagai default tanpa API key dan *tool-calling loop* untuk provider LLM eksternal).

---

## 1. Gambaran Besar Sistem (Dual-Layer Architecture)

```mermaid
flowchart TD
    User["Pengguna (Terminal / Python API)"] --> CLI["cli.py (binance-assistant)"]
    CLI --> Graph["graph.py (LangGraph StateGraph + InMemorySaver)"]
    Graph --> Nodes["agents.py (6 Node Callables)"]

    Nodes -->|"Default: --provider agy"| AgyRunner["agy_runner.py (AgyRunner)"]
    AgyRunner -->|"subprocess: agy --output-format=json --print=..."| AgyCLI["Local agy CLI + Workspace .agents/ + MCP (codegraph, context7, playwright)"]

    Nodes -->|"Opsional: --provider google|openai|anthropic"| ToolLoop["agents.py (_run_tool_loop)"]
    ToolLoop --> Tools["tools.py (make_workspace_tools + Secret/Path Guards)"]

    AgyCLI --> TargetRepo["Target Repo: binance-bot.py"]
    Tools --> TargetRepo
```

Pemisahan antara **lapisan orkestrasi (`graph.py` + `agents.py`)** dan **lapisan eksekusi (`RoleRunner`)** membuat seluruh alur graph, routing kondisional, checkpointing, dan retry loop dapat diuji secara deterministik tanpa panggilan jaringan atau LLM nyata.

Kontrak abstraksi tunggal yang menghubungkan keduanya didefinisikan di `src/binance_bot_assistant/agents.py`:

```python
RoleRunner = Callable[[str, str, str], str]
# Signature: (role: str, user_prompt: str, repo_path: str) -> str
```

---

## 2. Skema State (`src/binance_bot_assistant/state.py`)

Seluruh node berbagi `AssistantState` (`typing_extensions.TypedDict`):

| Field | Tipe | Deskripsi |
| :--- | :--- | :--- |
| `messages` | `Annotated[list[AnyMessage], add_messages]` | Riwayat pesan `AIMessage` dari setiap node; diakumulasi otomatis menggunakan reducer `add_messages` milik LangGraph |
| `repo_path` | `str` | Path absolut ke repositori target `binance-bot.py` |
| `task` | `str` | Deskripsi tugas / prompt dari pengguna |
| `workflow_mode` | `Literal["full", "plan-only"]` | Menentukan apakah eksekusi berhenti setelah `planner` atau berlanjut ke implementasi |
| `architecture_notes` | `str` | Output ringkasan arsitektur & batas modul dari node `architecture` |
| `research_notes` | `str` | Fakta codebase, simbol, test, dan kontrak API dari node `researcher` |
| `plan` | `str` | Rencana bernomor, checklist keselamatan trading, dan perintah verifikasi dari node `planner` |
| `execution_log` | `str` | Laporan perubahan file & test dari node `executor` |
| `test_results` | `str` | Laporan hasil perintah verifikasi & diagnosis kegagalan dari node `debugger_tester` |
| `review_feedback` | `str` | Teks lengkap hasil audit & daftar perbaikan dari node `reviewer` |
| `review_status` | `Literal["", "approved", "changes_requested"]` | Status verdict terstruktur hasil parsing `parse_review_verdict()` |
| `iteration` | `int` | Penghitung siklus eksekusi (bertambah `+1` setiap kali `executor` selesai berjalan) |
| `max_iterations` | `int` | Batas maksimum iterasi `executor -> debugger_tester -> reviewer` (minimal `1`, default `2`) |

Fungsi pembantu `make_initial_state(task, repo_path, workflow_mode="full", max_iterations=2)` di `graph.py` memastikan seluruh field terinisialisasi dengan nilai default yang bersih dan `max_iterations` selalu `>= 1`.

---

## 3. Topologi LangGraph & Routing Kondisional (`src/binance_bot_assistant/graph.py`)

### Alur Edge

1. `START -> architecture -> researcher -> planner` (sekuensial, seluruhnya *read-only*).
2. **Conditional Edge `_route_after_planner`**:
   - Jika `workflow_mode == "plan-only"` -> `END`.
   - Selain itu (`"full"`) -> `executor`.
3. `executor -> debugger_tester -> reviewer` (siklus implementasi, verifikasi, dan audit).
4. **Conditional Edge `_route_after_review`**:
   - Mengambil `review_status` (atau mem-parsing ulang `review_feedback` lewat `parse_review_verdict()` bila kosong).
   - Jika `status == "approved"` **atau** `iteration >= max_iterations` -> `END`.
   - Selain itu (`"changes_requested"` dan masih ada jatah iterasi) -> kembali ke `executor`.

### Checkpointing

`build_graph()` menggunakan `InMemorySaver()` secara default apabila parameter `checkpointer` tidak diisi (menggunakan sentinel `...`). Hal ini memungkinkan:
- Inspeksi state terakhir via `graph.get_state({"configurable": {"thread_id": ...}})`.
- Penggantian mudah dengan checkpointer persisten (seperti `SqliteSaver` atau `PostgresSaver`) atau penonaktifan (`checkpointer=None`) untuk skenario stateless.

---

## 4. Kontrak 6 Node & Alur Konteks (`src/binance_bot_assistant/agents.py`)

Untuk mencegah ledakan ukuran argumen CLI atau jendela konteks, setiap bagian konteks hulu yang diteruskan antar-node dipotong secara aman dengan `truncate_context(text, max_chars=20_000)` (`agy_runner.py`).

| Node | Input yang Diterima | State yang Diperbarui | Catatan Khusus |
| :--- | :--- | :--- | :--- |
| `architecture` | `task`, `repo_path` | `architecture_notes`, `messages` | Read-only |
| `researcher` | `task`, `architecture_notes` | `research_notes`, `messages` | Read-only |
| `planner` | `task`, `architecture_notes`, `research_notes` | `plan`, `messages` | Read-only |
| `executor` | `task`, `plan`, + *(saat retry)* `test_results` & `review_feedback` | `execution_log`, `iteration += 1`, `messages` | Mendapat **kedua** bukti kegagalan test dan komentar reviewer saat iterasi ulang |
| `debugger_tester` | `task`, `plan`, `execution_log` | `test_results`, `messages` | Menerima seksi verifikasi dari `plan` agar menjalankan perintah uji yang tepat |
| `reviewer` | `task`, `plan`, `execution_log`, `test_results`, + **Workspace Git Snapshot** | `review_feedback`, `review_status`, `messages` | `reviewer_node` secara otomatis memanggil `_collect_git_review_context(repo_path)` (`git status --short` maks 4.000 char dan `git diff` maks 12.000 char, timeout 15s) sehingga reviewer selalu melihat diff aktual walau berjalan dalam `--mode=plan` |

### Parsing Verdict Reviewer (`parse_review_verdict`)

`parse_review_verdict(feedback: str) -> ReviewStatus` dirancang tahan terhadap variasi format Markdown dari LLM:
1. Memindai baris non-kosong pertama (melewati heading Markdown seperti `## Review` / `# Verdict`).
2. Mencocokkan pola regex (case-insensitive, toleran terhadap bold/italic/bullet/quote/prefix `Verdict:`):
   - `CHANGES_REQUESTED` -> `"changes_requested"`
   - `APPROVED` -> `"approved"`
3. Jika baris pertama tidak cocok, melakukan fallback pencarian literal `"CHANGES_REQUESTED:"` lalu `"APPROVED:"` di seluruh teks.
4. **Fail-safe default**: Jika format tidak dikenali/ambigu, mengembalikan `"changes_requested"` agar perubahan yang belum jelas disetujui tidak lolos begitu saja.

---

## 5. Backend 1: `AgyRunner` (Zero External API Key)

Diimplementasikan di `src/binance_bot_assistant/agy_runner.py`.

### Konstruksi Perintah CLI (`build_command`)

Untuk setiap pemanggilan peran, `AgyRunner` merakit perintah non-interaktif:

```text
agy \
  --output-format=json \
  --mode=<plan | auto | accept-edits> \
  --disable-slash-commands \
  [--agent=<bot-architecture | ...>] \
  [--model=<model>] \
  [--effort=<effort>] \
  [--print-timeout=<timeout>s] \
  [--dangerously-skip-permissions] \
  --print=<prompt>
```

Detail keamanan & reliabilitas yang diterapkan:
- **Enforce Read-Only Mode**: Untuk seluruh peran dalam `READ_ONLY_ROLES` (`architecture`, `researcher`, `planner`, `reviewer`), `--mode=plan` selalu dipaksakan dan `--dangerously-skip-permissions` tidak pernah diteruskan.
- **Resolusi Custom Agent Otomatis (`resolve_workspace_agent`)**: Mengecek keberadaan `<repo>/.agents/agents/<agent_name>.md` (atau `<agent_name>/agent.md`) berdasarkan `ROLE_AGENT_NAMES` di `prompts.py`.
  - Jika ditemukan: menggunakan `--agent=<agent_name>` sehingga prompt sistem, daftar tool, dan kebijakan `inheritMcp` diambil langsung dari definisi agent workspace.
  - Jika belum terpasang (atau `use_workspace_agents=False`): secara otomatis menyematkan `ROLE_PROMPTS[role]` di bagian awal prompt sehingga workflow tetap berfungsi tanpa error.
- **Unambiguous Prompt Passing**: Prompt selalu dikirim sebagai `--print=<full_prompt>` (dengan tanda `=`), bukan `--print <full_prompt>`, untuk menghindari kesalahan parsing flag apabila teks prompt diawali tanda `-`.
- **Timeout Bertingkat**: `agy` diberi `--print-timeout=<timeout_seconds>s`, sementara `subprocess.run` diberi batas `timeout_seconds + 30` detik agar proses `agy` sempat menutup dengan rapi sebelum dimatikan paksa.
- **JSON Output Parsing (`parse_agy_json_output`)**: Mem-parsing JSON penuh dari `stdout`. Jika ada baris log tambahan sebelum objek JSON, parser memindai dari baris paling akhir untuk menemukan payload JSON yang valid, memeriksa `status == "SUCCESS"`, dan mengembalikan dataclass `AgyResult(response, conversation_id, duration_seconds, usage)`.

---

## 6. Backend 2: External LLM Tool Loop (`agents.py` + `tools.py`)

Aktif saat pengguna memilih `--provider google|openai|anthropic` atau menyuntikkan instance `BaseChatModel` via `build_graph(llm=...)`.

### Bounded Tool Loop (`_run_tool_loop`)

- Setiap peran memiliki *toolset* dan anggaran langkah (`max_steps`) tersendiri:
  - `architecture`: toolset `read`, maks 8 langkah
  - `researcher`: toolset `read`, maks 8 langkah
  - `planner`: toolset `read`, maks 4 langkah
  - `executor`: toolset `write`, maks 12 langkah
  - `debugger_tester`: toolset `test`, maks 8 langkah
  - `reviewer`: toolset `read`, maks 6 langkah
- **Normalisasi Konten (`extract_message_text`)**: Menangani baik `response.content` bertipe `str` maupun daftar blok (`[{"type": "text", "text": ...}]`) yang umum dikembalikan oleh Gemini dan Claude.
- **Final Synthesis Turn**: Jika batas `max_steps` tercapai sebelum model berhenti memanggil tool, loop melakukan satu pemanggilan akhir **tanpa tool binding** agar semua hasil observasi tool tetap dirangkum menjadi output final (tidak hilang).

### Workspace Toolsets (`make_workspace_tools`)

Factory `make_workspace_tools(repo_path)` mengikat seluruh tool secara eksplisit ke `Path(repo_path).resolve()` (tidak bergantung pada variabel global import-time):
- `read`: `list_files`, `read_file`, `search_code`, `git_status`, `git_diff`
- `test`: `read` + `run_command`
- `write`: `read` + `edit_file`, `write_file`, `run_command`

Detail proteksi path traversal dan rahasia didokumentasikan di [`SAFETY_AND_SECURITY.md`](SAFETY_AND_SECURITY.md).

---

## 7. Peta Modul Sumber

| Modul | Peran |
| :--- | :--- |
| `src/binance_bot_assistant/__init__.py` | Ekspor API publik (`AgyResult`, `AgyRunner`, `AgyRunnerError`, `build_graph`, `get_graph_mermaid`, `make_initial_state`) |
| `src/binance_bot_assistant/state.py` | Definisi `AssistantState`, `WorkflowMode`, dan `ReviewStatus` |
| `src/binance_bot_assistant/prompts.py` | `ROLE_ORDER`, `ROLE_AGENT_NAMES`, `READ_ONLY_ROLES`, `SHARED_INVARIANTS`, dan 6 system prompt domain `binance-bot.py` |
| `src/binance_bot_assistant/agy_runner.py` | Backend eksekusi `agy` CLI, pemotongan konteks, dan parser output JSON |
| `src/binance_bot_assistant/tools.py` | Workspace-scoped LangChain tools dengan path boundary & secret hygiene guards |
| `src/binance_bot_assistant/agents.py` | Factory 6 node, `make_agy_role_runner`, `make_llm_role_runner`, `get_llm`, `_collect_git_review_context`, `parse_review_verdict` |
| `src/binance_bot_assistant/graph.py` | Konstruksi & kompilasi `StateGraph`, routing kondisional, `make_initial_state`, `get_graph_mermaid` |
| `src/binance_bot_assistant/cli.py` | Parser CLI `binance-assistant`, streaming update per node, dan `run_self_check` |
