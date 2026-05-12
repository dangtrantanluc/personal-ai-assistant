import { NextResponse } from "next/server";
import { cookies } from "next/headers";
import crypto from "node:crypto";

// Token được sign bằng JWT_SECRET — đơn giản hơn JWT đầy đủ cho personal use.
// Format: <payload-b64>.<sig-hex>; payload chỉ có exp timestamp.

const COOKIE_NAME = "pai_auth";
const TTL_SEC = 60 * 60 * 24 * 30; // 30 ngày

function sign(payload: string, secret: string) {
  return crypto.createHmac("sha256", secret).update(payload).digest("hex");
}

export async function POST(req: Request) {
  const { password } = await req.json().catch(() => ({}));
  const expected = process.env.WEB_PASSWORD;
  const secret = process.env.JWT_SECRET || "dev-secret-change-me";

  if (!expected || !password || password !== expected) {
    return NextResponse.json({ ok: false, error: "invalid password" }, { status: 401 });
  }

  const exp = Math.floor(Date.now() / 1000) + TTL_SEC;
  const payload = Buffer.from(JSON.stringify({ exp })).toString("base64url");
  const sig = sign(payload, secret);
  const token = `${payload}.${sig}`;

  cookies().set(COOKIE_NAME, token, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    maxAge: TTL_SEC,
    path: "/",
  });

  return NextResponse.json({ ok: true });
}
