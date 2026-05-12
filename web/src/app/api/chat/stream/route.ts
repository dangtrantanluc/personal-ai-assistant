// Proxy SSE: forward request → FastAPI /api/chat/stream, pipe response stream về browser.
// Set headers SSE rõ ràng để Next.js không buffer.

export async function POST(req: Request) {
  const body = await req.text();
  const backend = process.env.BACKEND_URL || "http://app:8000";

  let upstream: Response;
  try {
    upstream = await fetch(`${backend}/api/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      // Không set timeout — SSE giữ kết nối lâu (browse() có thể 90s+)
    });
  } catch (e: any) {
    return new Response(
      `event: error\ndata: {"message":"backend unreachable: ${e?.message || e}"}\n\n`,
      {
        status: 502,
        headers: { "Content-Type": "text/event-stream" },
      },
    );
  }

  return new Response(upstream.body, {
    status: upstream.status,
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no",
    },
  });
}

// Disable Next.js response buffering cho route này
export const dynamic = "force-dynamic";
