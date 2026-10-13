export function decodeNick(v?: string | null): string {
  if (!v) return "";
  let s = v;
  try {
    if (/%[0-9a-fA-F]{2}/.test(s)) s = decodeURIComponent(s);
  } catch {
    /* keep raw */
  }
  return s.replace(/\\u([0-9a-fA-F]{4})/g, (_, h) => String.fromCharCode(parseInt(h, 16)));
}
