import { t } from '../strings'

export function Pager({
  total,
  offset,
  pageSize,
  onOffset,
}: {
  total: number
  offset: number
  pageSize: number
  onOffset: (offset: number) => void
}) {
  return (
    <footer className="pager">
      <span className="muted">{t.users.total(total)}</span>
      <button
        type="button"
        className="btn btn-small"
        disabled={offset === 0}
        onClick={() => onOffset(Math.max(0, offset - pageSize))}
      >
        {t.users.prev}
      </button>
      <button
        type="button"
        className="btn btn-small"
        disabled={offset + pageSize >= total}
        onClick={() => onOffset(offset + pageSize)}
      >
        {t.users.next}
      </button>
    </footer>
  )
}
