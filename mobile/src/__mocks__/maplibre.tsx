// В тестах нет нативной карты: заглушки с теми же именами.
import type { ReactNode } from 'react'

const Box = ({ children }: { children?: ReactNode }) => <>{children}</>
export const Map = Box
export const Camera = () => null
export const Marker = Box
export type LngLat = [number, number]
