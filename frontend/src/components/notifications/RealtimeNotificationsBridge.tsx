import { useCallback, useEffect, useRef } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from '@/hooks/use-toast'
import { useWebSocketNotifications, type WebSocketNotification } from '@/hooks/useWebSocketNotifications'

export const REALTIME_EVENT_NAME = 'erp:realtime'

export function RealtimeNotificationsBridge() {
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

  useWebSocketNotifications({
    onNotification: handleNotification,
  })

  return null
}
