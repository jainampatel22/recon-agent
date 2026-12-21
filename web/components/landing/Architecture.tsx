type Box = { x: number; y: number; w: number; h: number; title: string; sub: string; tone?: "jade" | "iris" | "navy" | "plain" };

const BOXES: Box[] = [
  { x: 20, y: 40, w: 180, h: 70, title: "Store OMS", sub: "JSON · rupee strings" },
  { x: 20, y: 150, w: 180, h: 70, title: "Payment gateway", sub: "webhook log · paise" },
  { x: 20, y: 260, w: 180, h: 70, title: "Marketplace", sub: "CSV report + payouts" },
  { x: 260, y: 150, w: 180, h: 70, title: "Connectors", sub: "retry, parse · or file import" },
  { x: 500, y: 150, w: 180, h: 70, title: "Typed tools", sub: "pydantic in and out" },
  { x: 740, y: 40, w: 180, h: 70, title: "Matching engine", sub: "customer YAML · integer paise", tone: "jade" },
  { x: 740, y: 150, w: 180, h: 70, title: "Writer", sub: "OpenRouter or rule-based", tone: "iris" },
  { x: 740, y: 260, w: 180, h: 70, title: "Amount guardrail", sub: "allow-list of tool amounts", tone: "iris" },
  { x: 980, y: 150, w: 180, h: 70, title: "Approval gate", sub: "one execute path · outbox", tone: "navy" },
  { x: 980, y: 260, w: 180, h: 70, title: "Finance reviewer", sub: "Next.js dashboard" },
];

const TONE = {
  jade: { stroke: "#9fe3cb", fill: "#f2fbf7", dot: "#3CC59A" },
  iris: { stroke: "#c4c8fa", fill: "#f5f6ff", dot: "#7B83F2" },
  navy: { stroke: "#1B1E3A", fill: "#ffffff", dot: "#1B1E3A" },
  plain: { stroke: "#E7E9EE", fill: "#ffffff", dot: "#8A90A0" },
};

export function Architecture() {
  return (
    <div className="card overflow-x-auto p-4 sm:p-6">
      <svg viewBox="0 0 1200 440" className="h-auto w-full min-w-[820px]" role="img" aria-label="Architecture: three partner portals feed connectors, typed tools, the matching engine and the writer. Amounts flow from the engine and words flow through the guardrail into the approval gate. Runs, actions, approvals and a hash-chained audit log are stored in SQLite.">
        <defs>
          <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0 L10 5 L0 10 z" fill="#B7BCC8" />
          </marker>
          <marker id="arr-jade" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0 L10 5 L0 10 z" fill="#3CC59A" />
          </marker>
          <marker id="arr-iris" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0 L10 5 L0 10 z" fill="#7B83F2" />
          </marker>
        </defs>

        <g fill="none" strokeWidth="1.5">
          <path d="M200 75 C 230 75, 230 185, 258 185" stroke="#B7BCC8" markerEnd="url(#arr)" />
          <path d="M200 185 L 258 185" stroke="#B7BCC8" markerEnd="url(#arr)" />
          <path d="M200 295 C 230 295, 230 185, 258 185" stroke="#B7BCC8" markerEnd="url(#arr)" />
          <path d="M440 185 L 498 185" stroke="#B7BCC8" markerEnd="url(#arr)" />
          <path d="M680 185 C 710 185, 710 75, 738 75" stroke="#3CC59A" markerEnd="url(#arr-jade)" />
          <path d="M680 185 L 738 185" stroke="#7B83F2" markerEnd="url(#arr-iris)" />
          <path d="M830 220 L 830 258" stroke="#7B83F2" markerEnd="url(#arr-iris)" />
          <path d="M920 75 C 950 75, 950 175, 978 175" stroke="#3CC59A" markerEnd="url(#arr-jade)" />
          <path d="M920 295 C 950 295, 950 197, 978 197" stroke="#7B83F2" markerEnd="url(#arr-iris)" />
          <path d="M1070 260 L 1070 222" stroke="#1B1E3A" markerEnd="url(#arr)" />
          <path d="M590 220 L 590 378" stroke="#B7BCC8" strokeDasharray="4 4" markerEnd="url(#arr)" />
          <path d="M1070 330 L 1070 378" stroke="#B7BCC8" strokeDasharray="4 4" markerEnd="url(#arr)" />
        </g>

        <g fontFamily="var(--font-geist-mono), monospace" fontSize="11" fill="#8A90A0">
          <text x="934" y="112" textAnchor="middle" fill="#19805f">amounts</text>
          <text x="944" y="268" textAnchor="middle" fill="#4a52c4">words</text>
          <text x="1078" y="245">approve · reject</text>
          <text x="600" y="300">every call</text>
          <text x="1080" y="360">every decision</text>
        </g>

        {BOXES.map((b) => {
          const t = TONE[b.tone ?? "plain"];
          return (
            <g key={b.title}>
              <rect x={b.x} y={b.y} width={b.w} height={b.h} rx="14" fill={t.fill} stroke={t.stroke} strokeWidth={b.tone === "navy" ? 1.5 : 1} />
              <circle cx={b.x + 18} cy={b.y + 26} r="3.5" fill={t.dot} />
              <text x={b.x + 30} y={b.y + 30} fontSize="14" fontWeight="500" fill="#14161F" fontFamily="var(--font-geist-sans), sans-serif">
                {b.title}
              </text>
              <text x={b.x + 18} y={b.y + 52} fontSize="12" fill="#8A90A0" fontFamily="var(--font-geist-sans), sans-serif">
                {b.sub}
              </text>
            </g>
          );
        })}

        <g>
          <rect x="260" y="380" width="900" height="48" rx="14" fill="#fafbfc" stroke="#E7E9EE" />
          <circle cx="280" cy="404" r="3.5" fill="#14161F" />
          <text x="292" y="408" fontSize="14" fontWeight="500" fill="#14161F" fontFamily="var(--font-geist-sans), sans-serif">
            SQLite
          </text>
          <text x="350" y="408" fontSize="12" fill="#8A90A0" fontFamily="var(--font-geist-sans), sans-serif">
            runs · mismatches · actions · approvals · hash-chained audit log of every tool call, guardrail block, approval and execution
          </text>
        </g>
      </svg>
      <div className="mt-4 flex flex-wrap gap-x-6 gap-y-2 px-2 text-xs text-muted">
        <span className="inline-flex items-center gap-2"><span className="h-0.5 w-5 bg-jade" /> amounts, from code only</span>
        <span className="inline-flex items-center gap-2"><span className="h-0.5 w-5 bg-iris" /> words, checked before use</span>
        <span className="inline-flex items-center gap-2"><span className="h-0.5 w-5 border-t border-dashed border-[#B7BCC8]" /> logged</span>
      </div>
    </div>
  );
}
