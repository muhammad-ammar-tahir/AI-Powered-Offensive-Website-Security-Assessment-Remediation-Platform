export const isDemoMode = import.meta.env.VITE_DEMO_MODE === 'true'

export function demoArray<T>(items: T[]): T[] & { _demo: true } {
  return Object.assign([...items], { _demo: true as const })
}

