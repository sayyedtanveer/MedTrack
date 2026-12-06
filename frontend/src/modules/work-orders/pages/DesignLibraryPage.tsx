import { PageHeader } from '@/components/layout/PageHeader'
import { usePermissions } from '@/hooks/usePermissions'
import { DesignLibraryPanel } from '../components/DesignLibraryPanel'
export default function DesignLibraryPage() {
  const { isAdmin } = usePermissions()
  if (!isAdmin()) return <p role="alert">Design Library is available to administrators only.</p>
  return <div className="space-y-6"><PageHeader title="Design Library" description="Store and find existing designs and documents, then link them to work orders." /><DesignLibraryPanel /></div>
}
