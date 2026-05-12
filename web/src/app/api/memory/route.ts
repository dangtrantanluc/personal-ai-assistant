import { NextResponse } from "next/server";

export async function GET(req: Request) {
  const url = new URL(req.url);
  const backend = process.env.BACKEND_URL || "http://app:8000";
  try {
    const res = await fetch(`${backend}/api/memory${url.search}`, {
      signal: AbortSignal.timeout(15_000),
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (e: any) {
    return NextResponse.json(
      { entries: [], error: `backend unreachable: ${e?.message || e}` },
      { status: 502 },
    );
  }
}
