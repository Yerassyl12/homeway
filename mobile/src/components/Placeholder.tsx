import { Hint, Screen, Title } from './ui'
import { t } from '../strings'

/** Заглушка вкладки: наполнение появится в следующих модулях. */
export function Placeholder({ title, text }: { title: string; text: string }) {
  return (
    <Screen>
      <Title>{title}</Title>
      <Hint>{text}</Hint>
      <Hint>{t.placeholder.soon}</Hint>
    </Screen>
  )
}
