import type { ReactNode } from "react";
import type { Tool } from "./model";

const shapes: Record<Tool, ReactNode> = {
  select: <path d="M5 3l13 8-6 1.5L9.5 19z" />,
  arrow: <path d="M5 19L19 5M9 5h10v10" />,
  rect: <rect x="4" y="6" width="16" height="12" rx="2" />,
  ellipse: <ellipse cx="12" cy="12" rx="9" ry="7" />,
  pen: <path d="M4 20l1-5L16 4l4 4L9 19z" />,
  highlight: <path d="M9 14l-4 4v2h6l2-2M9 14l8-9 4 4-8 9z" />,
  text: <path d="M5 6V4h14v2M12 4v16M9 20h6" />,
  step: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M10.5 9.5L13 8v8" />
    </>
  ),
  pixelate: <path d="M4 4h5v5H4zM15 4h5v5h-5zM9.5 9.5h5v5h-5zM4 15h5v5H4zM15 15h5v5h-5z" />,
  "text-select": <path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3M8 9h8M8 12h8M8 15h5" />,
  crop: <path d="M6 2v16h16M2 6h16v16" />,
  redact: <rect x="3" y="8" width="18" height="8" rx="1.5" fill="currentColor" />,
};

export function Icon({ tool }: { tool: Tool }) {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor"
      strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {shapes[tool]}
    </svg>
  );
}
