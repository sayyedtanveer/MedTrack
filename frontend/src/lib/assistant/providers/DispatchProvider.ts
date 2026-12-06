import { AssistantGuidance, IAssistantProvider, AssistantAction, AssistantPriority, WorkflowStage } from '@/components/shared/assistant/AssistantTypes';

export interface DispatchQueueItem {
  id: string;
  order_number: string;
  customer_name: string | null;
  grand_total: number;
  ready_at: string | null;
  due_date?: string;
}

export class DispatchProvider implements IAssistantProvider<DispatchQueueItem> {
  canHandle(entity: unknown): boolean {
    return typeof entity === 'object' && entity !== null && 'type' in entity && entity.type === 'dispatch_order';
  }

  getGuidance(order: DispatchQueueItem): AssistantGuidance | null {
    if (!order) return null;

    let priority: AssistantPriority = 'medium';
    const warnings: string[] = [];
    
    // Evaluate aging / due date
    if (order.due_date) {
      const due = new Date(order.due_date);
      const now = new Date();
      if (due < now) {
        priority = 'high';
        warnings.push('This order is overdue for dispatch.');
      } else if (due.toDateString() === now.toDateString()) {
        priority = 'high';
      }
    }

    const progress: WorkflowStage[] = [
      { id: 'confirmed', label: 'Confirmed', status: 'completed' },
      { id: 'dispatch', label: 'Dispatch', status: 'current' },
      { id: 'delivered', label: 'Delivered', status: 'future' }
    ];

    return {
      currentStage: 'Dispatch',
      completedStages: ['confirmed'],
      recommendedAction: 'Dispatch Orders',
      reason: 'Order is ready for dispatch to the customer.',
      priority,
      warnings,
      progress,
      actionId: AssistantAction.DISPATCH_ORDERS,
      route: { module: 'Delivery', destination: 'DispatchQueue' },
      dueDate: order.due_date,
      roles: ['admin', 'manager', 'storekeeper']
    };
  }
}
