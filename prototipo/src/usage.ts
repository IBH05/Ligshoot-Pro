/** Lo enviado a Azure cada día del mes en curso. */
export type Days = Record<string, { chars?: number; images?: number }>;

export interface Month {
  total: number;
  /** Un valor por día, del 1 a hoy. */
  days: { day: number; value: number }[];
}

export function month(usage: Days, kind: "chars" | "images", today: Date): Month {
  // Fecha local, como la que apunta el motor.
  const prefix = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-`;
  const days = Array.from({ length: today.getDate() }, (_, i) => ({
    day: i + 1,
    value: usage[prefix + String(i + 1).padStart(2, "0")]?.[kind] ?? 0,
  }));
  return { total: days.reduce((sum, d) => sum + d.value, 0), days };
}
