import { ShipDeliveryButton } from "@/modules/delivery/components/ShipDeliveryButton"
import { useState, useCallback } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Link } from 'react-router-dom';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { StatusBadge } from '@/components/shared';
import { toast } from '@/hooks/use-toast';
import { deliveryService, type Delivery } from '@/services/delivery.service';
import type { SalesOrder } from '@/types/sales.types';
import {
  Package,
  AlertCircle,
  CheckCircle2,
} from 'lucide-react';
import { cn } from '@/lib/utils';

// ─── Types ──────────────────────────────────────────────────────────────────

interface DispatchPanelProps {
  order: SalesOrder;
  /** Called when order status changes (e.g. after Mark as Delivered) */
  onOrderUpdate?: () => void;
}

// ─── Delivery status color map ───────────────────────────────────────────────

const DELIVERY_STATUS_COLORS: Record<string, string> = {
  DRAFT: 'border-gray-200 bg-gray-50 text-gray-700',
  PACKING: 'border-amber-200 bg-amber-50 text-amber-700',
  SHIPPED: 'border-blue-200 bg-blue-50 text-blue-700',
  DELIVERED: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  CANCELLED: 'border-red-200 bg-red-50 text-red-700',
};

// ─── API hooks ───────────────────────────────────────────────────────────────

function useDeliveries(salesOrderId: string) {
  return useQuery<Delivery[]>({
    queryKey: ['deliveries', salesOrderId],
    queryFn: () => deliveryService.list({ sales_order_id: salesOrderId }),
    enabled: Boolean(salesOrderId),
    staleTime: 15_000,
  });
}

function useDeliverDelivery(salesOrderId: string, onOrderUpdate?: () => void) {
  const queryClient = useQueryClient();
  return useMutation<Delivery, Error, string>({
    mutationFn: (deliveryId) => deliveryService.deliver(deliveryId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['deliveries', salesOrderId] });
      onOrderUpdate?.();
    },
  });
}

// ─── DeliveryRow ─────────────────────────────────────────────────────────────

interface DeliveryRowProps {
  delivery: Delivery;
  onDeliver: (id: string) => void;
  deliverLoading: boolean;
}

function DeliveryRow({ delivery, onDeliver, deliverLoading }: DeliveryRowProps) {
  const status = delivery.status.toUpperCase();

  return (
    <div className="flex flex-col sm:flex-row sm:items-center gap-3 p-3 border rounded-lg bg-white hover:bg-gray-50 transition-colors">
      {/* Delivery info */}
      <div className="flex-1 min-w-0 space-y-1">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="font-semibold text-sm text-gray-900">{delivery.delivery_number}</span>
          <StatusBadge status={status} colorMap={DELIVERY_STATUS_COLORS} />
        </div>
        <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-gray-500">
          {delivery.carrier && (
            <span>
              <span className="font-medium text-gray-600">Carrier:</span> {delivery.carrier}
            </span>
          )}
          {delivery.tracking_number && (
            <span>
              <span className="font-medium text-gray-600">Tracking:</span> {delivery.tracking_number}
            </span>
          )}
          {delivery.shipped_at && (
            <span>
              <span className="font-medium text-gray-600">Shipped:</span>{' '}
              {new Date(delivery.shipped_at).toLocaleDateString()}
            </span>
          )}
          {delivery.delivered_at && (
            <span>
              <span className="font-medium text-gray-600">Delivered:</span>{' '}
              {new Date(delivery.delivered_at).toLocaleDateString()}
            </span>
          )}
        </div>
        {delivery.lines.length > 0 && (
          <p className="text-xs text-gray-400">
            {delivery.lines.length} line{delivery.lines.length !== 1 ? 's' : ''} &bull; Total qty:{' '}
            {delivery.lines.reduce((sum, l) => sum + l.quantity, 0)}
          </p>
        )}
      </div>

      {/* Action buttons — Req 1.5 */}
      <div className="shrink-0">
        {(status === 'DRAFT' || status === 'PACKING') && (
          <ShipDeliveryButton delivery={delivery} />
        )}
        {status === 'SHIPPED' && (
          // Req 1.8: "Mark as Delivered" for SHIPPED
          <Button
            size="sm"
            disabled={deliverLoading}
            onClick={() => onDeliver(delivery.id)}
            className="bg-emerald-600 hover:bg-emerald-700"
          >
            <CheckCircle2 className="mr-2 h-4 w-4" />
            {deliverLoading ? 'Completing…' : 'Mark as Delivered'}
          </Button>
        )}
        {/* DELIVERED: no action buttons — Req 1.5 */}
      </div>
    </div>
  );
}

// ─── DispatchPanel (Main Export) ─────────────────────────────────────────────

