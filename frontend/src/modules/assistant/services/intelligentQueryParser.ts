/**
 * Intelligent Query Parser using Pattern Matching + Context
 * Alternative to paid LLM - uses smart patterns and business context
 */

export interface ParsedQuery {
  intent: string
  entities: Record<string, string>
  confidence: number
  suggestedQuery: string
  needsData?: string[]
}

/**
 * Manufacturing ERP intent patterns
 */
const intentPatterns = [
  // Count/Total queries
  {
    patterns: [
      /kitne\s+(\w+)\s+(hai|hain|he)/i,  // "kitne BOMs hai"
      /how\s+many\s+(\w+)/i,              // "how many BOMs"
      /total\s+(\w+)/i,                   // "total BOMs"
      /count\s+(\w+)/i,                   // "count BOMs"
      /(\w+)\s+ki\s+sankhya/i,            // "BOMs ki sankhya"
    ],
    intent: "count",
    extract: (match: RegExpMatchArray) => ({
      entity: match[1]?.toLowerCase() || "records",
    }),
  },

  // Status queries
  {
    patterns: [
      /(\w+[-\w]*)\s+(ka|ki|ke)\s+status/i,  // "WO-123 ka status"
      /status\s+of\s+([\w-]+)/i,              // "status of WO-123"
      /(\w+[-\w]*)\s+status\s+dikhao/i,      // "WO-123 status dikhao"
      /(pending|open|completed)\s+(\w+)/i,    // "pending work orders"
    ],
    intent: "status_check",
    extract: (match: RegExpMatchArray) => ({
      identifier: match[1]?.toUpperCase() || "",
      status: match[1]?.toLowerCase(),
    }),
  },

  // List queries
  {
    patterns: [
      /saare?\s+(\w+)\s+(dikhao|batao|list)/i,  // "saare BOMs dikhao"
      /show\s+all\s+(\w+)/i,                     // "show all BOMs"
      /list\s+(\w+)/i,                           // "list BOMs"
      /(\w+)\s+ki\s+list/i,                      // "BOMs ki list"
      /all\s+(\w+)/i,                            // "all BOMs"
    ],
    intent: "list",
    extract: (match: RegExpMatchArray) => ({
      entity: match[1]?.toLowerCase() || "records",
    }),
  },

  // Search queries
  {
    patterns: [
      /search\s+([\w-]+)/i,                      // "search SO-123"
      /find\s+([\w-]+)/i,                        // "find SO-123"
      /(\w{2,3}-\d+)/i,                          // "SO-123" or "WO-456"
      /([\w-]+)\s+dhundo/i,                      // "SO-123 dhundo"
    ],
    intent: "search",
    extract: (match: RegExpMatchArray) => ({
      identifier: match[1]?.toUpperCase() || match[0]?.toUpperCase(),
    }),
  },

  // Stock/Inventory queries
  {
    patterns: [
      /(stock|inventory)\s+(level|quantity|available)/i,  // "stock level"
      /(low|minimum)\s+stock/i,                           // "low stock"
      /([\w-]+)\s+(ka|ki)\s+(stock|inventory)/i,          // "MAT-001 ka stock"
      /available\s+(quantity|stock)/i,                    // "available stock"
    ],
    intent: "stock_check",
    extract: (match: RegExpMatchArray) => ({
      material: match[1]?.toUpperCase() || "",
      condition: match[1]?.toLowerCase(),
    }),
  },

  // Creation queries
  {
    patterns: [
      /create\s+(new\s+)?(\w+)/i,                // "create new PO"
      /new\s+(\w+)\s+bana/i,                     // "new PO bana"
      /(\w+)\s+banao/i,                          // "PO banao"
      /add\s+(new\s+)?(\w+)/i,                   // "add new material"
    ],
    intent: "create",
    extract: (match: RegExpMatchArray) => ({
      entity: match[2]?.toLowerCase() || match[1]?.toLowerCase(),
    }),
  },

  // Work order specific
  {
    patterns: [
      /work\s+order\s+([\w-]+)/i,                // "work order WO-123"
      /(wo|WO)-\d+/i,                            // "WO-123"
      /production\s+progress/i,                   // "production progress"
      /manufacturing\s+status/i,                  // "manufacturing status"
    ],
    intent: "work_order",
    extract: (match: RegExpMatchArray) => ({
      workOrder: match[1]?.toUpperCase() || match[0]?.toUpperCase(),
    }),
  },

  // BOM specific
  {
    patterns: [
      /bom\s+(detail|component|version)/i,       // "BOM details"
      /bill\s+of\s+material/i,                   // "bill of materials"
      /(component|material)\s+list/i,            // "component list"
      /product\s+structure/i,                    // "product structure"
    ],
    intent: "bom",
    extract: () => ({}),
  },
]

/**
 * Entity normalization - converts user terms to system entities
 */
const entityNormalization: Record<string, string> = {
  // BOMs
  bom: "bom",
  boms: "bom",
  "bill of materials": "bom",
  "product structure": "bom",

  // Work Orders
  "work order": "work_order",
  "work orders": "work_order",
  wo: "work_order",
  wos: "work_order",
  production: "work_order",

  // Sales Orders
  "sales order": "sales_order",
  "sales orders": "sales_order",
  so: "sales_order",
  sos: "sales_order",
  order: "sales_order",
  orders: "sales_order",

  // Purchase Orders
  "purchase order": "purchase_order",
  "purchase orders": "purchase_order",
  po: "purchase_order",
  pos: "purchase_order",

  // Materials
  material: "material",
  materials: "material",
  item: "material",
  items: "material",
  stock: "material",

  // Inventory
  inventory: "inventory",
  stock: "inventory",

  // General
  record: "record",
  records: "record",
}

