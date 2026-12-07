import type { AnswerPayload, ConversationDetail } from "../../lib/types";

const KIND = { documented: "Documented", interpretation: "Interpretation", not_established: "Not established" } as const;

export function conversationToMarkdown(c: ConversationDetail): string {
  const lines = [`# ${c.title}`, "", `Exported ${new Date().toISOString().slice(0, 10)} from AEROSAGE. Research support only; not maintenance approval.`, ""];
  const sources = new Map<string, number>();
  for (const m of c.messages) {
    if (m.role === "user") {
      lines.push(`## Q: ${m.content}`, "");
      continue;
    }
    const p = m.payload as AnswerPayload;
    if (!p.statements) continue;
    if (p.insufficient_evidence) lines.push("> The indexed sources do not fully answer this question.", "");
    for (const s of p.statements) {
      const refs = s.citations.map((ct) => {
        const key = `${ct.document_title}, p. ${ct.page_number}`;
        if (!sources.has(key)) sources.set(key, sources.size + 1);
        return `[${sources.get(key)}]`;
      });
      lines.push(`- **${KIND[s.kind]}:** ${s.text} ${refs.join("")}`.trimEnd());
      for (const ct of s.citations) lines.push(`  > "${ct.quote}"`);
    }
    lines.push("");
  }
  if (sources.size) {
    lines.push("## Sources", "");
    for (const [key, n] of sources) lines.push(`${n}. ${key}`);
  }
  return lines.join("\n") + "\n";
}
