interface Evidence {
  title: string;
  year: string;
  url: string;
}
interface Brief {
  consensus: string;
  contradictions: string;
  knowledge_gaps: string;
  confidence: string;
}

export async function exportPresentation(
  query: string,
  persona: string,
  brief: Brief,
  evidence: Evidence[],
) {
  const { default: PptxGenJS } = await import("pptxgenjs");
  const deck = new PptxGenJS();
  deck.layout = "LAYOUT_WIDE";
  deck.title = query;
  deck.author = "Project Chimera";
  deck.subject = "Space biology evidence brief";
  const addSlide = (title: string, body: string) => {
    const slide = deck.addSlide();
    slide.background = { color: "FFFFFF" };
    slide.addText(title, {
      x: 0.65,
      y: 0.5,
      w: 12,
      h: 0.7,
      fontSize: 27,
      bold: true,
      color: "203D62",
    });
    slide.addText(body, {
      x: 0.65,
      y: 1.5,
      w: 12,
      h: 5,
      fontSize: 17,
      color: "24354A",
      breakLine: false,
      fit: "shrink",
      valign: "top",
    });
    slide.addText(
      "Project Chimera • Research support • Review source evidence before use",
      { x: 0.65, y: 7, w: 12, h: 0.2, fontSize: 9, color: "627084" },
    );
  };
  addSlide(
    "Research question",
    `${query}\n\nAudience: ${persona}\nConfidence: ${brief.confidence}`,
  );
  const clean = (text: string) => text.replace(/\[(\d+)\]\([^)]+\)/g, "[$1]");
  // Paginate long text instead of silently dropping research findings.
  for (const [title, text] of [
    ["Consensus", brief.consensus],
    ["Contradictions", brief.contradictions],
    ["Knowledge gaps", brief.knowledge_gaps],
  ]) {
    const content = clean(text);
    const chunks = content.match(/[\s\S]{1,1500}(?:\s|$)/g) || [content];
    chunks.forEach((chunk, i) =>
      addSlide(`${title}${i ? " (continued)" : ""}`, chunk),
    );
  }
  for (let i = 0; i < evidence.length; i += 4) {
    addSlide(
      "Source evidence",
      evidence
        .slice(i, i + 4)
        .map(
          (item, index) =>
            `[${i + index + 1}] ${item.title} (${item.year})\n${item.url}`,
        )
        .join("\n\n"),
    );
  }
  await deck.writeFile({
    fileName: `${query.replace(/[^a-z0-9]+/gi, "_").slice(0, 80)}-brief.pptx`,
  });
}
