export type ThemePref = "system" | "dark" | "light";
// v3: the space theme. A new key resets older saved choices to dark once.
const KEY = "aerosage.theme.v3";

localStorage.removeItem("aerosage.theme.v2");

export function getThemePref(): ThemePref {
  return (localStorage.getItem(KEY) as ThemePref) || "dark";
}

export function applyTheme(pref: ThemePref = getThemePref()) {
  const dark = pref === "dark" || (pref === "system" && !window.matchMedia?.("(prefers-color-scheme: light)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

export function setThemePref(pref: ThemePref) {
  localStorage.setItem(KEY, pref);
  applyTheme(pref);
}
