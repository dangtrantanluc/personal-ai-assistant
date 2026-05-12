# Personal AI Assistant — Project Brief

> Trợ lý cá nhân giao tiếp qua chat — quản lý task/note, tự nhắc việc, điều khiển trình duyệt.
> **Tên dự án**: chưa chốt (working title `personal-ai-assistant`). Gợi ý: `pulse`, `lassie`, `kompass`, hoặc tên Việt như `trợ-lý`, `pingpong`.
>
> Đây là tài liệu **đóng băng quyết định kiến trúc trước khi code**. Đọc 1 lần để có context. Khi bắt đầu Sprint 0 thì đọc lại Section 6 + 11.
>
> Tham chiếu: dự án này lấy pattern từ [pm-bbsw](../pm-bbsw/) (PM Operations Agent của BlueBolt) nhưng cắt 80% phức tạp để phù hợp scope cá nhân.

---

## 1. Sản phẩm là gì

**Conversational personal task manager** — kiểu Todoist + ChatGPT lai nhau, cộng thêm khả năng điều khiển trình duyệt để làm việc thật trên web.

| | |
|---|---|
| User duy nhất | Bạn |
| Input | Tin nhắn tiếng Việt tự nhiên qua Telegram (mọi nơi) hoặc Web chat (khi ngồi máy) |
| Output | Reply tiếng Việt + side-effect: tạo task, đặt deadline, gửi nhắc 8h sáng, click vào trang web |
| Lưu trữ | 1 Postgres self-host của riêng bạn — toàn bộ task/note/lịch sử chat |
| "Trí tuệ" | LLM qua OpenRouter (đổi model tuỳ task), nhớ context xuyên hội thoại bằng pgvector |
| Mục tiêu thời gian | "Không gấp, vừa học vừa làm" — không deadline cứng |

**KHÔNG phải:**
- Không phải team PM tool (không có user khác, không assign cho ai)
- Không phải SaaS (không multi-tenant, không billing)
- Không phải clone [pm-bbsw](../pm-bbsw/) thu nhỏ — bb-pm focus PM theo dõi team; cái này focus bản thân
- Không phải chatbot stateless — có DB state + cron proactive

---

## 2. Use cases hàng ngày (mục tiêu)

### Chat-based task management
- *"Mai 3h họp với team Glowup, nhớ chuẩn bị schema review"* → tạo task, deadline 14:30 mai, nhắc lúc 14:00
- *"Hôm nay tôi có gì?"* → list task hôm nay + overdue, group theo priority
- *"Task review schema xong rồi"* → mark done, ghi note kèm
- *"Lần trước tôi đã quyết gì về DBML cho glowup?"* → recall memory từ chat cũ

### Proactive
- **08:00 sáng** tự động: bot DM `Hôm nay 3 task, 1 quá hạn từ thứ Sáu...`
- **Trước deadline 30 phút**: nhắc qua Telegram
- **Stale task >7 ngày không update**: hỏi "task X có còn relevant?"

### Browser automation (Sprint 4+)
- *"Trả lời email từ Mom: 'Con sẽ về cuối tuần'"* → bot login Gmail web → reply → confirm
- *"Tạo Calendar event họp Glowup mai 3h"* → bot vào Google Calendar → tạo event
- *"Tóm tắt bài này: https://..."* → bot mở URL → đọc → summarize
- *"Đặt Grab về nhà"* → (cẩn thận, cần human confirm)

---

## 3. Kiến trúc tổng

