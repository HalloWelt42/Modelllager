export type ThemeMode = 'system' | 'light' | 'dark';
export type Appearance = { mode: ThemeMode; scale: number };
// 100 Prozent sind 17 px Grundschrift (abgenommener Entwurf KI-47)
export const scaleSteps = [80, 90, 100, 112, 125, 140, 160, 180, 200] as const;
export const defaultScale = 100;
export const appearanceKey = 'modelllager-darstellung';

export function normalizeAppearance(value: unknown): Appearance {
  const data =
    value && typeof value === 'object' ? (value as Partial<Appearance>) : {};
  const mode =
    data.mode === 'light' || data.mode === 'dark' ? data.mode : 'system';
  const scale =
    typeof data.scale === 'number' && Number.isFinite(data.scale)
      ? Math.min(200, Math.max(80, data.scale))
      : defaultScale;
  return { mode, scale };
}

export function readAppearance(storage?: Pick<Storage, 'getItem'>): Appearance {
  try {
    return normalizeAppearance(
      JSON.parse((storage ?? localStorage).getItem(appearanceKey) || '{}'),
    );
  } catch {
    return normalizeAppearance(null);
  }
}

export function writeAppearance(
  value: Appearance,
  storage?: Pick<Storage, 'setItem'>,
): boolean {
  try {
    (storage ?? localStorage).setItem(
      appearanceKey,
      JSON.stringify(normalizeAppearance(value)),
    );
    return true;
  } catch {
    return false;
  }
}

export function nextScale(value: number, direction: 1 | -1): number {
  return direction > 0
    ? (scaleSteps.find((step) => step > value) ?? 200)
    : ([...scaleSteps].reverse().find((step) => step < value) ?? 80);
}

export function resolveTheme(mode: ThemeMode, dark: boolean): 'light' | 'dark' {
  return mode === 'system' ? (dark ? 'dark' : 'light') : mode;
}

export function appearanceAction(
  value: Appearance,
  action: string,
): Appearance {
  if (action === 'font-increase')
    return { ...value, scale: nextScale(value.scale, 1) };
  if (action === 'font-decrease')
    return { ...value, scale: nextScale(value.scale, -1) };
  if (action === 'font-reset') return { ...value, scale: defaultScale };
  if (['theme-light', 'theme-dark', 'theme-system'].includes(action))
    return { ...value, mode: action.slice(6) as ThemeMode };
  return value;
}

export function applyAppearance(value: Appearance): void {
  const root = document.documentElement;
  root.dataset.theme = resolveTheme(
    value.mode,
    matchMedia('(prefers-color-scheme: dark)').matches,
  );
  root.dataset.wahl = value.mode;
  root.style.setProperty('--schrift', String(value.scale / 100));
}
