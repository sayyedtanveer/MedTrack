import { createContext, useCallback, useContext, useEffect, useRef, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from '@/hooks/use-toast'
import { useWebSocketNotifications, type WebSocketNotification } from '@/hooks/useWebSocketNotifications'

export const REALTIME_EVENT_NAME = 'erp:realtime'

const RealtimeConnectionContext = createContext(false)

export const useRealtimeConnection = () => useContext(RealtimeConnectionContext)

// Persisted notifications may originate in another worker or without a push.
// Maintain a slower reconciliation poll while connected.
export const notificationPollingInterval = (connected: boolean): number =>
  connected ? 120_000 : 30_000

export function RealtimeNotificationsBridge({ children }: { children?: ReactNode }) {
  const queryClient = useQueryClient()
  const refreshTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => () => {
    if (refreshTimer.current !== null) clearTimeout(refreshTimer.current)
    refreshTimer.current = null
  }, [])

  const handleNotification = useCallback((notification: WebSocketNotification) => {
    window.dispatchEvent(new CustomEvent(REALTIME_EVENT_NAME, { detail: notification }))
    // Several ERP events may be emitted by one transaction. Coalesce their
    // global query refresh into one pass while keeping individual notifications.
    if (refreshTimer.current === null) {
      refreshTimer.current = setTimeout(() => {
        refreshTimer.current = null
        void queryClient.invalidateQueries()
      }, 200)
    }

    toast({
      title: notification.title,
      description: notification.message,
    })
  }, [queryClient])

  const { isConnected } = useWebSocketNotifications({
    onNotification: handleNotification,
  })

  useEffect(() => {
    if (isConnected) {
      void queryClient.invalidateQueries({ queryKey: ['notifications'] })
      void queryClient.invalidateQueries({ queryKey: ['client-notifications'] })
    }
  }, [isConnected, queryClient])

  return (
    <RealtimeConnectionContext.Provider value={isConnected}>
      {children}
    </RealtimeConnectionContext.Provider>
  )
}
