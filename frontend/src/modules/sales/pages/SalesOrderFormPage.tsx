/**
 * Sales Order Form Page
 * Create or edit a sales order
 */

import { useEffect, useState } from 'react';
import { useParams, useNavigate, useSearchParams } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { FormSkeleton } from '@/components/shared/LoadingSkeleton';
import { extractErrorMessage } from '@/services/api-client';
import { ordersApi, clientsApi } from '@/services/sales.service';
import { SalesOrder, SalesClient, OrderPriority } from '@/types/sales.types';
import {
  SalesOrderResourceSelector,
  type SalesOrderResourceSelection,
} from '@/modules/sales/components/SalesOrderResourceSelector';
import { ArrowLeft, Save } from 'lucide-react';

const PRIORITIES: OrderPriority[] = ['LOW', 'NORMAL', 'HIGH', 'URGENT'];

const PRIORITY_COLORS: Record<OrderPriority, string> = {
  LOW: 'text-slate-500',
  NORMAL: 'text-slate-700',
  HIGH: 'text-amber-600',
  URGENT: 'text-red-600',
};

export default function SalesOrderFormPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const [showAssistantPreview, setShowAssistantPreview] = useState(false);
  const isEditing = !!id;
  const assistantClientId = searchParams.get('assistant') === '1' ? searchParams.get('clientId') : null;
  const assistantClientCode = searchParams.get('clientCode');

  const [order, setOrder] = useState<Partial<SalesOrder>>({
    client_id: '',
    order_date: new Date().toLocaleDateString('sv-SE'),
    delivery_date: '',
    priority: 'NORMAL', // Default priority
    notes: '',
    lines: [],
  });
  const [clients, setClients] = useState<SalesClient[]>([]);
  const [resources, setResources] = useState<SalesOrderResourceSelection>({
    documents: [],
    dies: [],
    confirmed: false,
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        setError(null);
        const clientsResponse = await clientsApi.list(100);
        if (!active) return;
        let options = clientsResponse.items;
        if (!isEditing && assistantClientId && assistantClientCode) {
          let selected = options.find(client => client.id === assistantClientId && client.is_active);
          if (!selected) {
            const matches = await clientsApi.list(10, undefined, assistantClientCode, true);
            if (!active) return;
            selected = matches.items.find(client => client.id === assistantClientId);
            if (selected) options = [selected, ...options.filter(client => client.id !== assistantClientId)];
          }
          setOrder(current => ({ ...current, client_id: selected?.id ?? '' }));
          if (!selected) setError('The selected customer is unavailable. Choose a customer from the list.');
        }
        setClients(options);

        if (isEditing && id) {
          const orderData = await ordersApi.get(id);
          if (!active) return;
          setOrder(orderData);
          const docs = (orderData.documents ?? []).map((doc) => ({
            id: doc.revision_id,
            title: doc.title,
            document_number: doc.document_number,
            category: doc.category,
            revision: doc.revision_code,
            file_name: doc.file_name,
            content_type: doc.content_type,
            status: doc.status,
            reference: doc.reference,
            source: 'Design Library',
            created_at: doc.created_at,
            download_url: doc.download_url,
          }));
          const dies = (orderData.dies ?? []).map((die) => ({
            id: die.die_id,
            code: die.specification.code,
            description: die.specification.description,
            id1: die.specification.id1,
            id2: die.specification.id2,
            length: die.specification.length,
            raw_model: die.specification.raw_model,
            price: die.specification.price,
            glass_size: die.specification.glass_size,
            is_active: true,
            has_image: die.has_image,
            image_type: die.image_type,
            created_at: die.created_at,
          }));
          setResources({
            documents: docs,
            dies,
            confirmed: docs.length > 0,
          });
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : 'Failed to load data');
      } finally {
        if (active) setLoading(false);
      }
    };

    void load();
    return () => { active = false; };
  }, [assistantClientCode, assistantClientId, isEditing, id]);

  const handleSave = async () => {
    if (!order.client_id) {
      setError('Please select a client');
      return;
    }
    if (!order.order_date || !order.delivery_date) {
      setError('Please select a delivery date');
      return;
    }
    if (!isEditing && order.delivery_date.slice(0, 10) < order.order_date.slice(0, 10)) {
      setError('Delivery date cannot be before the order date');
      return;
    }
    if (resources.documents.length > 0 && !resources.confirmed) {
      setError('Please confirm permission to use the selected Docs & Design before saving');
      return;
    }

    setError(null);
    setSaving(true);
    try {
      if (isEditing && id) {
        await ordersApi.updateResources(id, {
          document_revision_ids: resources.documents.map((doc) => doc.id),
          die_ids: resources.dies.map((die) => die.id),
          document_permission_confirmed: resources.confirmed,
        });
        navigate(`/sales/orders/${id}`);
      } else {
        const created = await ordersApi.create({
          client_id: order.client_id,
          delivery_date: order.delivery_date || '',
          priority: order.priority || 'NORMAL',
          notes: order.notes || '',
          document_revision_ids: resources.documents.map((doc) => doc.id),
          die_ids: resources.dies.map((die) => die.id),
          document_permission_confirmed: resources.confirmed,
        });
        navigate(created?.id ? `/sales/orders/${created.id}` : '/sales/orders');
      }
    } catch (err: any) {
      const msg = err?.isAxiosError
        ? extractErrorMessage(err)
        : err instanceof Error
          ? err.message
          : 'Failed to save order';
      setError(msg);
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="p-8">
        <FormSkeleton />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center gap-4">
        <Button variant="ghost" size="sm" onClick={() => navigate('/sales/orders')}>
          <ArrowLeft className="h-4 w-4" />
        </Button>
        <div>
          <h1 className="text-3xl font-bold text-gray-900">
            {isEditing ? 'Edit Order' : 'Create New Order'}
          </h1>
          <p className="text-gray-600">{isEditing ? 'Update order details' : 'Add a new sales order'}</p>
        </div>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded">
          {error}
        </div>
      )}

      {/* Order Form */}
      <Card>
        <CardHeader>
          <CardTitle>Order Details</CardTitle>
        </CardHeader>
        <CardContent className="space-y-6">
          {/* Client Selection */}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">Client *</label>
            <Select 
              value={order.client_id || 'select'} 
              onValueChange={(v) => setOrder({...order, client_id: v === 'select' ? '' : v})}
            >
              <SelectTrigger>
                <SelectValue placeholder="Select a client" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="select" disabled>Select a client</SelectItem>
                {clients && clients.map((client) => (
                  <SelectItem key={client.id} value={client.id}>
                    {client.name} ({client.code})
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {/* Dates */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">Order Date</label>
              <Input
                aria-label="Order Date"
                value={order.order_date?.slice(0, 10) || ''}
                readOnly
                className="bg-gray-100"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">Delivery Date *</label>
              <Input
                type="date"
                aria-label="Delivery Date"
                required
                min={order.order_date?.slice(0, 10)}
                value={order.delivery_date?.split('T')[0] || ''}
                onChange={(e) => setOrder({...order, delivery_date: e.target.value})}
              />
            </div>
          </div>

          {/* Priority Selection */}
          {!isEditing && (
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                Order Priority
                <span className="ml-2 text-xs text-gray-500 font-normal">
                  (Auto-created work orders will inherit this priority)
                </span>
              </label>
              <div className="grid gap-2 sm:grid-cols-4">
                {PRIORITIES.map((priority) => (
                  <button
                    type="button"
                    key={priority}
                    onClick={() => setOrder({...order, priority})}
                    className={`rounded-lg border px-3 py-2 text-sm font-medium transition-colors ${
                      order.priority === priority
                        ? 'border-blue-600 bg-blue-600 text-white shadow-sm'
                        : 'border-gray-300 bg-white text-gray-700 hover:bg-gray-50'
                    }`}
                  >
                    <span className={order.priority === priority ? '' : PRIORITY_COLORS[priority]}>
                      {priority}
                    </span>
                  </button>
                ))}
              </div>
              <p className="mt-2 text-xs text-gray-500">
                <strong>URGENT:</strong> Rush orders, critical deadlines • 
                <strong className="ml-2">HIGH:</strong> Important customers • 
                <strong className="ml-2">NORMAL:</strong> Standard orders • 
                <strong className="ml-2">LOW:</strong> Flexible deadlines
              </p>
            </div>
          )}

          {/* Notes */}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">Notes</label>
            <Textarea
              placeholder="Additional order notes..."
              value={order.notes || ''}
              onChange={(e) => setOrder({...order, notes: e.target.value})}
              rows={4}
            />
          </div>
        </CardContent>
      </Card>

      {/* Docs & Design and Dies Selection */}
      <SalesOrderResourceSelector
        value={resources}
        onChange={setResources}
        disabled={saving || (isEditing && order.status !== 'DRAFT')}
      />

      {searchParams.get('assistant') === '1' && !isEditing && showAssistantPreview && (
        <section className="space-y-2 rounded-lg border bg-card p-4 text-sm" aria-label="Sales order preview">
          <h2 className="font-semibold">Sales order preview</h2>
          <p>Customer {clients.find(client => client.id === order.client_id)?.name}</p>
          <p>Order date {order.order_date}</p>
          <p>Delivery date {order.delivery_date}</p>
          <p>Priority {order.priority}</p>
          <p>Documents {resources.documents.length} · Dies {resources.dies.length}</p>
        </section>
      )}

      {/* Action Buttons */}
      <div className="flex gap-3 justify-end">
        <Button variant="outline" onClick={() => navigate('/sales/orders')}>
          Cancel
        </Button>
        <Button onClick={searchParams.get('assistant') === '1' && !isEditing && !showAssistantPreview
          ? () => setShowAssistantPreview(true) : handleSave} disabled={saving || !order.client_id || !order.delivery_date ||
          (!isEditing && order.delivery_date < (order.order_date ?? '')) ||
          (resources.documents.length > 0 && !resources.confirmed)} className="bg-blue-600 hover:bg-blue-700">
          <Save className="mr-2 h-4 w-4" />
          {saving ? 'Saving...' : searchParams.get('assistant') === '1' && !isEditing
            ? showAssistantPreview ? 'Confirm and create draft' : 'Review order' : 'Save Order'}
        </Button>
      </div>
    </div>
  );
}
