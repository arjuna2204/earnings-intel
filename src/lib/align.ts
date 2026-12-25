/** One value per day of `series`: the other series' last close on or before that day (null before it starts). */
export function alignCloses(
  series: readonly { date: string }[],
  other: readonly { date: string; adj_close: number }[],
): (number | null)[] {
  const out: (number | null)[] = [];
  let j = 0;
  let last: number | null = null;
  for (const p of series) {
    while (j < other.length && other[j].date <= p.date) last = other[j++].adj_close;
    out.push(last);
  }
  return out;
}
