import { NextResponse } from "next/server";

// Proxy POST /api/chat → ${BACKEND_URL}/api/chat
// Browser không truy cập trực tiếp FastAPI → đỡ CORS + ẩn token nội bộ
export async function POST(req: Request) {
  const body = await req.json().catch(() => ({}));
  const backend = process.env.BACKEND_URL || "http://app:8000";

  try {
    const res = await fetch(`${backend}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      // Browser request timeout dài vì browse() có thể 30-90s
      signal: AbortSignal.timeout(180_000),
    });
    const data = await res.json().catch(() => ({ reply: "(backend trả non-JSON)" }));
    return NextResponse.json(data, { status: res.status });
  } catch (e: any) {
    return NextResponse.json(
      { reply: null, error: `backend unreachable: ${e?.message || e}` },
      { status: 502 },
    );
  }
}
