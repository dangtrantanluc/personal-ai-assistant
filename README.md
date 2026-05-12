# Personal AI Assistant — Phase 1 → 5d

Trợ lý cá nhân giao tiếp qua Telegram **hoặc Web chat (SSE)**, dùng OpenRouter LLM, lưu task vào Postgres + pgvector, có khả năng đọc + thao tác web qua Playwright + browser-use, đọc Gmail + tạo Calendar event qua Google API, có thể hỏi user khi cần (OTP / confirm).
Phase 1-5c như trước. Phase 5d = Gmail + Calendar qua Google official API (4 tool mới).

## Tính năng

**Phase 1 (Sprint 0 + 1):**
- Telegram bot nhận tin nhắn tiếng Việt tự nhiên
- ReAct loop với tool-calling (OpenAI format qua OpenRouter)
- 5 tool: `create_task`, `list_tasks`, `complete_task`, `set_deadline`, `add_note`
- Postgres + pgvector (vector chuẩn bị cho Sprint 3)
- Audit log mọi tool call
- REST endpoint `/api/chat` để test không cần Telegram
- Endpoint inspect `/api/tasks`, `/api/audit`

**Phase 2 (Sprint 2):**
- APScheduler cron 08:00 sáng → tự DM digest (quá hạn + hôm nay + sắp tới)
- Tool thứ 6: `set_reminder(task_id, fire_at)` — bot tự nhắc đúng giờ
- Reminder poll mỗi 1 phút (background job)
- 3 slash command fast-path (không qua LLM, latency <100ms):
  - `/digest` — tổng hợp đầy đủ
  - `/today` — task hôm nay
  - `/overdue` — task quá hạn
- Cooldown in-memory (dedupe digest 22h, không gửi 2 lần/ngày)
- 2 endpoint admin trigger thủ công: `/api/admin/run-digest`, `/api/admin/run-reminders`

**Phase 3 (Sprint 3) — Memory:**
- Bảng `memory` + pgvector (384d) + GIN trigram index (hybrid recall)
- Embedding provider pluggable: `local` (sentence-transformers, default) hoặc `openai`
- Auto-summarize sau mỗi reply — fire-and-forget, không block reply
- Đầu mỗi turn: recall top-3 vector-similar + top-2 recent same-conversation → inject system prompt
- Tool thứ 7: `recall_memory(query)` cho LLM tự gọi khi user hỏi "lần trước tôi quyết gì về X"
- Inspect endpoint: `GET /api/memory`

**Phase 4 (Sprint 4) — Browser foundation:**
- Container riêng `browser_service` (Playwright + Chromium, image multi-arch dựa trên `mcr.microsoft.com/playwright/python`)
- Persistent `storage_state/{site}.json` qua volume mount → reuse cookies giữa lần restart
- 3 service endpoint: `/read-article`, `/fetch-text`, `/screenshot` (auth qua `X-Service-Token`)
- 2 agent tool: `read_article(url)` (extract qua trafilatura) + `fetch_text(url, selector?)` (CSS selector)
- Inter-service: shared-secret token, timeout 60s, fail-safe (browser down → tool báo lỗi rõ, LLM không hang)