```
                    ┌─────────────────────────────┐
                    │  Channels                   │
   Telegram ───────▶│  - /webhook/telegram        │
   (PTB)            │  - /api/chat (SSE)          │◀─── Next.js Web UI
                    └──────────────┬──────────────┘
                                   │
                                   ▼
            ┌──────────────────────────────────────────────┐
            │  agent_main  (FastAPI :8000)                 │
            │                                              │
            │  ├─ ReAct loop (tool-calling OpenAI format)  │
            │  ├─ Tool catalog (10-15 tool):               │
            │  │    task.*, note.*, reminder.*,            │
            │  │    memory.recall, browser.* (HTTP call)   │
            │  ├─ Memory: pgvector recall + summarize      │
            │  ├─ Scheduler: APScheduler cron              │
            │  ├─ Cooldown: in-memory (v0) → Redis (v1)    │
            │  └─ Audit log                                │
            └─────┬──────────────────────────┬─────────────┘
                  │                          │
                  ▼                          ▼
       ┌────────────────────┐   ┌─────────────────────────┐
       │ Postgres 16        │   │ browser_service         │
       │  + pgvector        │   │  (FastAPI :8001)        │
       │                    │   │                         │
       │ tables:            │   │  - Playwright Chromium  │
       │  - tasks           │   │  - storage_state.json   │
       │  - notes           │   │    (cookies persist)    │
       │  - reminders       │   │  - tools/ (tay):        │
       │  - audit_log       │   │     gmail_*, calendar_* │
       │  - memory (vec)    │   │  - explorer (browser-use)│
       └────────────────────┘   └─────────────┬───────────┘
                                              │
                  ▲                           ▼
                  │                   ┌──────────────┐
                  │                   │ Chromium tab │──▶ web
                  │                   │ Xvfb :99     │
                  │                   └──────────────┘
                  │
       ┌──────────┴──────────┐
       │ OpenRouter API      │
       │  /v1/chat/completions│
       │                     │
       │  model switch:      │
       │   chat: Haiku 4.5   │
       │   complex: Sonnet 4.6│
       │   browser: Gemini Flash│
       │   eval: DeepSeek V3 │
       └─────────────────────┘
```

**Nguyên tắc**: monolith trước, tách dịch vụ sau. Hiện chỉ tách `browser_service` vì Chromium nặng và session cookies cần persist độc lập với restart của main app.

---

## 4. Stack chi tiết

