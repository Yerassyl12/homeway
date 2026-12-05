import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

// Под нагрузкой (сборка APK, эмулятор) первая отрисовка бывает дольше 1 с — ждём до 3 с.
configure({ asyncUtilTimeout: 3000 })
