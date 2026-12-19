/** Small line icons for the assistant's quick actions (decorative: the button's text is its name). */
const PATHS: Record<string, string[]> = {
  shield: ["M12 3l7 3v5c0 4.5-3 8.3-7 10-4-1.7-7-5.5-7-10V6l7-3z", "M9 12l2 2 4-4"],
  receipt: ["M6 3h12v18l-3-2-3 2-3-2-3 2V3z", "M9 8h6", "M9 12h6"],
  checklist: ["M9 6h11", "M9 12h11", "M9 18h11", "M4 6l1 1 2-2", "M4 12l1 1 2-2", "M4 18l1 1 2-2"],
  steps: ["M4 19h4v-4h4v-4h4V7h4", "M16 3l4 4-4 4"],
  upload: ["M12 16V4", "M7 9l5-5 5 5", "M4 16v3a1 1 0 001 1h14a1 1 0 001-1v-3"],
  ticket: ["M4 7h16v3a2 2 0 000 4v3H4v-3a2 2 0 000-4V7z", "M10 7v10"],
  headset: ["M4 14v-2a8 8 0 0116 0v2", "M4 14h3v5H5a1 1 0 01-1-1v-4z", "M20 14h-3v5h2a1 1 0 001-1v-4z"],
  inbox: ["M4 13l2-8h12l2 8", "M4 13v6h16v-6h-5a3 3 0 01-6 0H4z"],
  flag: ["M5 21V4", "M5 4h11l-2 4 2 4H5"],
  chart: ["M4 20h16", "M7 16v-5", "M12 16V7", "M17 16v-8"],
  users: ["M9 11a3 3 0 100-6 3 3 0 000 6z", "M3 20a6 6 0 0112 0", "M16 11a3 3 0 100-6", "M21 20a6 6 0 00-4-5.6"],
  scale: ["M12 4v16", "M6 20h12", "M5 8h14", "M5 8l-2 6a3 3 0 006 0L7 8", "M19 8l-2 6a3 3 0 006 0l-2-6"],
};

const BY_ACTION: Record<string, keyof typeof PATHS> = {
  benefits: "shield",
  plan: "shield",
  claims: "receipt",
  documents: "checklist",
  readiness: "checklist",
  authorization: "steps",
  upload: "upload",
  request: "ticket",
  person: "headset",
  queue: "inbox",
  escalate: "flag",
  first: "flag",
  dashboard: "chart",
  users: "users",
  appeals: "scale",
};

export function QuickActionIcon({ id }: { id: string }) {
  const paths = PATHS[BY_ACTION[id] ?? "steps"] ?? [];
  return (
    <svg className="quick-action-icon" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {paths.map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  );
}