export default function DispatchPanel({ order, onOrderUpdate }: DispatchPanelProps) {
  const [deliveringId, setDeliveringId] = useState<string | null>(null);

  const {
    data: deliveries = [],
    isLoading: deliveriesLoading,
    isError: deliveriesError,
    refetch: refetchDeliveries,
  } = useDeliveries(order.id);

  const deliverMutation = useDeliverDelivery(order.id, onOrderUpdate);

  const handleDeliver = useCallback(
    (deliveryId: string) => {
      setDeliveringId(deliveryId);
      deliverMutation.mutate(deliveryId, {
        onError: (err) => {
          // Req 1.7: toast error, retain button state
          toast({
            title: 'Could not mark as delivered',
            description: err.message,
            variant: 'destructive',
          });
        },
        onSettled: () => setDeliveringId(null),
      });
    },
    [deliverMutation]
  );

  return (
    <Card data-testid="dispatch-panel">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <Package className="h-5 w-5 text-teal-600" />
          Dispatch Panel
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-6">
        {/* Per-line dispatch tracking — Req 20.3 */}
        <DispatchLineTracking order={order} />

        <Button asChild>
          <Link to={`/sales/orders/${order.id}/delivery/new`}>Create Delivery Note</Link>
        </Button>

        {/* Delivery notes list — Req 1.4, 20.4 */}
        <div>
          <h4 className="text-sm font-semibold text-gray-700 mb-2">
            Delivery Notes
            {deliveries.length > 0 && (
              <span className="ml-2 text-xs font-normal text-gray-500">
                ({deliveries.length})
              </span>
            )}
          </h4>

          {deliveriesLoading && (
            <div className="space-y-2">
              {[1, 2].map((n) => (
                <div key={n} className="h-16 rounded-lg bg-gray-100 animate-pulse" />
              ))}
            </div>
          )}

          {deliveriesError && (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertDescription className="flex items-center gap-2">
                Could not load delivery notes.
                <button
                  type="button"
                  onClick={() => void refetchDeliveries()}
                  className="underline text-sm"
                >
                  Retry
                </button>
              </AlertDescription>
            </Alert>
          )}

          {!deliveriesLoading && !deliveriesError && deliveries.length === 0 && (
            <p className="text-sm text-gray-500 italic py-2">
              No delivery notes yet. Use "Create Delivery Note" above to initiate dispatch.
            </p>
          )}

          {!deliveriesLoading && !deliveriesError && deliveries.length > 0 && (
            <div className="space-y-2">
              {deliveries.map((delivery) => (
                <DeliveryRow
                  key={delivery.id}
                  delivery={delivery}
                  onDeliver={handleDeliver}
                  deliverLoading={deliveringId === delivery.id && deliverMutation.isPending}
                />
              ))}
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

// ─── DispatchLineTracking ────────────────────────────────────────────────────

/**
 * Displays per-line tracking: ordered, allocated, dispatched, remaining.
 * Requirement 20.3
 */
function DispatchLineTracking({ order }: { order: SalesOrder }) {
  if (order.lines.length === 0) return null;

  return (
    <div>
      <h4 className="text-sm font-semibold text-gray-700 mb-2">Line Dispatch Tracking</h4>
      <div className="overflow-x-auto">
        <table className="w-full text-xs border-collapse">
          <thead>
            <tr className="bg-gray-50 border-b text-gray-600">
              <th className="px-3 py-2 text-left font-medium">Product</th>
              <th className="px-3 py-2 text-right font-medium">Ordered</th>
              <th className="px-3 py-2 text-right font-medium">Allocated</th>
              <th className="px-3 py-2 text-right font-medium">Dispatched</th>
              <th className="px-3 py-2 text-right font-medium">Remaining</th>
            </tr>
          </thead>
          <tbody>
            {order.lines.map((line) => {
              const ordered = Number(line.quantity ?? 0);
              const allocated = Number(line.allocated_qty ?? 0);
              const dispatched = Number(line.shipped_qty ?? 0);
              const remaining = Math.max(0, allocated - dispatched);
              const isFullyDispatched = remaining === 0 && allocated > 0;

              return (
                <tr
                  key={line.id}
                  className={cn(
                    'border-b hover:bg-gray-50',
                    isFullyDispatched ? 'opacity-60' : ''
                  )}
                >
                  <td className="px-3 py-2">
                    <span className="font-medium text-gray-800">
                      {line.product_name || line.product_id}
                    </span>
                    {line.product_code && (
                      <span className="block text-gray-400">{line.product_code}</span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-right tabular-nums">{ordered}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{allocated}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{dispatched}</td>
                  <td
                    className={cn(
                      'px-3 py-2 text-right tabular-nums font-semibold',
                      remaining > 0 ? 'text-amber-600' : 'text-emerald-600'
                    )}
                  >
                    {remaining}
                    {isFullyDispatched && (
                      <CheckCircle2 className="inline ml-1 h-3 w-3 text-emerald-500" />
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
