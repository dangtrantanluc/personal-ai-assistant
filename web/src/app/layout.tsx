import "./globals.css";
import type { Metadata } from "next";
import Link from "next/link";
import Nav from "./_nav";

export const metadata: Metadata = {
  title: "Personal AI Assistant",
  description: "Trợ lý cá nhân của bạn",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="vi" className="dark">
      <body className="min-h-screen flex flex-col">
        <header className="border-b border-border bg-panel">
          <div className="max-w-3xl mx-auto px-4 h-12 flex items-center justify-between">
            <Link href="/" className="font-semibold tracking-tight">
              PAI
            </Link>
            <Nav />
            <form action="/api/auth/logout" method="POST">
              <button
                type="submit"
                className="text-sm text-muted hover:text-text transition"
              >
                Logout
              </button>
            </form>
          </div>
        </header>
        <main className="flex-1 flex flex-col">{children}</main>
      </body>
    </html>
  );
}
