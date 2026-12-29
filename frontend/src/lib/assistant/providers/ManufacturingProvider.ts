import { AssistantGuidance, IAssistantProvider, AssistantAction, AssistantBlocker } from '@/components/shared/assistant/AssistantTypes';
import { buildManufacturingProgress } from '../definitions/ManufacturingWorkflow';

interface ManufacturingConditions {
  availability: 'ready' | 'shortage' | 'unknown';
  blockers: AssistantBlocker[];
}

interface ManufacturingOrder {
  id: string;
  status: string;
  wo_number?: string;
  work_order_number?: string;
  produced_quantity?: number | string;
  hold_reason?: string | null;
  sales_order_id?: string | null;
  job_cards?: { status: string }[];
  materials?: {
    required_quantity: number | string;
    allocated_quantity?: number | string;
    available_quantity?: number | string;
    shortage_quantity?: number | string | null;
  }[];
}

export class ManufacturingProvider implements IAssistantProvider<ManufacturingOrder> {
  canHandle(entity: unknown): boolean {
    return !!entity && typeof entity === 'object' && (!('type' in entity) || entity.type !== 'qc_batch') && 'id' in entity &&
      ('wo_number' in entity || 'work_order_number' in entity) && 'produced_quantity' in entity;
  }

  private evaluateConditions(workOrder: ManufacturingOrder): ManufacturingConditions {
    const blockers: AssistantBlocker[] = [];
    const materials = workOrder.materials || [];
    const materialChecks = materials.map(material => {
      if (material.shortage_quantity != null) return Number(material.shortage_quantity) <= 0;
      const remaining = Number(material.required_quantity) - Number(material.allocated_quantity ?? 0);
      if (remaining <= 0) return true;
      return material.available_quantity != null ? Number(material.available_quantity) >= remaining : null;
    });
    const availability = materialChecks.includes(false) ? 'shortage'
      : materialChecks.length > 0 && materialChecks.every(check => check === true) ? 'ready' : 'unknown';

    if ((workOrder.status === 'RELEASED' || workOrder.status === 'MATERIAL_PENDING') && availability === 'shortage') {
      blockers.push({
        type: 'Material Shortage',
        reason: 'Insufficient stock to fulfill all BOM requirements.',
        severity: 'high'
      });
    }

    if (workOrder.status === 'PRODUCTION_HOLD') {
      blockers.push({
        type: 'Production Hold',
        reason: workOrder.hold_reason || 'Production has been manually paused.',
        severity: 'critical'
      });
    }

    if (workOrder.status === 'REWORK') {
      blockers.push({
        type: 'Quality Reject',
        reason: 'Failed QC inspection. Rework is required.',
        severity: 'high'
      });
    }

    return {
      availability,
      blockers
    };
  }

