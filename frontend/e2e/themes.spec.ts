import { expect, test } from "@playwright/test";
import { THEMES } from "../src/themes";

// WCAG 2 relative luminance and contrast ratio.
const luminance = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a: string, b: string) => {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (light + 0.05) / (dark + 0.05);
};

// CSS color-mix(in srgb, a p%, b): each channel mixed as written.
const mix = (a: string, percent: number, b: string) =>
  "#" + [1, 3, 5].map((i) => {
    const value = Math.round(parseInt(a.slice(i, i + 2), 16) * percent / 100 + parseInt(b.slice(i, i + 2), 16) * (1 - percent / 100));
    return value.toString(16).padStart(2, "0");
  }).join("");

for (const theme of THEMES) {
  test(`the ${theme.label} neutrals keep text readable`, () => {
    // As --bg and --user-bg in styles.css.
    for (const background of [mix(theme.contrastBg, 10, "#fcfcfb"), mix(theme.contrastBg, 25, "#f4f4f2")]) {
      expect(contrast("#23262b", background)).toBeGreaterThanOrEqual(4.5); // --ink
      expect(contrast("#646a73", background)).toBeGreaterThanOrEqual(4.5); // --muted
      expect(contrast(theme.accent, background)).toBeGreaterThanOrEqual(4.5);
    }
  });


  test(`the ${theme.label} color is readable`, () => {
    // Accent text on white, the page background, and its own tint; white text on the accent.
    for (const background of ["#ffffff", "#faf8f4", theme.soft]) {
      expect(contrast(theme.accent, background)).toBeGreaterThanOrEqual(4.5);
    }
    // The contrasting tint carries its own text and the body text, and differs from the accent's tint.
    expect(contrast(theme.contrastInk, theme.contrastBg)).toBeGreaterThanOrEqual(4.5);
    expect(contrast("#23262b", theme.contrastBg)).toBeGreaterThanOrEqual(4.5);
    expect(theme.contrastBg).not.toBe(theme.soft);
  });
}

test("each color has a distinct name and value", () => {
  expect(new Set(THEMES.map((theme) => theme.id)).size).toBe(THEMES.length);
  expect(new Set(THEMES.map((theme) => theme.accent)).size).toBe(THEMES.length);
  expect(THEMES[0]).toMatchObject({ id: "blue", accent: "#2f5d8a", soft: "#e6eef6" });
});
