import { NextResponse } from "next/server";

const backend = () => process.env.BACKEND_URL || "http://app:8000";

export async function PATCH(req: Request, { params }: { params: { id: string } }) {
  const body = await req.text();
  try {
    const res = await fetch(`${backend()}/api/tasks/${params.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body,
      signal: AbortSignal.timeout(15_000),
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (e: any) {
    return NextResponse.json(
      { ok: false, error: `backend unreachable: ${e?.message || e}` },
      { status: 502 },
    );
  }
}

export async function DELETE(_req: Request, { params }: { params: { id: string } }) {
  try {
    const res = await fetch(`${backend()}/api/tasks/${params.id}`, {
      method: "DELETE",
      signal: AbortSignal.timeout(15_000),
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (e: any) {
    return NextResponse.json(
      { ok: false, error: `backend unreachable: ${e?.message || e}` },
      { status: 502 },
    );
  }
}