  getGuidance(workOrder: ManufacturingOrder): AssistantGuidance | null {
    if (!workOrder) return null;

    const orderNumber = workOrder.wo_number || workOrder.work_order_number || '';
    const conditions = this.evaluateConditions(workOrder);
    let guidance: Partial<AssistantGuidance> | null = null;

    switch (workOrder.status) {
      case 'PLANNED':
        guidance = {
          currentStage: 'Planning',
          completedStages: [],
          recommendedAction: `Release Work Order ${orderNumber}`,
          reason: `Work Order ${orderNumber} is planned. Release it to request materials from the warehouse.`,
          priority: 'high',
          progress: buildManufacturingProgress('planning', []),
          actionId: AssistantAction.RELEASE_WO,
          pulseActionId: 'release',
          route: { module: 'Manufacturing', destination: 'WorkOrderDetail', id: workOrder.id }
        };
        break;

      case 'RELEASED':
        guidance = {
          currentStage: 'Materials',
          completedStages: ['planning'],
          recommendedAction: `Review the material request for ${orderNumber}`,
          reason: 'The work order has been released. Review the warehouse material request before allocation.',
          priority: 'medium',
          progress: buildManufacturingProgress('materials', ['planning']),
          actionId: AssistantAction.REVIEW_BLOCKERS,
          route: { module: 'Manufacturing', destination: 'WorkOrderDetail', id: workOrder.id },
        };
        break;
      case 'MATERIAL_PENDING':
        if (conditions.availability !== 'shortage') {
          guidance = {
            currentStage: 'Materials Ready',
            completedStages: ['planning'],
            recommendedAction: `Allocate Materials for ${orderNumber}`,
            reason: conditions.availability === 'ready'
              ? 'The work order has no reported material shortages. Allocate the required stock.'
              : 'Review material availability on the work order, then allocate the stock when it is ready.',
            priority: 'high',
            progress: buildManufacturingProgress('materials', ['planning']),
            actionId: AssistantAction.ALLOCATE_MATERIALS,
            pulseActionId: 'allocate_materials',
            route: { module: 'Manufacturing', destination: 'WorkOrderDetail', id: workOrder.id }
          };
        } else {
          guidance = {
            currentStage: 'Materials Ready',
            completedStages: ['planning'],
            recommendedAction: `Review Shortage for ${orderNumber}`,
            reason: `Materials for ${orderNumber} cannot be allocated due to insufficient inventory.`,
            priority: 'medium',
            progress: buildManufacturingProgress('materials', ['planning']),
            actionId: AssistantAction.REVIEW_MATERIAL_SHORTAGE,
            route: { module: 'Manufacturing', destination: 'WorkOrderDetail', id: workOrder.id }
          };
        }
        break;

      case 'MATERIAL_RESERVED':
        guidance = {
          currentStage: 'Materials Reserved',
          completedStages: ['planning'],
          recommendedAction: `Issue reserved materials for ${orderNumber}`,
          reason: 'Use the issue controls in the work order’s Materials table before starting production.',
          priority: 'high',
          progress: buildManufacturingProgress('materials', ['planning']),
          actionId: AssistantAction.ISSUE_MATERIALS,
          route: { module: 'Manufacturing', destination: 'WorkOrderDetail', id: workOrder.id },
        };
        break;
      case 'MATERIAL_ISSUED':
        guidance = {
          currentStage: 'Materials Ready',
          completedStages: ['planning'],
          recommendedAction: workOrder.job_cards?.length
            ? `Start the first job card for ${orderNumber}`
            : `Start Production on ${orderNumber}`,
          reason: workOrder.job_cards?.length
            ? 'Materials have been issued. Start the next operation from the Job Cards tab.'
            : 'Materials have been issued. Use Start Production to begin manufacturing.',
          priority: 'high',
          progress: buildManufacturingProgress('materials', ['planning']),
          actionId: AssistantAction.START_PRODUCTION,
          pulseActionId: workOrder.job_cards?.length ? undefined : 'start',
          route: { module: 'Manufacturing', destination: 'WorkOrderDetail', id: workOrder.id }
        };
        break;

      case 'IN_PRODUCTION':
      case 'IN_PROGRESS': {
        const pendingOperations = workOrder.job_cards?.some(card => card.status !== 'DONE');
        const canSubmitQc = !pendingOperations && Number(workOrder.produced_quantity) > 0;
        guidance = {
          currentStage: 'Production',
          completedStages: ['planning', 'materials'],
          recommendedAction: pendingOperations ? `Continue job cards for ${orderNumber}`
            : canSubmitQc ? `Submit ${orderNumber} for QC` : `Record production output for ${orderNumber}`,
          reason: pendingOperations ? 'Record output and complete the remaining operations before submitting for QC.'
            : canSubmitQc ? 'Output has been recorded and the required job cards are complete.'
            : 'Enter the quantity produced before submitting for QC.',
          priority: 'medium',
          progress: buildManufacturingProgress('production', ['planning', 'materials']),
          actionId: AssistantAction.COMPLETE_PRODUCTION,
          pulseActionId: canSubmitQc ? 'submit_qc' : undefined,
          route: { module: 'Manufacturing', destination: 'WorkOrderDetail', id: workOrder.id }
        };
        break;
      }

      case 'PRODUCTION_HOLD':
      case 'REWORK':
        guidance = {
          currentStage: 'Production',
          completedStages: ['planning', 'materials'],
          recommendedAction: workOrder.status === 'REWORK'
            ? `Start Rework Production on ${orderNumber}`
            : `Resume Production on ${orderNumber}`,
          reason: workOrder.status === 'REWORK'
            ? 'Review the failed inspection and use Start Rework Production when ready.'
            : 'Review the hold reason and resume production after resolving the blocker.',
          priority: 'high',
          progress: buildManufacturingProgress('production', ['planning', 'materials']),
          actionId: AssistantAction.RESUME_PRODUCTION,
          pulseActionId: workOrder.status === 'REWORK' ? 'start_rework' : 'resume',
          route: { module: 'Manufacturing', destination: 'WorkOrderDetail', id: workOrder.id }
        };
        break;

      case 'QC_REJECTED':
        guidance = {
          currentStage: 'Quality',
          completedStages: ['planning', 'materials', 'production'],
          recommendedAction: `Review the quality rejection for ${orderNumber}`,
          reason: 'Use the inspection findings to decide whether to send the batch to rework or scrap it.',
          priority: 'high',
          progress: buildManufacturingProgress('quality', ['planning', 'materials', 'production']),
          actionId: AssistantAction.REVIEW_BLOCKERS,
          route: { module: 'Manufacturing', destination: 'WorkOrderDetail', id: workOrder.id },
        };
        break;

      case 'QC_PENDING':
        guidance = {
          currentStage: 'Quality',
          completedStages: ['planning', 'materials', 'production'],
          recommendedAction: `Go to QC for ${orderNumber}`,
          reason: `Production is finished for ${orderNumber}. Awaiting quality inspection before goods can be received.`,
          priority: 'medium',
          progress: buildManufacturingProgress('quality', ['planning', 'materials', 'production']),
          actionId: AssistantAction.GO_TO_QUALITY,
          route: { module: 'Quality', destination: 'Dashboard', id: workOrder.id }
        };
        break;

      case 'QC_APPROVED':
        guidance = {
          currentStage: 'Quality',
          completedStages: ['planning', 'materials', 'production'],
          recommendedAction: `Receive FG for ${orderNumber}`,
          reason: `Quality has been approved for ${orderNumber}. Receive the items into the warehouse.`,
          priority: 'high',
          progress: buildManufacturingProgress('quality', ['planning', 'materials', 'production']),
          actionId: AssistantAction.RECEIVE_FG,
          pulseActionId: 'receive_fg',
          route: { module: 'Manufacturing', destination: 'WorkOrderDetail', id: workOrder.id }
        };
        break;

      case 'FG_RECEIVED':
        guidance = {
          currentStage: 'Finished Goods Received',
          completedStages: ['planning', 'materials', 'production', 'quality'],
          recommendedAction: workOrder.sales_order_id
            ? `Review Sales Order for ${orderNumber}`
            : `Complete Work Order ${orderNumber}`,
          reason: workOrder.sales_order_id
            ? 'Finished goods were received. Open the linked sales order to complete the ready products and check dispatch readiness.'
            : 'Finished goods were received. Complete the work order.',
          priority: 'medium',
          progress: buildManufacturingProgress('completed', ['planning', 'materials', 'production', 'quality']),
          ...(workOrder.sales_order_id
            ? {
                actionId: AssistantAction.REVIEW_SALES_ORDER,
                route: { module: 'Sales', destination: 'SalesOrderDetail', id: workOrder.sales_order_id }
              }
            : {
                actionId: AssistantAction.COMPLETE_WO,
                pulseActionId: 'complete',
                route: { module: 'Manufacturing', destination: 'WorkOrderDetail', id: workOrder.id }
              })
        };
        break;

      case 'COMPLETED':
      case 'CLOSED':
        guidance = {
          currentStage: 'Completed',
          completedStages: ['planning', 'materials', 'production', 'quality', 'finished_goods'],
          recommendedAction: 'Review the work order history',
          reason: workOrder.status === 'CLOSED' ? 'This work order is closed.' : 'This work order is complete.',
          priority: 'info',
          progress: buildManufacturingProgress('completed', ['planning', 'materials', 'production', 'quality', 'finished_goods']),
          actionId: AssistantAction.GO_BACK
        };
        break;

      case 'CANCELLED':
      case 'REJECTED':
        guidance = {
          currentStage: 'Closed/Cancelled',
          completedStages: [],
          recommendedAction: 'Go Back',
          reason: 'This order has been cancelled or permanently rejected.',
          priority: 'info',
          progress: buildManufacturingProgress('planning', []),
          actionId: AssistantAction.GO_BACK
        };
        break;
    }

    if (guidance) {
      guidance.warnings = []; // Initialize to empty
      if (conditions.blockers.length > 0) {
        guidance.blockers = conditions.blockers;
        // Also map critical blockers to legacy warnings array for compatibility
        guidance.warnings = conditions.blockers.map(b => `${b.type}: ${b.reason}`);
      }
      guidance.confidence = 1.0;
    }

    return guidance as AssistantGuidance;
  }
}
