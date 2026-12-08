/**
 * Color presets. The learner's background suggests one (backend/app/personalize.py)
 * and they can switch at any time. Each passes WCAG AA (4.5:1) for accent text on
 * white and on the soft tint, and for white text on the accent; e2e/themes.spec.ts checks.
 */
export type Theme = {
  id: string;
  label: string;
  accent: string;
  soft: string;
  /** A tint and text color opposite the accent, for things set apart, such as Linkup's outsiders. */
  contrastBg: string;
  contrastInk: string;
};

export const THEMES: Theme[] = [
  { id: "blue", label: "Blue", accent: "#2f5d8a", soft: "#e6eef6", contrastBg: "#fdf0cf", contrastInk: "#6b4e00" },
  { id: "teal", label: "Teal", accent: "#1c6965", soft: "#e1f0ee", contrastBg: "#fbe6e3", contrastInk: "#8a2e28" },
  { id: "green", label: "Green", accent: "#386834", soft: "#e7f0e3", contrastBg: "#f5e6f3", contrastInk: "#7a2f6e" },
  { id: "plum", label: "Plum", accent: "#6d3c77", soft: "#f2e8f3", contrastBg: "#e9f2db", contrastInk: "#45601c" },
  { id: "rust", label: "Rust", accent: "#9c4219", soft: "#f8eae2", contrastBg: "#e1eef7", contrastInk: "#1f5578" },
  { id: "slate", label: "Slate", accent: "#4a5567", soft: "#eaedf1", contrastBg: "#fdf0cf", contrastInk: "#6b4e00" },
  { id: "rose", label: "Rose", accent: "#a3325e", soft: "#f8e7ee", contrastBg: "#def1ea", contrastInk: "#1d6150" },
  { id: "ochre", label: "Ochre", accent: "#7a5800", soft: "#f6efdc", contrastBg: "#e7e8f8", contrastInk: "#3a3f8c" },
];

export const themeFor = (id: string) => THEMES.find((theme) => theme.id === id) ?? THEMES[0];

/** Every colored element uses these variables; the neutrals in styles.css mix in contrastBg. */
export function applyTheme(id: string) {
  const theme = themeFor(id);
  const root = document.documentElement.style;
  root.setProperty("--accent", theme.accent);
  root.setProperty("--accent-soft", theme.soft);
  root.setProperty("--contrast-bg", theme.contrastBg);
  root.setProperty("--contrast-ink", theme.contrastInk);
}
