/**
 * Advanced Query Parser - Handles lakhs of prompts
 * Expandable pattern system with fuzzy matching
 */

import { parseQuery as basicParse, ParsedQuery } from "./intelligentQueryParser"

/**
 * Advanced parsing with fuzzy matching and synonym expansion
 */
export class AdvancedQueryParser {
  private synonyms: Map<string, string[]>
  private expandedPatterns: Map<string, RegExp[]>

  constructor() {
    this.synonyms = this.initSynonyms()
    this.expandedPatterns = this.initExpandedPatterns()
  }

  /**
   * Comprehensive synonym dictionary (expandable to lakhs of terms)
   */
  private initSynonyms(): Map<string, string[]> {
    return new Map([
      // BOMs
      ["bom", ["bill of material", "bill of materials", "product structure", "bom list", "recipe", "formula"]],
      
      // Work Orders
      ["work_order", [
        "wo", "work order", "production order", "manufacturing order", 
        "job order", "job card", "production job", "kaam ka order",
        "production ticket", "shop order"
      ]],
      
      // Sales
      ["sales_order", [
        "so", "sales order", "customer order", "client order", 
        "bikri ka order", "order", "purchase request"
      ]],
      
      // Purchase
      ["purchase_order", [
        "po", "purchase order", "procurement order", "khareed order",
        "supplier order", "vendor order", "buying order"
      ]],
      
      // Materials
      ["material", [
        "item", "product", "samaan", "maal", "component", 
        "part", "raw material", "rm", "finished good", "fg",
        "semi finished", "sf", "material item"
      ]],
      
      // Stock/Inventory
      ["stock", [
        "inventory", "quantity", "qty", "available", "on hand",
        "in stock", "stock level", "inventory level", "balance"
      ]],
      
      // Status terms
      ["status", [
        "state", "condition", "situation", "sthiti", "haalat",
        "progress", "stage", "phase"
      ]],
      
      // Count terms
      ["count", [
        "total", "kitne", "how many", "number", "sankhya",
        "quantity", "sum", "aggregate"
      ]],
      
      // List terms
      ["list", [
        "show", "display", "dikhao", "batao", "get", "fetch",
        "retrieve", "find all", "saare", "sab"
      ]],
      
      // Create terms
      ["create", [
        "add", "new", "banao", "banaao", "insert", "make",
        "generate", "naaya"
      ]],
      
      // Update terms
      ["update", [
        "edit", "modify", "change", "badlo", "revise", "alter"
      ]],
      
      // Delete terms
      ["delete", [
        "remove", "hatao", "cancel", "drop", "discard"
      ]],
      
      // Quality
      ["quality", [
        "qc", "inspection", "check", "quality control",
        "quality assurance", "qa", "test"
      ]],
      
      // Delivery
      ["delivery", [
        "dispatch", "shipment", "bhejo", "deliver", "transport"
      ]],
      
      // Finance
      ["invoice", [
        "bill", "payment", "billa", "receipt", "voucher"
      ]],
    ])
  }

  /**
   * Expanded patterns for comprehensive matching
   */
  private initExpandedPatterns(): Map<string, RegExp[]> {
    return new Map([
      // Comparative queries
      ["compare", [
        /compare\s+(\w+)\s+(and|with|vs)\s+(\w+)/i,
        /(\w+)\s+aur\s+(\w+)\s+me\s+comparison/i,
        /difference\s+between\s+(\w+)\s+and\s+(\w+)/i,
      ]],
      
      // Date range queries
      ["date_range", [
        /(\w+)\s+(from|since|after)\s+(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})/i,
        /last\s+(\d+)\s+(day|week|month|year)s?\s+(\w+)/i,
        /(\w+)\s+pichle\s+(\d+)\s+(din|mahine|saal)/i,
      ]],
      
      // Conditional queries
      ["conditional", [
        /(\w+)\s+where\s+(\w+)\s+(is|=|>|<|>=|<=)\s+(\w+)/i,
        /(\w+)\s+jahan\s+(\w+)\s+(hai|ho|he)/i,
        /(\w+)\s+with\s+(\w+)\s+(greater|less|equal)\s+than\s+(\w+)/i,
      ]],
      
      // Aggregation queries
      ["aggregate", [
        /(sum|average|min|max|avg)\s+of\s+(\w+)/i,
        /(\w+)\s+ka\s+(total|sum|average|min|max)/i,
        /calculate\s+(\w+)\s+for\s+(\w+)/i,
      ]],
      
      // Trend queries
      ["trend", [
        /trend\s+of\s+(\w+)/i,
        /(\w+)\s+over\s+time/i,
        /(\w+)\s+ka\s+graph/i,
        /(\w+)\s+history/i,
      ]],
      
      // Export queries
      ["export", [
        /export\s+(\w+)\s+to\s+(excel|pdf|csv)/i,
        /download\s+(\w+)\s+(data|report)/i,
        /(\w+)\s+ko\s+excel\s+me\s+download/i,
      ]],
      
      // Alert/Notification queries
      ["alert", [
        /alert\s+me\s+when\s+(\w+)/i,
        /notify\s+for\s+(\w+)/i,
        /(\w+)\s+ka\s+alert\s+lagao/i,
      ]],
    ])
  }

  /**
   * Parse with synonym expansion and fuzzy matching
   */
  parse(query: string): ParsedQuery {
    // Step 1: Expand synonyms
    const expanded = this.expandSynonyms(query)
    
    // Step 2: Try advanced patterns
    const advancedResult = this.tryAdvancedPatterns(expanded)
    if (advancedResult) {
      return advancedResult
    }
    
    // Step 3: Fallback to basic parser
    return basicParse(expanded)
  }

  /**
   * Expand synonyms in query
   */
  private expandSynonyms(query: string): string {
    let expanded = query.toLowerCase()
    
    // Replace each synonym with canonical form
    this.synonyms.forEach((synonymList, canonical) => {
      for (const synonym of synonymList) {
        // Create regex with word boundaries
        const regex = new RegExp(`\\b${synonym.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'gi')
        expanded = expanded.replace(regex, canonical)
      }
    })
    
    return expanded
  }

  /**
   * Try advanced pattern matching
   */
  private tryAdvancedPatterns(query: string): ParsedQuery | null {
    for (const [intent, patterns] of this.expandedPatterns) {
      for (const pattern of patterns) {
        const match = query.match(pattern)
        if (match) {
          return {
            intent,
            entities: this.extractEntities(match),
            confidence: 0.85,
            suggestedQuery: query,
          }
        }
      }
    }
    return null
  }

  /**
   * Extract entities from regex match
   */
  private extractEntities(match: RegExpMatchArray): Record<string, string> {
    const entities: Record<string, string> = {}
    if (match[1]) entities.entity1 = match[1]
    if (match[2]) entities.entity2 = match[2]
    if (match[3]) entities.entity3 = match[3]
    if (match[4]) entities.entity4 = match[4]
    return entities
  }
}

/**
 * Singleton instance
 */
export const advancedParser = new AdvancedQueryParser()

/**
 * Parse query with advanced intelligence
 */
export function parseAdvanced(query: string): ParsedQuery {
  return advancedParser.parse(query)
}
