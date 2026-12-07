const PATHS = {
  research: "M11 4a7 7 0 1 0 4.2 12.6L20 21.4 21.4 20l-4.8-4.8A7 7 0 0 0 11 4zm0 2a5 5 0 1 1 0 10 5 5 0 0 1 0-10z",
  compare: "M4 4h7v16H4zM13 4h7v16h-7zM6 6v12h3V6zm9 0v12h3V6z",
  repository: "M4 5h16v4H4zm1 6h14v9H5zm2-4.5v1h10v-1zM9 13v2h6v-2z",
  documents: "M6 2h8l5 5v15H6zm7 1.5V8h4.5zM8 12h8v1.5H8zm0 3h8v1.5H8zm0 3h5v1.5H8z",
  history: "M12 3a9 9 0 1 1-8.5 6h2.2A7 7 0 1 0 12 5V3zm-1 4h2v5.2l3.6 2.1-1 1.7L11 13.4zM3 4l4 1-3 3z",
  settings: "M10.6 2h2.8l.5 2.6 1.8.8 2.2-1.5 2 2-1.5 2.2.8 1.8 2.6.5v2.8l-2.6.5-.8 1.8 1.5 2.2-2 2-2.2-1.5-1.8.8-.5 2.6h-2.8l-.5-2.6-1.8-.8-2.2 1.5-2-2 1.5-2.2-.8-1.8L2 13.4v-2.8l2.6-.5.8-1.8L3.9 6.1l2-2 2.2 1.5 1.8-.8zM12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7z",
  arrow: "M5 11h11.2l-4.6-4.6L13 5l7 7-7 7-1.4-1.4 4.6-4.6H5z",
  sidebar: "M3 4h18v16H3zm2 2v12h4V6zm6 0v12h8V6z",
  quote: "M5 7h5v5c0 3-1.5 5-4.5 5.5l-.5-1.5c1.6-.6 2.5-1.8 2.5-3H5zm9 0h5v5c0 3-1.5 5-4.5 5.5l-.5-1.5c1.6-.6 2.5-1.8 2.5-3H14z",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d={PATHS[name]} fill="currentColor" fillRule="evenodd" />
    </svg>
  );
}
