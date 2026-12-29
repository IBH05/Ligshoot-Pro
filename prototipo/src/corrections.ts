/** Una falta; `from` y `to` son posiciones en el texto. */
export interface Match {
  from: number;
  to: number;
  message: string;
  spelling: boolean;
  replacements: string[];
  /** Falso: podría ser un nombre o código; solo se cambia eligiéndolo. */
  sure?: boolean;
}

/** Cambia una falta y recoloca las demás; las que se pisen con ella se van. */
export function apply(text: string, matches: Match[], chosen: Match, replacement: string) {
  const shift = replacement.length - (chosen.to - chosen.from);
  return {
    text: text.slice(0, chosen.from) + replacement + text.slice(chosen.to),
    matches: matches.flatMap((m) => {
      if (m.to <= chosen.from) return [m];
      if (m.from >= chosen.to) return [{ ...m, from: m.from + shift, to: m.to + shift }];
      return [];
    }),
  };
}

/** La primera sugerencia de cada falta, de atrás adelante para no mover las que faltan. */
export function applyAll(text: string, matches: Match[]) {
  let limit = text.length;
  for (const m of [...matches].sort((a, b) => b.from - a.from)) {
    if (!m.replacements.length || m.sure === false || m.to > limit) continue;
    text = text.slice(0, m.from) + m.replacements[0] + text.slice(m.to);
    limit = m.from;
  }
  return text;
}

/** El texto en trozos, cada falta aparte, para subrayarlas. */
export function pieces(text: string, matches: Match[]) {
  const out: { text: string; match: Match | null }[] = [];
  let at = 0;
  for (const match of [...matches].sort((a, b) => a.from - b.from)) {
    if (match.from < at || match.to > text.length) continue;
    out.push({ text: text.slice(at, match.from), match: null });
    out.push({ text: text.slice(match.from, match.to), match });
    at = match.to;
  }
  out.push({ text: text.slice(at), match: null });
  return out;
}
