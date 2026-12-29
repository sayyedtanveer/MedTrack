/**
 * Prompt Enhancement Service
 * Improves vague/incomplete user prompts by adding context and suggestions
 */

export interface EnhancedPrompt {
  original: string
  enhanced: string
  suggestions: string[]
  needsClarification: boolean
  confidence: "high" | "medium" | "low"
}

/**
 * Common vague prompt patterns and their clarifications
 */
const vaguePatterns = [
  // Single word queries
  { pattern: /^(status|stock|inventory|report|orders?)$/i, type: "too_vague" },
  
  // Incomplete questions
  { pattern: /^(show|tell|check|find)\s*$/i, type: "incomplete_action" },
  { pattern: /^(what|where|how|when)\s*$/i, type: "incomplete_question" },
  
  // Hindi/Hinglish vague
  { pattern: /^(dikhao|batao|check karo|dekho)\s*$/i, type: "incomplete_hindi" },
  { pattern: /^(kya|kahan|kaise|kab)\s*$/i, type: "incomplete_hindi_question" },
]

/**
 * Context-aware suggestions based on user's location in the app
 */
export function getContextualSuggestions(
  pathname: string,
  currentWorkOrder?: string,
  bomContext?: { bomId?: string; productId?: string }
): string[] {
  const suggestions: string[] = []

  // Work order context
  if (pathname.includes('/work-orders') || currentWorkOrder) {
    suggestions.push(
      `"Show work order ${currentWorkOrder || 'WO-XXX'} status"`,
      '"List pending work orders"',
      '"Work order production progress"'
    )
  }

  // BOM context
  if (pathname.includes('/bom') || bomContext?.bomId || bomContext?.productId) {
    suggestions.push(
      '"Show BOM details"',
      '"List BOM components"',
      '"Compare BOM versions"'
    )
  }

  // Inventory context
  if (pathname.includes('/inventory')) {
    suggestions.push(
      '"Check stock levels"',
      '"Show low stock materials"',
      '"Material availability"'
    )
  }

  // Sales context
  if (pathname.includes('/sales')) {
    suggestions.push(
      '"Show pending sales orders"',
      '"Search order SO-XXX"',
      '"Customer order status"'
    )
  }

  // Procurement context
  if (pathname.includes('/procurement')) {
    suggestions.push(
      '"Show pending purchase orders"',
      '"Create new PO"',
      '"Supplier invoice status"'
    )
  }

  // Generic suggestions if no specific context
  if (suggestions.length === 0) {
    suggestions.push(
      '"Search for [record number]"',
      '"Show work order status"',
      '"Check inventory levels"',
      '"Create purchase order"'
    )
  }

  return suggestions
}

/**
 * Analyze and enhance vague prompts
 */
export function analyzePrompt(prompt: string): EnhancedPrompt {
  const trimmed = prompt.trim()
  
  // Empty prompt
  if (!trimmed) {
    return {
      original: prompt,
      enhanced: prompt,
      suggestions: [
        "Try asking about work orders, inventory, or sales",
        'Example: "Show me work order status"',
        'Or: "Stock levels dikhao"',
      ],
      needsClarification: true,
      confidence: "low",
    }
  }

  // Check for vague patterns
  const isVague = vaguePatterns.some(({ pattern }) => pattern.test(trimmed))
  
  if (!isVague && trimmed.length > 10) {
    // Looks like a complete prompt
    return {
      original: prompt,
      enhanced: prompt,
      suggestions: [],
      needsClarification: false,
      confidence: "high",
    }
  }

  // Handle specific vague cases
  if (isVague || trimmed.length < 5) {
    return {
      original: prompt,
      enhanced: prompt,
      suggestions: generateSuggestions(trimmed),
      needsClarification: true,
      confidence: "low",
    }
  }

  // Partial prompt - medium confidence
  if (trimmed.length < 15) {
    return {
      original: prompt,
      enhanced: prompt,
      suggestions: generateSuggestions(trimmed),
      needsClarification: true,
      confidence: "medium",
    }
  }

  // Reasonable prompt
  return {
    original: prompt,
    enhanced: prompt,
    suggestions: [],
    needsClarification: false,
    confidence: "high",
  }
}

/**
 * Generate helpful suggestions based on partial input
 */
function generateSuggestions(partial: string): string[] {
  const lower = partial.toLowerCase()

  // Work order related
  if (lower.includes("work") || lower.includes("wo") || lower.includes("production")) {
    return [
      '"Show work order WO-123 status"',
      '"List all pending work orders"',
      '"Work order production progress"',
      '"WO-XXX ka status dikhao"',
    ]
  }

  // Stock/Inventory related
  if (lower.includes("stock") || lower.includes("inventory") || lower.includes("material")) {
    return [
      '"Check stock levels for all materials"',
      '"Show low stock items"',
      '"Material MAT-001 availability"',
      '"Stock levels dikhao"',
    ]
  }

  // Sales related
  if (lower.includes("sales") || lower.includes("order") || lower.includes("so")) {
    return [
      '"Search sales order SO-123"',
      '"Show pending customer orders"',
      '"Sales order status check"',
      '"SO-XXX ka status batao"',
    ]
  }

  // BOM related
  if (lower.includes("bom") || lower.includes("component")) {
    return [
      '"Show BOM details for product"',
      '"List BOM components"',
      '"Compare BOM versions"',
      '"BOM details dikhao"',
    ]
  }

  // Purchase/Procurement
  if (lower.includes("purchase") || lower.includes("po") || lower.includes("procurement")) {
    return [
      '"Create new purchase order"',
      '"Show pending POs"',
      '"Purchase order PO-123 status"',
      '"Purchase order banaao"',
    ]
  }

  // Status queries
  if (lower.includes("status") || lower.includes("check")) {
    return [
      '"Check work order status"',
      '"Sales order status"',
      '"Material stock status"',
      '"Production status dikhao"',
    ]
  }

  // Hindi/Hinglish
  if (lower.includes("dikhao") || lower.includes("batao") || lower.includes("karo")) {
    return [
      '"Work order status dikhao"',
      '"Stock levels check karo"',
      '"BOM details batao"',
      '"Sales order list dikhao"',
    ]
  }

  // Generic fallback
  return [
    '"Show work order status"',
    '"Check inventory levels"',
    '"Search for SO-123"',
    '"Create purchase order"',
    '"BOM details dikhao"',
  ]
}

/**
 * Create a helpful prompt hint message
 */
export function createPromptHint(analysis: EnhancedPrompt, contextSuggestions: string[]): string {
  if (!analysis.needsClarification) {
    return ""
  }

  if (!analysis.original.trim()) {
    return "नमस्ते! Please tell me what you'd like to know. You can ask about work orders, inventory, sales, or BOMs."
  }

  if (analysis.confidence === "low") {
    const suggestions = [...new Set([...analysis.suggestions, ...contextSuggestions])].slice(0, 4)
    return `I understood "${analysis.original}", but need more details. Try:\n\n${suggestions.join("\n")}`
  }

  if (analysis.confidence === "medium") {
    const suggestions = contextSuggestions.slice(0, 3)
    return `Could you be more specific? For example:\n\n${suggestions.join("\n")}`
  }

  return ""
}