**Phase 4.5 (Sprint 4.5) — Generic browse:**
- Thêm `/browse` endpoint dùng [browser-use](https://github.com/browser-use/browser-use) lib (LLM "nhìn" DOM + tự thao tác)
- Tool thứ 10: `browse(task, max_steps?)` cho LLM gọi khi cần action động (click, scroll, fill form)
- LLM riêng cho browse agent: mặc định `google/gemini-2.0-flash-001` qua OpenRouter (rẻ nhất, ~$0.01-0.05/task)
- Vision tắt mặc định (tiết kiệm 10x token); bật qua `BROWSE_USE_VISION=true` khi site phức tạp
- Hard cap 15 step + 300s wall-clock; defensive parse output từ browser-use (defensive cho version mismatch)
- `playwright-stealth` để giảm bot-detect headless
- Prompt hướng dẫn LLM CHỌN đúng: read_article/fetch_text trước (rẻ + nhanh), browse chỉ khi cần action

**Phase 4.6 (Sprint 4.6) — Human-in-loop + Polish:**
- Tool thứ 11: `ask_user(prompt, timeout_sec?)` — bot hỏi user qua Telegram, block đợi reply (default 180s, max 600s)
- `InputRelay` Future-based: handler check pending trước khi chạy agent mới — divert reply vào awaiting Future
- Use cases: lấy OTP user trước khi browse(), xác nhận trước khi xoá nhiều task, chọn 1 trong N
- Ack message: nếu agent xử lý > 12s, bot tự gửi "Đang xử lý..." (cancel khi reply ready)
- Slash command `/cancel`: huỷ câu hỏi bot đang chờ
- Headed mode + Xvfb: set `BROWSER_HEADLESS=false` → browser_service tự spawn Xvfb subprocess, chromium chạy headed → bypass bot-detect SPA

**Phase 5a (Sprint 5a) — Web UI chat:**
- Next.js 14 App Router + Tailwind, container `web:3000` build từ `./web/`
- Login gate password-based, HMAC-SHA256 signed cookie (Edge Runtime safe Web Crypto API)
- Chat page: textarea + bubble UI, Enter gửi, Shift+Enter xuống dòng, scroll-to-bottom auto
- API routes proxy `/api/chat` → FastAPI nội bộ docker network (đỡ CORS, ẩn backend)
- Middleware auth gate redirect → `/login` nếu thiếu/sai cookie
- Conversation ID dựa timestamp web session — memory phân tách giữa Telegram và Web

**Phase 5b (Sprint 5b) — Web UI nâng cao:**
- SSE streaming `/api/chat/stream`: `run_agent` refactor thành `run_agent_stream` (async generator), yield 4 event types: `tool_call`, `tool_result`, `delta`, `done`/`error`
- Web chat hiển thị live activity: "Đang gọi `create_task`", "Xong `list_tasks`" trong khi LLM chạy → user thấy bot đang làm gì
- Trang `/tasks` list-only: group theo status (todo/doing/done), priority color-coded, filter dropdown
- Trang `/memory` list-only: hiển thị summary + tools_used + filter theo conversation_id
- Nav 3 tab Client Component (`_nav.tsx`) với active state qua `usePathname()`
- Telegram path KHÔNG đổi — vẫn dùng wrapper `run_agent()` non-stream (collect deltas thành string)

**Phase 5c (Sprint 5c) — Kanban + REST CRUD:**
- Backend REST endpoints: `PATCH /api/tasks/{id}` (đổi status/priority/deadline/title) + `DELETE /api/tasks/{id}`
- Web `/tasks` rewrite: 3-column layout (Chưa làm / Đang làm / Xong), grid responsive (1 col mobile, 3 col md+)
- Action button per task: di chuyển sang status khác (`→ Đang làm`, `→ Xong`...), Xoá (confirm dialog)
- Priority badge color-coded (HIGH đỏ, MED vàng, LOW xám)
- Overdue indicator: viền task đỏ + label "QUÁ HẠN" nếu deadline đã qua + status != done
- Optimistic update: PATCH trả task mới → swap trong state, không cần reload toàn list

**Phase 5d (Sprint 5d) — Gmail + Calendar Google API:**
- Bảng `google_creds` (single-row CHECK id=1) lưu refresh_token + access_token + email + scopes
- OAuth 2.0 flow chuẩn: `GET /api/google/auth` → consent → `GET /api/google/callback` lưu tokens
- 4 endpoint quản lý: `/auth`, `/callback`, `/status`, `DELETE /disconnect`
- Auto-refresh token khi expired (`Credentials.refresh()` qua `asyncio.to_thread`)
- 4 tool mới agent (tổng 15 tool):
  - `gmail_list_unread(max_results)` — list inbox unread với from/subject/snippet (không body, đỡ token)
  - `gmail_send(to, subject, body)` — gửi plain text
  - `calendar_list_upcoming(days, max_results)` — event N ngày tới
  - `calendar_create_event(title, start, end?, description?, location?)` — tạo event ở calendar primary
- Scopes minimal: `gmail.readonly` + `gmail.send` + `calendar.events`
- Timezone calendar event default `Asia/Ho_Chi_Minh`
- Prompt prioritize Gmail/Calendar tools TRƯỚC browse() khi user yêu cầu việc Gmail/Calendar — robust + an toàn + rẻ

**KHÔNG INCLUDED Phase 5d** (defer):
- Web UI nút "Connect Google" — hiện connect qua URL trực tiếp
- gmail_read full body — chỉ list snippet hiện tại
- Calendar update / delete event
- Drive / Sheets / Docs tools
- Token streaming + drag-drop + inline edit (Phase 5e)
- OTP relay mid-browse (Phase 4.7)

## Cấu trúc

```
personal-ai-assistant/
├── app/
│   ├── main.py               # FastAPI + Telegram + Scheduler lifespan
│   ├── config.py             # Pydantic settings từ .env
│   ├── agent/
│   │   ├── loop.py           # ReAct loop + memory inject + fire-forget summarize
│   │   ├── prompt.py         # System prompt
│   │   └── tools.py          # 7 tool handlers + schema
│   ├── db/
│   │   ├── models.py         # SQLModel: Task, Note, Reminder, AuditLog, Memory
│   │   └── session.py        # Async engine + session
│   ├── services/
│   │   ├── digest.py         # Build text digest (cron + slash cmd share)
│   │   ├── embedding.py      # Local/OpenAI provider abstraction
│   │   ├── memory.py         # Store / search / summarize / build_context
│   │   ├── browser_client.py # httpx wrapper tới browser_service
│   │   ├── input_relay.py    # Future-based human-in-loop (Phase 4.6)
│   │   ├── google_oauth.py   # OAuth flow + token persist + auto-refresh (Phase 5d)
│   │   └── google_api.py     # Gmail + Calendar wrappers async-thread (Phase 5d)
│   ├── telegram_bot/
│   │   ├── handlers.py       # /start /help /digest /today /overdue /cancel + msg + ack
│   │   └── runtime.py        # tg_app singleton (cho ask_user truy cập ngoài handler)
│   ├── scheduler/
│   │   ├── runner.py         # AsyncIOScheduler build + start
│   │   ├── jobs.py           # morning_digest_job, reminder_poll_job
│   │   └── cooldown.py       # In-memory cooldown
│   ├── api/
│   │   ├── chat.py           # POST /api/chat
│   │   ├── tasks.py          # GET /api/tasks + /api/audit + admin triggers
│   │   └── webhook.py        # POST /webhook/telegram
├── migrations/
│   ├── 001_init.sql          # task / note / audit_log
│   ├── 002_reminders.sql     # reminder
│   ├── 003_memory.sql        # memory + pgvector + trigram
│   └── 004_google_creds.sql  # google_creds (Phase 5d)
├── web/                      # ── Container Next.js (Phase 5a) ──
│   ├── Dockerfile            # node:20-alpine multi-stage standalone
│   ├── package.json
│   ├── tailwind.config.ts
│   ├── tsconfig.json
│   ├── next.config.mjs
│   └── src/
│       ├── middleware.ts     # Auth gate Edge Runtime
│       └── app/
│           ├── layout.tsx
│           ├── _nav.tsx              # Client nav (Chat/Tasks/Memory)
│           ├── page.tsx              # Chat UI + SSE reader
│           ├── tasks/page.tsx        # List tasks (Phase 5b)
│           ├── memory/page.tsx       # List memories (Phase 5b)
│           ├── globals.css
│           ├── login/page.tsx
│           └── api/
│               ├── chat/route.ts            # Proxy POST → FastAPI
│               ├── chat/stream/route.ts     # Proxy SSE (Phase 5b)
│               ├── tasks/route.ts           # Proxy GET list (Phase 5b)
│               ├── tasks/[id]/route.ts      # Proxy PATCH + DELETE (Phase 5c)
│               ├── memory/route.ts          # Proxy GET (Phase 5b)
│               └── auth/{login,logout}/route.ts
├── browser_service/          # ── Container riêng (Phase 4) ──
│   ├── Dockerfile            # mcr.microsoft.com/playwright/python base
│   └── app/
│       ├── main.py           # FastAPI :8001 lifespan
│       ├── config.py
│       ├── browser.py        # BrowserManager lifecycle + storage_state
│       ├── api.py            # 3 endpoint + token auth
│       └── tools/
│           ├── read_article.py   # trafilatura extract
│           ├── fetch_text.py     # CSS selector
│           ├── screenshot.py     # PNG base64
│           └── browse.py         # browser-use Agent (Phase 4.5)
├── docker-compose.yaml       # db + app + browser_service
├── Dockerfile                # app image
├── pyproject.toml
└── .env.example
```

## Chạy lần đầu

### 1. Lấy credentials

- **OpenRouter API key**: https://openrouter.ai/keys → copy `sk-or-v1-...`
- **Telegram bot token**: chat với [@BotFather](https://t.me/BotFather) trong Telegram → `/newbot` → đặt tên → nhận token `1234567890:AAxx...`

### 2. Setup .env

```bash
cd /home/bbsw/uchiha_itachi_36/personal-ai-assistant
cp .env.example .env
# Mở .env, paste OPENROUTER_API_KEY + TELEGRAM_BOT_TOKEN
# TELEGRAM_MODE=polling cho dev (không cần HTTPS / public URL)
```

Khuyến nghị: set `TELEGRAM_ALLOWED_USERS=<your_telegram_user_id>` để chỉ bạn dùng được.
Lấy user_id của bạn bằng cách chat với [@userinfobot](https://t.me/userinfobot).

### 3. Khởi chạy stack

```bash
docker compose up -d --build
docker compose logs -f app
```

Lần đầu, Postgres tự chạy `migrations/001_init.sql` để tạo bảng.

### 4. Test

**Qua REST (không cần Telegram):**
```bash
curl -X POST http://localhost:8000/api/chat \
     -H 'Content-Type: application/json' \
     -d '{"text":"Tạo task: review schema Glowup deadline thứ 5","conversation_id":"test"}'
```

**Qua Telegram:**
- Mở bot bạn vừa tạo, gõ `/start`
- Gõ tin nhắn: *"Tạo task review schema Glowup deadline 15/05 ưu tiên cao"*
- Bot trả lời + DB có row mới

**Inspect DB:**
```bash
curl http://localhost:8000/api/tasks
# Hoặc trực tiếp:
docker exec -it pai_db psql -U app -d assistant -c "SELECT id, title, status, deadline FROM task ORDER BY id DESC LIMIT 10;"
docker exec -it pai_db psql -U app -d assistant -c "SELECT tool, args_json, created_at FROM audit_log ORDER BY id DESC LIMIT 10;"
```

## Câu lệnh có thể thử

Tiếng Việt tự nhiên — bot tự dịch sang tool call:

- *"Tạo task review schema Glowup, deadline thứ 5, ưu tiên cao"*
- *"Cho tôi xem các task chưa làm"*
- *"Task số 3 xong rồi"*
- *"Đổi deadline task 5 sang thứ 7"*
- *"Ghi chú vào task 2: đã hỏi tanluc, đang chờ phản hồi"*
- *"Tôi có task gì gấp không?"* — bot list rồi format theo priority
- *"Nhắc tôi lúc 14h chiều mai về task 7"* — set_reminder, bot tự DM đúng giờ
- *"Lần trước tôi quyết gì về schema Glowup?"* — bot recall từ memory cũ
- *"Tuần trước tôi đã tạo task nào liên quan tới Mom?"* — vector search summary
- *"Tóm tắt giúp tôi bài này: https://news.ycombinator.com/item?id=12345"* — read_article + LLM summarize
- *"Giá iPhone 16 Pro trên Tiki bao nhiêu? https://tiki.vn/..."* — fetch_text với selector
- *"Tìm laptop dell xps 13 rẻ nhất trên Tiki, sắp xếp theo giá tăng dần"* — browse() (cần click + scroll + lọc)
- *"Đăng ký nhận tin nhắn vào trang X với email Y"* — browse() (form interaction)
- *"Xóa hết task có project 'glowup' đi"* → bot gọi ask_user xác nhận trước khi xoá hàng loạt
- *"Login Gmail giúp tôi với OTP 123456"* → bot gọi ask_user lấy thêm OTP nếu cần

**Slash command (không qua LLM, instant):**
- `/digest` — quá hạn + hôm nay + sắp tới 3 ngày
- `/today` — riêng deadline hôm nay
- `/overdue` — riêng quá hạn

## Phase 4: test browser

```bash
# 1. Health check browser_service đã start xong
curl http://localhost:8001/health
# {"ok":true,"browser_ready":true}

# 2. Test read_article trực tiếp (qua agent thì LLM tự gọi)
TOKEN=$(grep ^BROWSER_SERVICE_TOKEN .env | cut -d= -f2)
curl -X POST http://localhost:8001/read-article \
     -H "X-Service-Token: $TOKEN" \
     -H 'Content-Type: application/json' \
     -d '{"url":"https://en.wikipedia.org/wiki/Project_management"}' | jq

# 3. Test fetch_text với CSS selector
curl -X POST http://localhost:8001/fetch-text \
     -H "X-Service-Token: $TOKEN" \
     -H 'Content-Type: application/json' \
     -d '{"url":"https://example.com","selector":"h1"}' | jq

# 4. Test qua agent (LLM tự gọi tool):
curl -X POST http://localhost:8000/api/chat \
     -H 'Content-Type: application/json' \
     -d '{"text":"Tóm tắt giúp tôi bài này https://en.wikipedia.org/wiki/Project_management","conversation_id":"test"}'

# 5. List storage states (sites đã có cookies)
curl http://localhost:8001/sites -H "X-Service-Token: $TOKEN"

# 6. Phase 4.5 — test browse() trực tiếp (chậm, ~30-90s)
curl -X POST http://localhost:8001/browse \
     -H "X-Service-Token: $TOKEN" \
     -H 'Content-Type: application/json' \
     -d '{"task":"Mở https://news.ycombinator.com, lấy 5 bài đầu tiên kèm điểm","max_steps":10}'

# 7. Phase 4.5 qua agent (Telegram hoặc curl)
curl -X POST http://localhost:8000/api/chat \
     -H 'Content-Type: application/json' \
     -d '{"text":"Tìm laptop Dell XPS 13 rẻ nhất trên tiki.vn"}'
```

## Phase 5d: setup Gmail + Calendar Google API

### Bước 1 — Tạo OAuth Client ở Google Cloud Console

1. Vào https://console.cloud.google.com/ → tạo Project mới (vd "personal-ai-assistant")
2. **APIs & Services → Library** → enable 2 API:
   - **Gmail API**
   - **Google Calendar API**
3. **APIs & Services → OAuth consent screen**:
   - User type: **External** (nếu Gmail cá nhân) hoặc **Internal** (nếu Workspace tổ chức)
   - App name: "Personal AI Assistant" hoặc tuỳ ý
   - User support email: chính email của bạn
   - Scopes: bấm "Add or remove scopes", chọn:
     - `.../auth/gmail.readonly`
     - `.../auth/gmail.send`
     - `.../auth/calendar.events`
     - `openid` + `userinfo.email`
   - Test users: thêm email của bạn (bắt buộc khi app còn ở chế độ Testing)
4. **APIs & Services → Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Web application**
   - Authorized redirect URIs: `http://localhost:8000/api/google/callback`
   - Save → copy **Client ID** + **Client Secret**

### Bước 2 — Set env + link

```bash
# .env
GOOGLE_CLIENT_ID=<paste client id>.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=<paste client secret>
GOOGLE_REDIRECT_URI=http://localhost:8000/api/google/callback

# Rebuild app để Google libs cài đặt + load env mới
docker compose up -d --build app
```

Sau đó mở browser:
```
http://localhost:8000/api/google/auth
```
→ chuyển sang Google consent → bấm Allow → quay lại trang xác nhận "Đã kết nối Google".

### Bước 3 — Verify + test

```bash
# Check link status
curl http://localhost:8000/api/google/status | jq
# {"linked":true,"email":"dat.le@blueboltsoftware.com","scopes":[...],...}

# Test qua chat
curl -X POST http://localhost:8000/api/chat \
     -H 'Content-Type: application/json' \
     -d '{"text":"Có mail mới chưa đọc không?"}'

curl -X POST http://localhost:8000/api/chat \
     -H 'Content-Type: application/json' \
     -d '{"text":"Tạo event họp với team mai 3h chiều, kéo dài 1h30"}'

# Disconnect khi không cần nữa
curl -X DELETE http://localhost:8000/api/google/disconnect
```

### Cảnh báo Phase 5d
- **OAuth consent ở Testing mode**: chỉ user trong "Test users" mới authorize được. App publish được sau khi pass verification (cần privacy policy URL etc. — Phase 6+)
- **Refresh token chỉ trả lần đầu**: dùng `prompt=consent` để force trả lại nếu re-link
- **Token storage plaintext trong DB**: personal local OK. Prod cần encrypt (cloud KMS, age, sops)
- **gmail_send từ AI**: nguy hiểm — bot có thể bị prompt injection từ email reply → gửi mail tự ý. Prompt đã ép confirm qua ask_user trước khi gửi nội dung quan trọng
- **Quota Google API**: free tier 250 quota units/user/sec cho Gmail + 1M req/day cho Calendar. Đủ rộng cho personal

## Phase 5c: test Kanban + actions

```bash
docker compose up -d --build app web
open http://localhost:3000/tasks
```

- 3 cột Kanban: Chưa làm / Đang làm / Xong
- Click `→ Đang làm` để di chuyển task sang cột giữa (PATCH backend rồi update state)
- Click `Xoá` → confirm browser dialog → DELETE backend
- Priority badge: HIGH đỏ, MED vàng, LOW xám
- Task quá hạn (deadline < now, status != done) → viền đỏ + label "QUÁ HẠN"
- Nút "Reload" góc phải refresh từ DB

**Test REST trực tiếp:**
```bash
# Update status
curl -X PATCH http://localhost:8000/api/tasks/1 \
     -H 'Content-Type: application/json' \
     -d '{"status":"done"}'

# Delete
curl -X DELETE http://localhost:8000/api/tasks/1
```

## Phase 5b: test Web UI streaming + Tasks/Memory tabs

```bash
docker compose up -d --build
open http://localhost:3000
```

**Test SSE streaming chat:**
- Vào `/`, gõ *"Tạo task review schema Glowup deadline thứ 5"*
- Trong khi LLM xử lý, panel xám hiển thị:
  - "Đang gọi `create_task`"
  - Khi tool xong → "Xong `create_task`"
- Sau khi LLM compose xong → reply xuất hiện
- Test với task lâu hơn: *"Tóm tắt bài này https://..."* sẽ thấy `read_article` chạy

**Test Tasks page:**
- Vào `/tasks` → list task hiện tại, group theo status TODO/DOING/DONE
- Priority HIGH đỏ, MED vàng, LOW xám
- Filter dropdown lọc theo status
- Click chat tab → tạo task → reload `/tasks` thấy task mới

**Test Memory page:**
- Vào `/memory` → list summary các turn đã chat
- Filter "conversation_id" để xem riêng 1 session (vd `web-1715...` cho web, `tg:...` cho Telegram)
- Tag tools_used cho biết turn đó gọi tool nào

## Phase 5a: test Web UI cơ bản

```bash
# Build + start tất cả services
docker compose up -d --build
docker compose logs -f web   # đợi "Ready in ..."

# Mở browser
open http://localhost:3000
```

Login với password trong `.env` (`WEB_PASSWORD`). Sau đó:
- Chat input ở dưới, gõ tin nhắn → bot reply ở bubble như Telegram
- Logout → click button góc phải header
- Cookie auth `pai_auth` valid 30 ngày, HMAC-SHA256 sign

**Lưu ý chung cho Web:**
- Conversation ID web tách riêng Telegram → memory không lẫn (cố ý — để Phase 5b có thể thêm "switch chat" UI)
- Chat call qua Next.js proxy `/api/chat` → backend nội bộ `http://app:8000/api/chat`. Browser KHÔNG cần biết URL backend
- ask_user qua Web KHÔNG work yet: Web chat đi qua HTTP, ask_user tool gửi tin qua Telegram. Phase 5b sẽ unify (SSE bidirectional)

## Phase 4.6: test human-in-loop + headed mode

**Test ask_user qua Telegram:**
1. Trên Telegram bot, gõ: *"Hãy hỏi tôi 1 câu test rồi trả lời lại điều tôi nói"*
2. Bot sẽ gọi `ask_user("Bạn muốn nói gì?")` → gửi tin `[CẦN INPUT] Bạn muốn nói gì?`
3. Bạn reply 1 tin (vd "xin chào") → handler thấy có pending → divert vào InputRelay
4. Tool trả về user reply → LLM tiếp tục → bot trả lời
5. Nếu chần chừ > 180s → tool timeout → LLM nhận `error: timeout`

**Test /cancel:**
- Khi bot đang hỏi, gõ `/cancel` → InputRelay future bị cancel → LLM nhận error → bot trả lời "đã huỷ"

**Test ack 12s:**
- Gõ tin nhắn yêu cầu browse() (chậm 30-60s): *"Tìm bài hot nhất trên hackernews"*
- Sau 12s, bot tự gửi ack "Đang xử lý, hơi lâu một chút..." trước khi reply chính thức

**Test headed mode (chỉ khi cần — site bot-detect):**
```env
BROWSER_HEADLESS=false
```
```bash
docker compose up -d --build browser_service
docker compose logs browser_service | grep xvfb_started
```
Nếu log `xvfb_started display=:99 pid=...` → headed OK. Nếu `xvfb_not_found` → fallback headless. Chrome lúc này chạy headed bên trong Xvfb virtual display.

**Lần đầu build** mất ~5-10 phút (pull image Playwright base ~1.2GB + Chromium + trafilatura + sentence-transformers). Sau đó cached.

**Cảnh báo Phase 4:**
- Chromium headless KHÔNG work với SPA bot-detect (Gapo, Facebook, Instagram). Set `BROWSER_HEADLESS=false` + cần Xvfb — defer Phase 4.5.
- `storage_state.json` = full account access. Nếu seed manual (export cookies), encrypt volume.
- Browser timeout 60s từ phía client — site nặng JS có thể fail. Tăng `BROWSER_DEFAULT_TIMEOUT_MS` nếu cần.
- Image browser_service ~2GB. Tổng compose ~4GB disk. OK cho VPS, không OK cho container nhỏ.

## Phase 3: test memory

```bash
# 1. Chat vài turn để bot có memory
curl -X POST http://localhost:8000/api/chat \
     -H 'Content-Type: application/json' \
     -d '{"text":"Tạo task review schema Glowup","conversation_id":"test"}'
curl -X POST http://localhost:8000/api/chat \
     -H 'Content-Type: application/json' \
     -d '{"text":"Task này quan trọng vì deadline thứ 5","conversation_id":"test"}'

# 2. Đợi 2-3 giây cho fire-and-forget summarize chạy xong

# 3. Inspect memory đã lưu
curl http://localhost:8000/api/memory | jq

# 4. Test recall qua chat (LLM tự gọi recall_memory tool)
curl -X POST http://localhost:8000/api/chat \
     -H 'Content-Type: application/json' \
     -d '{"text":"Lần trước tôi nói gì về schema Glowup?","conversation_id":"test2"}'
```

Lưu ý: lần đầu chạy với `EMBEDDING_PROVIDER=local`, model ~470MB **đã được pre-download** vào image lúc build → cold start chỉ ~3-5 giây để load vào RAM. Nếu thấy log `loading_embedding_model` đến `embedding_model_loaded` mất quá 30s → check Docker memory limit (cần ≥1.5GB RAM cho process).

Switch sang OpenAI nếu muốn nhẹ + nhanh:
```env
EMBEDDING_PROVIDER=openai
OPENAI_API_KEY=sk-proj-xxx
```

## Phase 2: test cron + reminder không phải đợi

```bash
# Trigger digest cron ngay (như sáng mai 8h)
curl -X POST http://localhost:8000/api/admin/run-digest
# → bot DM vào TELEGRAM_OWNER_CHAT_ID nội dung digest

# Tạo reminder fire trong 1 phút, sau đó force poll
curl -X POST http://localhost:8000/api/chat \
     -H 'Content-Type: application/json' \
     -d '{"text":"Nhắc tôi sau 1 phút về task 1"}'
# Đợi 1 phút hoặc force poll:
curl -X POST http://localhost:8000/api/admin/run-reminders
```

Cấu hình cron (mặc định 08:00 Asia/Ho_Chi_Minh):
```env
DIGEST_CRON_HOUR=8
DIGEST_CRON_MINUTE=0
REMINDER_POLL_MINUTES=1
TELEGRAM_OWNER_CHAT_ID=<chat_id_của_bạn>
```

Nếu `TELEGRAM_OWNER_CHAT_ID` trống nhưng `TELEGRAM_ALLOWED_USERS` có đúng 1 user → tự dùng user đó.

## Troubleshooting

| Lỗi | Xử lý |
|---|---|
| `OPENROUTER_API_KEY missing` | Check `.env` — có file, có dòng đó không. `docker compose down && up -d` để reload env |
| Bot không reply | `docker compose logs app` — xem có log `polling started` không. Check token đúng không |
| `relation "task" does not exist` | Migration chưa chạy. `docker compose down -v && up -d` để recreate DB volume |
| LLM trả lời nhưng không gọi tool | Model không hỗ trợ tool-calling. Đổi `LLM_MODEL=anthropic/claude-haiku-4-5` hoặc `openai/gpt-4o-mini` |
| 429 rate-limit từ OpenRouter | Free tier 20 req/phút. Đợi 1 phút hoặc nạp $5 để paid tier |
| Docker build chậm ~5-10 phút | Lần đầu cần tải torch CPU (~200MB) + model embedding (~470MB). Lần sau Docker cache |
| Image quá lớn (~2GB) | Switch `EMBEDDING_PROVIDER=openai` → bỏ torch + model → image còn ~400MB |
| `memory_recall_failed` log warning | Embedding model chưa load xong (lần đầu) hoặc OpenAI key sai. Bot vẫn reply, chỉ thiếu context cũ |
| `dimensions=384 not supported` (OpenAI) | Dùng model cũ. Phải dùng `text-embedding-3-small` hoặc `text-embedding-3-large` |
| `browser_service không kết nối được` | Container chưa start hoặc build fail. `docker compose logs browser_service` xem chi tiết |
| Chromium crash SIGSEGV trong container | `shm_size: 2gb` đã set trong compose. Nếu vẫn lỗi → check OOM với `docker stats` |
| `read_article` trả text rỗng | Trang JS-heavy chưa render kịp. Tăng `BROWSER_DEFAULT_TIMEOUT_MS=40000` hoặc đổi `nav_wait_until=networkidle` |
| Trafilatura extract sai bài | Một số trang weird HTML. Fallback `page.innerText` đã chạy nhưng kém clean. Phase 4.5 sẽ thêm readability lib |
| `browse()` báo OPENROUTER_API_KEY chưa set | Compose chưa pass env. Check `.env` có `OPENROUTER_API_KEY=` rồi `docker compose up -d browser_service` để reload env |
| `browse()` step 0 không action gì | LLM model trả format sai (cũ / yếu). Đổi `BROWSE_LLM_MODEL=anthropic/claude-haiku-4-5` hoặc `openai/gpt-4o-mini` |
| `browse()` chậm 2-3 phút | Bình thường nếu site nặng JS + nhiều step. Cap thấp xuống bằng `max_steps=5` trong task description |
| `browse()` mất hết tiền OpenRouter | Bật cost monitor: `curl http://localhost:8000/api/audit?tool=browse` xem `args_json.task` + `result_json.steps_taken`. Đặt budget alert ở openrouter.ai |
| browser-use version mismatch | Pin version trong `browser_service/Dockerfile`. Test trước khi upgrade vì API hay thay đổi |
| `ask_user` luôn timeout | Không có user_id trong `TELEGRAM_OWNER_CHAT_ID`. Bot không biết DM ai. Set var rồi `up -d app` |
| Bot gửi tin nhưng `/cancel` không huỷ | InputRelay key theo `chat_id`. Nếu DM private thì chat_id = user_id. Check `docker logs app \| grep input_relay` |
| Đang chờ input mà user gõ command (vd /digest) | Slash command bypass `_on_message`, không ảnh hưởng InputRelay. Vẫn pending sau lệnh đó |
| `xvfb_not_found` khi headless=false | Image base có Xvfb sẵn — nếu thiếu, custom Dockerfile thì `apt install xvfb` |
| Chromium headed crash khi vừa start | DISPLAY chưa ready. Tăng `await asyncio.sleep(1)` lên 2s trong `browser.py:_start_xvfb` |
| Web login: "Sai mật khẩu" | `WEB_PASSWORD` chưa set hoặc khác. Check `.env` rồi `docker compose up -d web` reload env |
| Web build fail "Edge runtime cannot use node:crypto" | Middleware đã dùng Web Crypto API — không sửa lại sang `node:crypto`. Route handlers thì OK dùng node:crypto |
| Web hiển thị "(Lỗi mạng: ...)" khi gửi | `BACKEND_URL` sai hoặc app container chưa healthy. `docker compose logs app` check |
| Cookie auth không lưu | Trình duyệt block cookie SameSite. Set `SECURE=true` chỉ khi HTTPS. Local HTTP → để `secure: false` |
| Đăng nhập rồi mà vẫn redirect /login | `JWT_SECRET` khác giữa login route và middleware. Đảm bảo cùng 1 env var trong compose |
| SSE chat không stream, hiện full sau 30s | Reverse proxy buffer SSE. Header `X-Accel-Buffering: no` đã set. Nếu prod Cloudflare → enable "Disable buffering" |
| Tasks page hiển thị `(không có description)` | Backend `/api/tasks` chỉ trả các field cơ bản. Phase 5c thêm full detail view |
| Memory page hiển thị `error: backend unreachable` | App container chưa healthy. `docker compose logs app` xem có lỗi DB không |
| `run_agent_stream` async generator import error | Đảm bảo `app/agent/loop.py` đã import `AsyncIterator` từ `typing`. Restart container nếu hot reload không kích hoạt |
| Button "→ Xong" không cập nhật UI | Check Network tab DevTools — PATCH `/api/tasks/N` trả 200 không? Nếu 502 → app container DB conn down |
| Task xóa rồi vẫn còn hiện | State chưa update — refresh trang. Hoặc DELETE response không OK — check `docker compose logs app` |
| Cột tasks chen chúc trên mobile | Grid responsive 1 col mobile, 3 col md+ (≥768px). Dùng máy desktop để xem Kanban đầy đủ |
| "QUÁ HẠN" label sai múi giờ | Browser tính `Date.now()` theo timezone client. Backend lưu UTC, hiển thị `toLocaleString("vi-VN")` — OK với máy VN |
| `/api/google/auth` redirect lỗi 400 invalid_redirect | URI trong Cloud Console phải EXACT match `GOOGLE_REDIRECT_URI`. Kể cả trailing slash. Edit lại trên Console |
| OAuth screen "App chưa được xác minh" | Bình thường khi Testing mode. Bấm "Advanced" → "Go to ... (unsafe)". Hoặc thêm email vào Test users |
| Tool gmail trả "Chưa link Google" sau refresh | Refresh token có thể đã revoke. Vào https://myaccount.google.com/permissions remove rồi `/api/google/auth` lại |
| `Calendar HTTP 404: Calendar not found` | calendar primary cho Gmail account chính. Workspace tổ chức không có primary calendar — set `CALENDAR_ID=...` env (chưa hỗ trợ Phase 5d, defer) |
| Date parse fail "isoformat" | LLM gửi sai format. Prompt đã ép ISO 8601 nhưng đôi khi miss. Dùng model tốt hơn (Sonnet) hoặc retry |
| `dimensions=384 not supported` (OpenAI embed) | Model cũ. Dùng `text-embedding-3-small` hoặc `text-embedding-3-large` |
| Switch LLM gateway (9router/OpenRouter/Together/...) | Config có 3 alias env: `LLM_API_KEY` > `9ROUTER_API_KEY` > `OPENROUTER_API_KEY` (đọc theo thứ tự, đặt 1 cái). Đổi `LLM_BASE_URL` + `LLM_MODEL` cho phù hợp gateway |
| AliasChoices pick empty key | Pydantic coi `KEY=` (empty string) là "set". Xoá hẳn dòng nếu không dùng, đừng để `=` trống |
| 401 từ 9router | Check key có scope đúng không. Format key 9router: `sk-<hex>-<id>-<hex>`. Test trực tiếp: `curl https://api.9router.io/v1/models -H "Authorization: Bearer $KEY"` |
| `model not found google/gemini-2.0-flash-001` | 9router/OpenRouter dùng prefix `google/`. Some gateway dùng `gemini-2.0-flash` (không prefix). Check docs gateway |

## Bước tiếp (Phase 5e / 4.7 / Polish)

Phase 5e (UI polish):
- Token-level SSE streaming (chữ chảy ra như ChatGPT) — refactor LLM call sang `stream=True`, handle tool_calls delta
- Drag-drop @dnd-kit thật trên `/tasks` (hiện dùng button)
- Inline edit deadline / title trên task card
- Web UI button "Connect Google" mở `/api/google/auth` trong popup
- Web ask_user unify (long-poll endpoint hoặc SSE bidirectional)
- Bulk action (checkbox multiselect tasks → Done/Delete batch)
- gmail_read full body tool + reply chain tools

Phase 4.7 (browser polish):
- OTP relay MID-BROWSE — wrap browser-use với callback "ask user" để LLM trong browse() có thể yêu cầu input
- Login helper: 1 script chạy headed Chromium qua CDP debugger forward, user mở Chrome local → login → save storage_state
- Cost tracking real qua OpenRouter usage response

## Stop

```bash
docker compose down       # Giữ DB volume
docker compose down -v    # Xoá luôn DB (mất hết task)
```