/**
 * Parse user query intelligently
 */
export function parseQuery(query: string): ParsedQuery {
  const lowerQuery = query.toLowerCase()

  // Try each pattern
  for (const { patterns, intent, extract } of intentPatterns) {
    for (const pattern of patterns) {
      const match = query.match(pattern)
      if (match) {
        const entities = extract(match)
        const confidence = calculateConfidence(query, intent, entities)

        return {
          intent,
          entities,
          confidence,
          suggestedQuery: generateSuggestedQuery(intent, entities),
          needsData: determineNeededData(intent, entities),
        }
      }
    }
  }

  // No pattern matched - try semantic understanding
  return semanticParse(query)
}

/**
 * Calculate confidence score based on query completeness
 */
function calculateConfidence(
  query: string,
  intent: string,
  entities: Record<string, string>
): number {
  let confidence = 0.5

  // Length bonus
  if (query.length > 15) confidence += 0.2
  if (query.length > 30) confidence += 0.1

  // Entity extraction bonus
  const entityCount = Object.keys(entities).filter(k => entities[k]).length
  confidence += entityCount * 0.1

  // Specific identifier bonus (SO-123, WO-456 format)
  if (/\w{2,3}-\d+/i.test(query)) confidence += 0.2

  return Math.min(confidence, 1.0)
}

/**
 * Generate suggested complete query
 */
function generateSuggestedQuery(
  intent: string,
  entities: Record<string, string>
): string {
  const { entity, identifier, material, workOrder } = entities

  switch (intent) {
    case "count":
      const normalizedEntity = entityNormalization[entity || ""] || entity || "records"
      return `Show total count of ${normalizedEntity}`

    case "list":
      const listEntity = entityNormalization[entity || ""] || entity || "records"
      return `Show all ${listEntity}s in the system`

    case "search":
      return `Search for record ${identifier || "[RECORD-ID]"}`

    case "status_check":
      return `Show status of ${identifier || "[RECORD-ID]"}`

    case "stock_check":
      if (material) {
        return `Check stock level for material ${material}`
      }
      return "Show all stock levels"

    case "work_order":
      return `Show work order ${workOrder || "[WO-ID]"} details`

    case "bom":
      return "Show BOM details and components"

    case "create":
      const createEntity = entityNormalization[entity || ""] || entity || "record"
      return `Create new ${createEntity}`

    default:
      return query
  }
}

/**
 * Determine what data is needed to fulfill the query
 */
function determineNeededData(
  intent: string,
  entities: Record<string, string>
): string[] | undefined {
  const needs: string[] = []

  switch (intent) {
    case "count":
      if (!entities.entity) needs.push("entity_type")
      return needs.length ? needs : undefined

    case "search":
    case "status_check":
      if (!entities.identifier) needs.push("record_identifier")
      return needs.length ? needs : undefined

    case "stock_check":
      // Can work without specific material
      return undefined

    case "create":
      if (!entities.entity) needs.push("entity_type")
      return needs.length ? needs : undefined

    default:
      return undefined
  }
}

/**
 * Semantic parsing fallback - uses keywords and context
 */
function semanticParse(query: string): ParsedQuery {
  const keywords = extractKeywords(query)
  const entities: Record<string, string> = {}

  // Extract entity types
  for (const keyword of keywords) {
    const normalized = entityNormalization[keyword]
    if (normalized) {
      entities.type = normalized
      break
    }
  }

  // Extract identifiers (SO-123, WO-456 format)
  const idMatch = query.match(/(\w{2,3})-(\d+)/i)
  if (idMatch) {
    entities.identifier = idMatch[0].toUpperCase()
  }

  // Determine intent from keywords
  let intent = "unknown"
  if (keywords.some(k => ["kitne", "how many", "count", "total"].includes(k))) {
    intent = "count"
  } else if (keywords.some(k => ["status", "check", "show"].includes(k))) {
    intent = "status_check"
  } else if (keywords.some(k => ["list", "all", "saare", "dikhao"].includes(k))) {
    intent = "list"
  } else if (keywords.some(k => ["search", "find", "dhundo"].includes(k))) {
    intent = "search"
  }

  return {
    intent,
    entities,
    confidence: 0.3, // Low confidence for semantic parse
    suggestedQuery: `Looking for: ${entities.type || "information"} ${entities.identifier || ""}`,
    needsData: Object.keys(entities).length === 0 ? ["clarification"] : undefined,
  }
}

/**
 * Extract keywords from query
 */
function extractKeywords(query: string): string[] {
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter(word => word.length > 2)
}

/**
 * Convert parsed query to API command format
 */
export function toApiCommand(parsed: ParsedQuery): string {
  const { intent, entities } = parsed

  switch (intent) {
    case "count":
      return `show total ${entities.entity || "records"} count`

    case "list":
      return `list all ${entities.entity || "records"}`

    case "search":
      return `search ${entities.identifier || ""}`

    case "status_check":
      return `show ${entities.identifier || "record"} status`

    case "stock_check":
      return entities.material
        ? `check stock ${entities.material}`
        : "show stock levels"

    case "work_order":
      return `show work order ${entities.workOrder || ""}`

    case "bom":
      return "show bom details"

    case "create":
      return `create ${entities.entity || "record"}`

    default:
      return parsed.suggestedQuery
  }
}
