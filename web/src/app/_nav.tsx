"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const TABS = [
  { href: "/", label: "Chat" },
  { href: "/tasks", label: "Tasks" },
  { href: "/memory", label: "Memory" },
];

export default function Nav() {
  const pathname = usePathname();
  return (
    <nav className="flex gap-4 text-sm">
      {TABS.map((t) => {
        const active = pathname === t.href || (t.href !== "/" && pathname.startsWith(t.href));
        return (
          <Link
            key={t.href}
            href={t.href}
            className={
              "transition hover:text-text " + (active ? "text-text" : "text-muted")
            }
          >
            {t.label}
          </Link>
        );
      })}
    </nav>
  );
}
