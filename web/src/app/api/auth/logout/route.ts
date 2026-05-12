import { NextResponse } from "next/server";
import { cookies } from "next/headers";

const COOKIE_NAME = "pai_auth";

export async function POST() {
  cookies().delete(COOKIE_NAME);
  return NextResponse.redirect(new URL("/login", process.env.PUBLIC_URL || "http://localhost:3000"));
}
