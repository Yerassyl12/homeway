import { ArchiveScreen } from '../../features/archive/ArchiveScreen'
import { myArchive } from '../../features/archive/api'

export default function DriverArchiveScreen() {
  return <ArchiveScreen load={myArchive} forVenue={false} />
}
