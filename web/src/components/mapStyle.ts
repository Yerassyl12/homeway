import { setWorkerUrl } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'

// Vite перекладывает библиотеку при сборке, и она теряет путь к своему фоновому обработчику.
setWorkerUrl(workerUrl)

/** Бесплатная карта OpenStreetMap без ключа; можно заменить через .env. */
export const MAP_STYLE_URL =
  import.meta.env.VITE_MAP_STYLE_URL ?? 'https://tiles.openfreemap.org/styles/liberty'