| Layer | Lựa chọn | Lý do |
|---|---|---|
| Language | Python 3.12 | Có code mẫu Python agent trong [pm-bbsw/agent/](../pm-bbsw/agent/); LLM/embed/scheduler libs Python mature |
| Web framework | FastAPI + uvicorn | Async tốt, type hint, OpenAPI auto-doc |
| DB | Postgres 16 + pgvector extension | "Không gấp" → setup đúng từ đầu, schema tham khảo [pm-bbsw/agent/memory/schema.sql](../pm-bbsw/agent/memory/schema.sql) |
| ORM | SQLModel (Pydantic + SQLAlchemy 2.0) | 1 class = DB model + API schema validation |
| LLM client | `openai` SDK trỏ `base_url=https://openrouter.ai/api/v1` | OpenRouter 100% compatible OpenAI tool-calling. Đổi model = đổi string |
| Embedding | `sentence-transformers` local (`paraphrase-multilingual-MiniLM-L12-v2`, 384d) | Free, multilingual VN tốt; fallback OpenAI `text-embedding-3-small` ($0.02/1M) nếu RAM yếu |
| Telegram | `python-telegram-bot` v21 | Async, webhook + polling, job queue built-in |
| Cron | APScheduler (in-process) | Không cần worker container riêng |
| Cache/cooldown | dict in-memory v0 → Redis v1 | Single-process v0 đủ; swap interface giữ nguyên |
| Browser | Playwright 1.49+ Chromium + Xvfb | Stack giống [pm-bbsw/browser-tools/](../pm-bbsw/browser-tools/) Phase 5 |
| Browser agent | `browser-use` (Python lib) cho task ad-hoc + tự code Playwright cho task lặp lại | Hybrid: A + B trong [Section 7](#7-browser-automation-layer) |
| Web UI | Next.js 14 App Router + shadcn/ui + Tailwind + Vercel AI SDK `useChat` | SSE stream reply có sẵn pattern |
| Auth Web | 1 password env + JWT cookie | 1 user thật là bạn, không cần multi-tenant |
| Container | Docker Compose self-host VPS | $5/tháng VPS đủ chạy + Cloudflare Tunnel cho HTTPS webhook |
| Browser container | `mcr.microsoft.com/playwright/python:v1.49.0-noble` | Có sẵn Chromium + Xvfb + deps |

---

## 5. Database schema (v0)

Minimal, mở rộng dần theo sprint.

```sql
-- Sprint 0
CREATE TABLE tasks (
    id           BIGSERIAL PRIMARY KEY,
    title        TEXT NOT NULL,
    description  TEXT,
    status       TEXT DEFAULT 'todo',          -- todo | doing | done
    priority     TEXT DEFAULT 'med',           -- low | med | high
    deadline     TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    project      TEXT,                          -- free-text tag, vd 'glowup'
    created_at   TIMESTAMPTZ DEFAULT NOW(),
    updated_at   TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE notes (
    id          BIGSERIAL PRIMARY KEY,
    task_id     BIGINT REFERENCES tasks(id) ON DELETE CASCADE,
    content     TEXT NOT NULL,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE audit_log (
    id              BIGSERIAL PRIMARY KEY,
    tool            TEXT NOT NULL,
    args_json       JSONB,
    result_json     JSONB,
    error_message   TEXT,
    duration_ms     INTEGER,
    correlation_id  TEXT,                       -- = Telegram message id hoặc web session
    source          TEXT,                        -- chat | cron | cli | browser
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- Sprint 2
CREATE TABLE reminders (
    id          BIGSERIAL PRIMARY KEY,
    task_id     BIGINT REFERENCES tasks(id) ON DELETE CASCADE,
    fire_at     TIMESTAMPTZ NOT NULL,
    fired_at    TIMESTAMPTZ,
    message     TEXT,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

-- Sprint 3
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE memory (
    id              BIGSERIAL PRIMARY KEY,
    conversation_id TEXT,                       -- telegram chat_id hoặc web session
    user_text       TEXT,
    reply_text      TEXT,
    summary         TEXT NOT NULL,
    embedding       vector(384),
    tools_used      JSONB,
    project_tags    TEXT[],
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX memory_embedding_idx ON memory USING ivfflat (embedding vector_cosine_ops) WITH (lists=100);
CREATE INDEX memory_summary_trgm  ON memory USING gin (summary gin_trgm_ops);
CREATE INDEX memory_conv_idx      ON memory (conversation_id, created_at DESC);
```

---

## 6. Sprint plan

### Sprint 0 — Hello agent (2 cuối tuần)
- [ ] Setup repo + Docker Compose (Postgres + pgvector + app)
- [ ] Telegram bot nhận `/start`, echo lại
- [ ] Endpoint `/api/chat` trả "hello"
- [ ] DB schema `tasks` + 1 tool `list_tasks` gọi DB
- **Mốc done**: gõ "tôi có task gì" trên Telegram → bot reply có data thật từ DB

### Sprint 1 — ReAct + 5 tool cốt lõi (1 tuần)
- [ ] ReAct loop tool-calling OpenAI (`tool_choice="auto"`, loop until `finish_reason="stop"`)
- [ ] Tools: `create_task`, `list_tasks`, `complete_task`, `set_deadline`, `add_note`
- [ ] System prompt 4-5 nguyên tắc (rút gọn từ 9 nguyên tắc của [pm-bbsw orchestrator](../pm-bbsw/bb-pm-tools/src/orchestrator.ts))
- [ ] Audit log append cho mỗi tool call
- **Mốc done**: "Tạo task review schema Glowup deadline thứ 5" → DB có row, reply confirm

### Sprint 2 — Proactive (1 tuần)
- [ ] APScheduler cron 08:00 sáng → digest tasks hôm nay + quá hạn → DM Telegram
- [ ] Cooldown in-memory: không nhắc cùng task >1 lần/24h
- [ ] Slash command `/digest`, `/today`, `/overdue` fast-path bypass LLM
- [ ] Reminder system: tool `set_reminder(task_id, fire_at)` + scheduler poll
- **Mốc done**: 7:50 sáng test, 8:00 nhận tin nhắn digest

### Sprint 3 — Memory (1-2 tuần)
- [ ] Bảng `memory` + pgvector + sentence-transformers
- [ ] Sau mỗi reply: LLM tóm tắt 2 câu → embed → upsert
- [ ] Đầu mỗi turn: top-3 similar memory → inject system prompt
- [ ] Tool `recall_memory(query)` cho LLM tự gọi khi cần
- Tham khảo trực tiếp [pm-bbsw/agent/memory/manager.py](../pm-bbsw/agent/memory/manager.py)
- **Mốc done**: hỏi "tuần trước tôi quyết gì về X" → bot recall đúng context

### Sprint 4 — Browser layer (2-3 tuần) — **đây là phần khó nhất**
- [ ] Container `browser_service` (Playwright + FastAPI)
- [ ] Persistent context với `storage_state.json` (manual login lần đầu, sau đó reuse)
- [ ] 2-3 tool tay đầu tiên: `gmail_send_reply`, `calendar_create_event`, `read_article(url)`
- [ ] 1 tool generic: `browse(task: str)` dùng `browser-use` library
- [ ] Cost cap: mỗi browser task max $0.50, fail thì stop
- [ ] Human-in-loop OTP: agent fail captcha → ping Telegram → bạn nhập OTP qua chat → service inject
- Tham khảo [pm-bbsw/browser-tools/](../pm-bbsw/browser-tools/) Phase 5
- **Mốc done**: "tạo Calendar event họp 3h chiều mai" → event xuất hiện trong Google Calendar

### Sprint 5 — Web UI (2 tuần)
- [ ] Next.js 14 + Vercel AI SDK `useChat` → SSE stream reply
- [ ] Trang `/tasks` Kanban (drag-drop @dnd-kit) đọc cùng API như agent
- [ ] Auth: 1 password env, JWT cookie HttpOnly
- [ ] Theme dark/light, font Inter + Plus Jakarta Sans
- **Mốc done**: chat trên web + xem task board

### Sprint 6+ — Polish (mở)
- Eval framework (golden set giống [pm-bbsw/bb-pm-tools/test/golden-eval.json](../pm-bbsw/bb-pm-tools/test/golden-eval.json))
- Smart model routing: cheap model cho task đơn giản, Sonnet cho complex
- Voice input qua Telegram (Whisper API)
- Calendar two-way sync
- Email digest weekly

---

## 7. Browser automation layer

### Tại sao tách service riêng

1. **Chromium nặng** (≥300 MB RAM/tab, cần Xvfb headed mode) — restart main API không kill browser đang login dở
2. **Session persistent** — `storage_state.json` lưu cookies/localStorage; restart container service vẫn còn login
3. **Crash isolation** — Playwright leak tab/memory thường xuyên; tách container thì set restart policy + cap RAM dễ
4. **Scale path** — sau này muốn 2 worker browser song song chỉ cần scale replica service đó

### Hybrid approach (A + B)

| Loại task | Cách làm | Ví dụ |
|---|---|---|
| Lặp lại, ổn định | **A. Playwright thuần** — code hàm tay với selector cố định | `gmail_send_reply()`, `calendar_create_event()` |
| Ad-hoc, site lạ | **B. `browser-use` lib** — LLM "nhìn" screenshot + DOM, tự click | `browse("tìm giá iPhone 16 trên Tiki")` |

### Quy trình login site mới

1. **Lần đầu thủ công**: chạy `python tools/login.py gmail` → mở Chromium headed → bạn login + qua 2FA → script save `storage_state.gmail.json`
2. **Sau đó**: agent reuse storage state, không phải login lại (đến khi cookies hết hạn)

### Cost control

- Mặc định dùng **Gemini Flash hoặc Haiku 4.5** cho browser tasks (~$0.02-0.05/task)
- Sonnet 4.6 chỉ khi Flash/Haiku fail 2 lần
- Hard cap: max 20 step/task, max $0.50/task
- Audit cost vào `audit_log.result_json.cost_usd`

### Tools layer (sample)

```python
# browser_service/tools/gmail.py
async def send_reply(thread_id: str, body: str) -> dict:
    page = await context.new_page()
    await page.goto(f"https://mail.google.com/mail/u/0/#inbox/{thread_id}")
    await page.click('div[aria-label="Reply"]')
    await page.fill('div[contenteditable="true"]', body)
    await page.click('div[aria-label="Send"]')
    return {"ok": True, "thread_id": thread_id}

# browser_service/tools/explorer.py
from browser_use import Agent
async def browse(task: str) -> str:
    agent = Agent(task=task, llm=openrouter_gemini_flash)
    result = await agent.run(max_steps=20)
    return result.final_answer
```

---

## 8. Trade-offs đã chấp nhận

| Quyết định | Đánh đổi |
|---|---|
| Monolith FastAPI, không tách microservice | Sau này muốn scale (vd agent tốn RAM) phải refactor. Chấp nhận vì 1 user. |
| Tách riêng `browser_service` | Thêm 1 container = phức tạp deploy, nhưng cô lập Chromium crash đáng giá. |
| OpenRouter thay vì self-host Qwen | Tốn $5-20/tháng nhưng tiết kiệm GPU + setup vLLM. Không bị vendor lock-in vì OpenRouter chính nó là gateway. |
| Pgvector trong cùng Postgres | DB lớn hơn, nhưng 1 connection pool, 1 backup, không thêm Qdrant/Pinecone. |
| Telegram trước, Web UI sau (Sprint 5) | Web UI là phần "showy" nhưng pipeline đơn giản hơn từ Telegram. Demo trên di động sớm. |
| Không multi-user, không role | Sau này muốn share với gia đình/bạn phải thêm `user_id` cột vào mọi bảng. |
| Cookies/storage_state file plaintext (v0) | **PHẢI encrypt ở v1** trước khi deploy production VPS. Xem [Section 9.1](#91-bảo-mật-credential). |
| browser-use tốn token | $0.10-0.50/browser task với Sonnet → buộc dùng Flash/Haiku default. |

---

## 9. Cảnh báo trước khi code

### 9.1 Bảo mật credential
- `storage_state.json` = **full account access không cần password**
- Phải encrypt at rest (age, sops, hoặc systemd-creds)
- File permission `600`, owner = service account
- **Không bao giờ** commit, log nội dung, hoặc gửi qua chat
- Trên VPS: dùng full-disk encryption nếu được

### 9.2 OpenRouter rate-limit
- Free tier: 20 req/phút, 200 req/ngày
- Paid tier: pay-per-token, không rate-limit khắt khe
- Phải implement retry/backoff như [pm-bbsw/bb-pm-tools/src/llm.ts](../pm-bbsw/bb-pm-tools/src/llm.ts) từ đầu (2 retry, backoff 1.5s, ECONNREFUSED + 5xx)

### 9.3 Telegram webhook cần HTTPS
- Dev local: `cloudflared tunnel --url http://localhost:8000`
- Prod: VPS có domain + Caddy reverse proxy (Caddy auto Let's Encrypt)

### 9.4 Browser headed mode trên Linux server
- Nhiều SPA detect `navigator.webdriver` → buộc `headless=False` + Xvfb
- Container `playwright/python:noble` đã include sẵn Xvfb, chỉ cần `xvfb-run -a python ...`

### 9.5 Tool-calling chất lượng khác nhau theo model
- Claude Haiku 4.5 + Sonnet 4.6: cực tốt
- Gemini Flash 2.0: tốt, đôi khi nhầm tham số
- Llama/Qwen free: có thể bịa `function name`, gọi tool không tồn tại
- → Eval set 10-20 case từ Sprint 1 để monitor

### 9.6 ToS / ban risk khi browser automation
- Facebook / Instagram / TikTok: thẳng tay ban account → **tránh**
- Gmail / Calendar / Drive: Google rộng tay hơn nhưng nếu detect spam thì block
- Banking VN / Momo: 99% chặn automation + có 2FA → human-in-loop bắt buộc

### 9.7 Chromium memory leak
- Set restart policy `unless-stopped` cho `browser_service`
- Cron restart service mỗi 24h để clear leak
- Cap RAM container 1.5GB, OOM-kill nếu vượt

---

## 10. Quyết định còn pending (cần bạn chốt)

| # | Câu hỏi | Tôi đề xuất |
|---|---|---|
| 1 | **Tên dự án chính thức** | `pulse` (ngắn, gợi nhịp work/life) — nhưng bạn quyết |
| 2 | **Browser use case cụ thể** (Gmail? Calendar? Banking? Zalo? Scraping?) | Bắt đầu với Gmail + Calendar (low risk, high utility) |
| 3 | **Có tích hợp glowup_schema.dbml không?** (agent đọc schema Glowup để hỗ trợ dự án đó) | Tách bài: build agent personal trước, sau Sprint 5 thêm 1 tool `query_glowup_db` nếu cần |
| 4 | **Budget OpenRouter/tháng** | $10-20 đủ cho chat thường + 50-100 browser task/tháng |
| 5 | **VPS deploy** đã có chưa, hay dùng máy local lúc đầu? | Local + Cloudflare Tunnel trong 3 sprint đầu; thuê VPS từ Sprint 4 (browser cần uptime) |
| 6 | **Backup strategy DB** | `pg_dump` cron hằng đêm → upload S3/Backblaze ($1/tháng) |

---

## 11. References

### Trong repo bb-pm
- [pm-bbsw/ARCHITECTURE.md](../pm-bbsw/ARCHITECTURE.md) — kiến trúc đầy đủ stack A
- [pm-bbsw/PMOperationsAgent.md](../pm-bbsw/PMOperationsAgent.md) — product spec gốc + 6 sprint
- [pm-bbsw/bb-pm-tools/src/orchestrator.ts](../pm-bbsw/bb-pm-tools/src/orchestrator.ts) — ReAct loop reference (TS)
- [pm-bbsw/bb-pm-tools/src/tools.ts](../pm-bbsw/bb-pm-tools/src/tools.ts) — 19 tool catalog
- [pm-bbsw/agent/](../pm-bbsw/agent/) — Python FastAPI agent (closest match đến stack ta sẽ build)
- [pm-bbsw/agent/memory/manager.py](../pm-bbsw/agent/memory/manager.py) — pgvector memory pattern
- [pm-bbsw/agent/memory/schema.sql](../pm-bbsw/agent/memory/schema.sql) — schema mẫu
- [pm-bbsw/browser-tools/](../pm-bbsw/browser-tools/) — Playwright Phase 5 fallback
- [pm-bbsw/bb-pm/apps/api/prisma/schema.prisma](../pm-bbsw/bb-pm/apps/api/prisma/schema.prisma) — DB schema enterprise version để tham khảo

### Ngoài
- OpenRouter docs: https://openrouter.ai/docs
- `python-telegram-bot` v21: https://docs.python-telegram-bot.org/
- `browser-use`: https://github.com/browser-use/browser-use
- Playwright Python: https://playwright.dev/python/
- pgvector: https://github.com/pgvector/pgvector
- Vercel AI SDK (cho Web UI): https://sdk.vercel.ai/
- shadcn/ui: https://ui.shadcn.com/

---

## 12. Bước tiếp theo (action items)

1. **Bạn**: chốt 6 câu trong [Section 10](#10-quyết-định-còn-pending-cần-bạn-chốt)
2. **Tôi sẽ**: scaffold thư mục dự án (sau khi bạn duyệt), bao gồm:
   - `docker-compose.yaml` (Postgres + pgvector + app)
   - `pyproject.toml` + dependencies
   - `app/main.py` FastAPI bootstrap
   - `app/telegram_bot.py` webhook handler
   - `app/agent/loop.py` ReAct skeleton
   - `app/db/models.py` SQLModel schema
   - `.env.example`
   - `README.md` để chạy Sprint 0
3. **Cùng**: chạy Sprint 0 end-to-end (Telegram → echo → DB → 1 tool)

> **Quy ước version**: tài liệu này là v0.1 (chưa code). Update khi có quyết định mới hoặc kết thúc mỗi sprint. Lưu changelog ở cuối file dưới đây.

---

## Changelog

- **2026-05-12 v0.1** — Khởi tạo, dựa trên phân tích pm-bbsw + 4 ràng buộc đã chốt (personal, Telegram+Web, OpenRouter, không gấp). Browser layer kế thừa pattern Phase 5 bb-pm.
- **2026-05-12 v0.2** — Phase 1 đã code (gộp Sprint 0 + Sprint 1). Scaffold FastAPI + Postgres+pgvector + Telegram bot (polling) + ReAct loop OpenAI tool-calling + 5 tool (`create_task`, `list_tasks`, `complete_task`, `set_deadline`, `add_note`) + audit log. Chạy với `docker compose up -d --build`. Xem [README.md](README.md).
- **2026-05-12 v0.3** — Phase 2 (Sprint 2) đã code. Thêm APScheduler (cron 08:00 digest sáng + reminder poll mỗi 1 phút), bảng `reminder`, tool thứ 6 `set_reminder`, 3 slash command `/digest /today /overdue` fast-path, cooldown module in-memory, 2 admin endpoint trigger thủ công. Owner chat_id qua env `TELEGRAM_OWNER_CHAT_ID` hoặc auto-derive nếu allowlist có đúng 1 user.
- **2026-05-12 v0.4** — Phase 3 (Sprint 3) đã code. Bảng `memory` + pgvector (384d) + GIN trigram, embedding provider pluggable (local sentence-transformers default, OpenAI optional với `dimensions=384`), auto-summarize fire-and-forget sau mỗi reply, hybrid recall (top-3 vector + top-2 recent same-conv) inject vào system prompt, tool thứ 7 `recall_memory`. Dockerfile pre-download model 470MB lúc build để cold start nhanh. Inspect endpoint `GET /api/memory`.
- **2026-05-12 v0.5** — Phase 4 (Sprint 4) đã code — **scope hẹp** chỉ ship browser foundation. Container `browser_service` riêng (Playwright + Chromium từ `mcr.microsoft.com/playwright/python:v1.49.0-noble`), 3 service endpoint `/read-article` `/fetch-text` `/screenshot` + auth `X-Service-Token`, 2 agent tool `read_article` + `fetch_text`. Persistent storage_state volume cho cookies reuse. Defer Phase 4.5: browser-use agent, gmail/calendar tools, human-in-loop OTP, headed/Xvfb. Image tổng ~4GB.
- **2026-05-12 v0.6** — Phase 4.5 đã code. Thêm `/browse` endpoint dùng `browser-use>=0.2.0` (LLM agent điều khiển Playwright), tool thứ 10 `browse(task, max_steps?)` cho agent. LLM browser riêng default `google/gemini-2.0-flash-001` qua OpenRouter (cost-optimized, ~$0.01-0.05/task), vision off mặc định, cap 15 step + 300s. `playwright-stealth` để giảm bot-detect. Defensive parsing output từ browser-use (resilient với version mismatch). Defer Phase 4.6: human-in-loop OTP relay; Phase 5: Gmail/Calendar qua official Google API.
- **2026-05-12 v0.7** — Phase 4.6 đã code. Tool thứ 11 `ask_user(prompt, timeout_sec?)` Future-based human-in-loop; `InputRelay` shared state cho phép Telegram handler divert tin nhắn vào awaiting Future thay vì chạy agent mới. Ack message background task (gửi sau 12s nếu chưa reply, cancel khi xong). Slash command `/cancel` huỷ pending question. `tg_app` singleton module cho phép ask_user truy cập bot ngoài context handler. Xvfb auto-spawn trong browser_service khi `BROWSER_HEADLESS=false` → Chromium headed bypass SPA bot-detect. Defer Phase 4.7: OTP-mid-browse callback, login helper script.
- **2026-05-12 v0.8** — Phase 5a đã code — Web UI Next.js 14 chat MVP. Container `web:3000` Node 20-alpine multi-stage standalone (~150MB image). Login page password-based, HMAC-SHA256 signed cookie (30 ngày), middleware Edge Runtime dùng Web Crypto API. Chat page Tailwind dark theme, textarea Enter-to-send, bubble layout. API route `/api/chat` proxy → FastAPI nội bộ (đỡ CORS + ẩn backend). Conversation ID tách riêng Telegram và Web (memory không lẫn). Defer Phase 5b: SSE streaming, /tasks Kanban, /memory inspector, Web ask_user.
- **2026-05-12 v0.9** — Phase 5b đã code. Refactor `run_agent` → `run_agent_stream` async generator yield 4 event type (tool_call/tool_result/delta/done/error). Endpoint mới `POST /api/chat/stream` trả SSE qua FastAPI `StreamingResponse`. Frontend chat dùng fetch streaming + TextDecoder + parse SSE format → hiển thị live activity ("Đang gọi `create_task`"). Trang `/tasks` list-only group theo status với priority color-coded, filter dropdown. Trang `/memory` list-only với conversation_id filter, hiển thị tools_used tags. Nav 3 tab Client Component active-state qua `usePathname()`. Telegram path không đổi — `run_agent()` wrapper non-stream gom deltas. Defer Phase 5c: token-level streaming, Kanban drag-drop, Web ask_user unify, Gmail/Calendar Google API.
- **2026-05-12 v0.10** — Phase 5c đã code — Kanban + REST CRUD. Backend `PATCH /api/tasks/{id}` (update status/priority/deadline/title/description/project với validation) + `DELETE /api/tasks/{id}`. Task page rewrite 3-column layout responsive (1 mobile / 3 md+), priority badge color-coded, overdue indicator viền đỏ + label "QUÁ HẠN" khi deadline qua + chưa done. Action button per task: di chuyển sang status khác + Xoá (confirm dialog). Optimistic update từ PATCH response swap state, không reload list. Web API proxy `/api/tasks/[id]` handle PATCH + DELETE. Defer Phase 5d: token streaming, @dnd-kit drag-drop, inline edit, Gmail/Calendar Google API.
- **2026-05-12 v0.11** — Phase 5d đã code — Gmail + Calendar Google API. Bảng `google_creds` single-row (CHECK id=1) lưu refresh+access tokens. OAuth 2.0 flow: `/api/google/{auth,callback,status,disconnect}`. Service `google_oauth.py` build flow + upsert credentials + auto-refresh khi expired (qua `asyncio.to_thread(creds.refresh)`). Service `google_api.py` wrap sync google-api-python-client thành async qua thread pool. 4 tool mới: `gmail_list_unread` (snippet only), `gmail_send` (plain text MIMEText base64url), `calendar_list_upcoming` (timeMin=now), `calendar_create_event` (parse ISO 8601, default end=start+1h, timezone Asia/Ho_Chi_Minh). Prompt rule 15: prioritize Google tools TRƯỚC browse() cho Gmail/Calendar tasks. Setup tốn thời gian user-side (Cloud Console OAuth Client + Test users). Defer Phase 5e: UI polish (token stream, drag-drop, inline edit, Web button connect Google, gmail_read body).
- **2026-05-12 v0.12** — Refactor LLM gateway: chuyển sang 9router + Gemini Flash 2.0. Rename config field `openrouter_api_key` → `llm_api_key` với Pydantic `AliasChoices("LLM_API_KEY", "9ROUTER_API_KEY", "OPENROUTER_API_KEY")` → backward compat OpenRouter user cũ. Default `LLM_BASE_URL=https://api.9router.io/v1`, `LLM_MODEL=google/gemini-2.0-flash-001`. Cập nhật `app/agent/loop.py`, `app/services/memory.py`, `browser_service/app/config.py`, `browser_service/app/tools/browse.py`. Compose `browser_service` thêm `env_file: .env` để Pydantic AliasChoices pick `9ROUTER_API_KEY` (start digit, không substitution được trong YAML `${}`).
