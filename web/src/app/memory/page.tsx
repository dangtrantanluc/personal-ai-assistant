"use client";

import { useEffect, useState } from "react";

type Memory = {
  id: number;
  conversation_id: string | null;
  summary: string;
  tools_used: { names?: string[] } | null;
  created_at: string | null;
};

function fmtTime(iso: string | null) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString("vi-VN");
  } catch {
    return iso;
  }
}

export default function MemoryPage() {
  const [entries, setEntries] = useState<Memory[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [convFilter, setConvFilter] = useState<string>("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    const qs = new URLSearchParams({ limit: "50" });
    if (convFilter) qs.set("conversation_id", convFilter);
    fetch(`/api/memory?${qs.toString()}`)
      .then((r) => r.json())
      .then((d) => {
        if (!active) return;
        setEntries(d.entries || []);
        setError(null);
      })
      .catch((e) => active && setError(String(e)))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [convFilter]);

  return (
    <div className="max-w-3xl w-full mx-auto px-4 py-4 flex-1">
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-lg font-semibold">Memory</h1>
        <input
          value={convFilter}
          onChange={(e) => setConvFilter(e.target.value)}
          placeholder="Lọc theo conversation_id (vd 'web-...')"
          className="bg-panel border border-border rounded px-2 py-1 text-sm w-72"
        />
      </div>

      {loading && <div className="text-muted text-sm">Đang tải...</div>}
      {error && <div className="text-red-400 text-sm">Lỗi: {error}</div>}

      {!loading && !error && entries.length === 0 && (
        <div className="text-muted text-sm text-center py-12">
          Chưa có memory nào. Chat vài tin để bot tự tóm tắt.
        </div>
      )}

      <ul className="space-y-2">
        {entries.map((m) => (
          <li
            key={m.id}
            className="bg-panel border border-border rounded-lg px-3 py-2"
          >
            <div className="flex items-baseline gap-2 mb-1">
              <span className="text-muted text-xs shrink-0">#{m.id}</span>
              <span className="text-muted text-xs shrink-0">{fmtTime(m.created_at)}</span>
              {m.conversation_id && (
                <code className="text-xs text-muted">{m.conversation_id}</code>
              )}
            </div>
            <div className="text-sm">{m.summary}</div>
            {m.tools_used?.names && m.tools_used.names.length > 0 && (
              <div className="mt-1 flex gap-1 flex-wrap">
                {m.tools_used.names.map((n) => (
                  <span
                    key={n}
                    className="text-xs bg-bg border border-border rounded px-1.5 py-0.5 font-mono"
                  >
                    {n}
                  </span>
                ))}
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
