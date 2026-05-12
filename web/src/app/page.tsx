"use client";

import { useEffect, useRef, useState } from "react";

type Msg = { role: "user" | "assistant"; content: string };
type Activity = { name: string; status: "running" | "ok" | "fail" };

export default function ChatPage() {
  const [messages, setMessages] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [activity, setActivity] = useState<Activity[]>([]);
  const [conversationId] = useState(() => `web-${Date.now()}`);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, loading, activity]);

  async function send() {
    const text = input.trim();
    if (!text || loading) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", content: text }]);
    setActivity([]);
    setLoading(true);

    let assistantText = "";
    let assistantPushed = false;

    try {
      const res = await fetch("/api/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, conversation_id: conversationId }),
      });
      if (!res.body) throw new Error("no body");

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split("\n\n");
        buffer = chunks.pop() || "";

        for (const chunk of chunks) {
          if (!chunk.trim()) continue;
          let evt = "";
          let data = "";
          for (const line of chunk.split("\n")) {
            if (line.startsWith("event: ")) evt = line.slice(7).trim();
            else if (line.startsWith("data: ")) data = line.slice(6);
          }
          if (!evt) continue;
          let payload: any = null;
          try {
            payload = data ? JSON.parse(data) : null;
          } catch {}

          if (evt === "tool_call") {
            setActivity((a) => [...a, { name: payload?.name ?? "?", status: "running" }]);
          } else if (evt === "tool_result") {
            setActivity((a) => {
              const idx = a.findLastIndex(
                (x) => x.name === payload?.name && x.status === "running",
              );
              if (idx < 0) return a;
              const copy = a.slice();
              copy[idx] = { ...copy[idx], status: payload?.ok ? "ok" : "fail" };
              return copy;
            });
          } else if (evt === "delta") {
            assistantText += payload?.text ?? "";
            setMessages((m) => {
              if (!assistantPushed) {
                assistantPushed = true;
                return [...m, { role: "assistant", content: assistantText }];
              }
              return m.map((msg, i) =>
                i === m.length - 1 ? { ...msg, content: assistantText } : msg,
              );
            });
          } else if (evt === "error") {
            setMessages((m) => [
              ...m,
              { role: "assistant", content: `(Lỗi: ${payload?.message ?? "không rõ"})` },
            ]);
          }
        }
      }
    } catch (e) {
      setMessages((m) => [...m, { role: "assistant", content: `(Lỗi mạng: ${String(e)})` }]);
    } finally {
      setLoading(false);
    }
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  }

  return (
    <div className="flex-1 flex flex-col max-w-3xl w-full mx-auto px-4 py-4">
      <div ref={scrollRef} className="flex-1 overflow-y-auto space-y-3 pr-1">
        {messages.length === 0 && (
          <div className="text-muted text-sm py-12 text-center">
            <p className="mb-2">Chào! Bạn có thể nói tự nhiên, vd:</p>
            <ul className="space-y-1">
              <li>"Tạo task review schema deadline thứ 5"</li>
              <li>"Tôi có task gì hôm nay?"</li>
              <li>"Tóm tắt bài này: https://..."</li>
            </ul>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={m.role === "user" ? "flex justify-end" : "flex justify-start"}>
            <div
              className={
                "max-w-[80%] rounded-2xl px-4 py-2 whitespace-pre-wrap break-words " +
                (m.role === "user"
                  ? "bg-accent text-white rounded-br-md"
                  : "bg-panel border border-border rounded-bl-md")
              }
            >
              {m.content}
            </div>
          </div>
        ))}

        {loading && activity.length > 0 && (
          <div className="flex justify-start">
            <div className="bg-panel border border-border rounded-2xl rounded-bl-md px-4 py-2 text-muted text-sm space-y-1">
              {activity.map((a, i) => (
                <div key={i}>
                  {a.status === "running" && "Đang gọi"}
                  {a.status === "ok" && "Xong"}
                  {a.status === "fail" && "Lỗi"} <code className="text-text">{a.name}</code>
                </div>
              ))}
            </div>
          </div>
        )}

        {loading && activity.length === 0 && (
          <div className="flex justify-start">
            <div className="bg-panel border border-border rounded-2xl rounded-bl-md px-4 py-2 text-muted">
              Đang suy nghĩ...
            </div>
          </div>
        )}
      </div>

      <div className="mt-4 flex gap-2 items-end">
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={onKeyDown}
          rows={1}
          placeholder="Nhập tin nhắn... (Enter để gửi, Shift+Enter xuống dòng)"
          className="flex-1 bg-panel border border-border rounded-lg px-3 py-2 outline-none focus:border-accent resize-none min-h-[40px] max-h-40"
        />
        <button
          onClick={send}
          disabled={!input.trim() || loading}
          className="bg-accent hover:bg-accent/90 disabled:opacity-50 text-white rounded-lg px-4 py-2 transition"
        >
          Gửi
        </button>
      </div>
    </div>
  );
}
