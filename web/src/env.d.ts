interface ImportMetaEnv {
  /** URL стиля карты MapLibre (по умолчанию — OpenFreeMap). */
  readonly VITE_MAP_STYLE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
