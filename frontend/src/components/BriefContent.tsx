import { Children, useCallback, useMemo, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";

const NO_CONCEPTS: string[] = [];

export function BriefContent({
  text,
  concepts = NO_CONCEPTS,
  onCitation,
}: {
  text: string;
  concepts?: string[];
  onCitation?: (index: number) => void;
}) {
  const highlight = useCallback(
    (children: ReactNode): ReactNode =>
      Children.map(children, (child) => {
        if (typeof child !== "string" || !concepts.length) return child;
        const terms = concepts
          .filter((term) => term.length > 2)
          .map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
        if (!terms.length) return child;
        const pattern = new RegExp(`\\b(${terms.join("|")})\\b`, "gi");
        return child.split(pattern).map((part, index) =>
          concepts.some((term) => term.toLowerCase() === part.toLowerCase()) ? (
            <span className="entity" key={index}>
              {part}
            </span>
          ) : (
            part
          ),
        );
      }),
    [concepts],
  );
  const components = useMemo(
    () => ({
      a: ({ href, children }: { href?: string; children?: ReactNode }) => {
        const number = Children.toArray(children)
          .join("")
          .replaceAll("[", "")
          .replaceAll("]", "");
        return onCitation && /^\d+$/.test(number) ? (
          <button
            type="button"
            className="citation"
            onClick={() => onCitation(Number(number) - 1)}
            aria-label={`Review source ${number}`}
          >
            {number}
          </button>
        ) : (
          <a href={href} target="_blank" rel="noopener noreferrer">
            {children}
          </a>
        );
      },
      p: ({ children }: { children?: ReactNode }) => (
        <p>{highlight(children)}</p>
      ),
      li: ({ children }: { children?: ReactNode }) => (
        <li>{highlight(children)}</li>
      ),
    }),
    [highlight, onCitation],
  );
  return <ReactMarkdown components={components}>{text}</ReactMarkdown>;
}
