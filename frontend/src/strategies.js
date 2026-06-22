// Shared chunking-strategy metadata used by the selector + upload panel.
// One-line explanations are surfaced in the UI so the user always knows what
// each strategy does.
export const STRATEGIES = [
  {
    id: "fixed",
    label: "Fixed",
    blurb: "512-token windows with 50-token overlap. Uniform sizes; ignores meaning.",
  },
  {
    id: "sentence",
    label: "Sentence",
    blurb: "Groups sentences together. Best default for prose and docs.",
  },
  {
    id: "paragraph",
    label: "Paragraph",
    blurb: "Splits on blank lines. Most coherent; sizes vary a lot.",
  },
];
