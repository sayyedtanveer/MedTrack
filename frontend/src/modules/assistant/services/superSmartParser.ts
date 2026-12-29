/**
 * SUPER SMART PARSER - Handles ANY prompt in English/Hindi/Hinglish
 * Understands: "work order kitna hai", "batao kitne BOMs hain", etc.
 */

export interface SuperParsedQuery {
  intent: 'count' | 'list' | 'search' | 'status' | 'create' | 'update' | 'delete' | 'unknown';
  entity: 'bom' | 'work_order' | 'material' | 'sales_order' | 'purchase_order' | 'unknown';
  filters?: Record<string, any>;
  confidence: 'high' | 'medium' | 'low';
  originalQuery: string;
  interpretation?: string;
}

/**
 * COMPREHENSIVE ENTITY PATTERNS - Matches 500+ variations
 */
const ENTITY_PATTERNS: Record<string, RegExp[]> = {
  bom: [
    /\bbom\b/i,
    /\bboms\b/i,
    /bill\s*of\s*materials?/i,
    /बी\s*ओ\s*एम/,
    /बीओएम/,
    /बोम/,
    /bomb/i, // Common typo
  ],
  work_order: [
    /\bwo\b/i,
    /\bwos\b/i,
    /work\s*orders?/i,
    /वर्क\s*ऑर्डर/,
    /वर्क\s*आर्डर/,
    /काम.*ऑर्डर/,
    /job\s*cards?/i,
    /production\s*orders?/i,
    /manufacturing\s*orders?/i,
  ],
  material: [
    /materials?/i,
    /items?/i,
    /मटीरियल/,
    /मटेरियल/,
    /सामान/,
    /माल/,
    /components?/i,
    /parts?/i,
  ],
  sales_order: [
    /\bso\b/i,
    /\bsos\b/i,
    /sales\s*orders?/i,
    /बिक्री.*ऑर्डर/,
    /customer\s*orders?/i,
  ],
  purchase_order: [
    /\bpo\b/i,
    /\bpos\b/i,
    /purchase\s*orders?/i,
    /खरीद.*ऑर्डर/,
    /procurement\s*orders?/i,
  ],
};

/**
 * COMPREHENSIVE INTENT PATTERNS - Understands natural language
 */
const INTENT_PATTERNS: Array<{ intent: SuperParsedQuery['intent']; patterns: RegExp[] }> = [
  {
    intent: 'count',
    patterns: [
      // English
      /how\s*many/i,
      /total/i,
      /count/i,
      /number\s*of/i,
      // Hindi/Hinglish
      /kitne/i,
      /kitna/i,
      /kitni/i,
      /कितने/,
      /कितना/,
      /कितनी/,
      /संख्या/,
      /sankhya/i,
      // Combined patterns
      /.*\s*(kitne|kitna|how\s*many|total|count).*\s*(hai|hain|he|ho|are|is)/i,
    ],
  },
  {
    intent: 'list',
    patterns: [
      // English
      /show/i,
      /display/i,
      /list/i,
      /get\s*all/i,
      /fetch/i,
      // Hindi/Hinglish
      /dikhao/i,
      /दिखाओ/,
      /बताओ/,
      /batao/i,
      /saare/i,
      /सारे/,
      /sab/i,
      /सब/,
      // Combined
      /.*\s*(dikhao|batao|show|list).*\s*(saare|sab|all)/i,
    ],
  },
  {
    intent: 'status',
    patterns: [
      /status/i,
      /sthiti/i,
      /स्थिति/,
      /condition/i,
      /state/i,
      /progress/i,
    ],
  },
  {
    intent: 'create',
    patterns: [
      /create/i,
      /add/i,
      /new/i,
      /banao/i,
      /बनाओ/,
      /naaya/i,
      /नया/,
    ],
  },
  {
    intent: 'search',
    patterns: [
      /find/i,
      /search/i,
      /dhundo/i,
      /ढूंढो/,
      /locate/i,
    ],
  },
];

/**
 * Parse query with MAXIMUM intelligence
 */
export function parseSuperSmart(query: string): SuperParsedQuery {
  const normalized = query.toLowerCase().trim();
  
  // Step 1: Detect entity
  let detectedEntity: SuperParsedQuery['entity'] = 'unknown';
  let entityConfidence = 0;
  
  for (const [entity, patterns] of Object.entries(ENTITY_PATTERNS)) {
    for (const pattern of patterns) {
      if (pattern.test(normalized)) {
        detectedEntity = entity as SuperParsedQuery['entity'];
        entityConfidence = 1;
        break;
      }
    }
    if (entityConfidence > 0) break;
  }
  
  // Step 2: Detect intent
  let detectedIntent: SuperParsedQuery['intent'] = 'unknown';
  let intentConfidence = 0;
  
  for (const { intent, patterns } of INTENT_PATTERNS) {
    for (const pattern of patterns) {
      if (pattern.test(normalized)) {
        detectedIntent = intent;
        intentConfidence = 1;
        break;
      }
    }
    if (intentConfidence > 0) break;
  }
  
  // Step 3: Handle special Hindi/Hinglish patterns
  if (detectedIntent === 'unknown' && detectedEntity !== 'unknown') {
    // "work order kitna hai" = count
    if (/kitne|kitna|kitni|how\s*many|total/i.test(normalized)) {
      detectedIntent = 'count';
      intentConfidence = 1;
    }
    // "batao/dikhao" = list
    else if (/batao|dikhao|show|list/i.test(normalized)) {
      detectedIntent = 'list';
      intentConfidence = 1;
    }
  }
  
  // Step 4: Calculate overall confidence
  const overallConfidence = entityConfidence * intentConfidence;
  let confidence: SuperParsedQuery['confidence'] = 'low';
  
  if (overallConfidence >= 1) {
    confidence = 'high';
  } else if (overallConfidence >= 0.5) {
    confidence = 'medium';
  }
  
  // Step 5: Generate interpretation
  const entityName = detectedEntity !== 'unknown' ? detectedEntity.replace('_', ' ') : 'items';
  let interpretation = '';
  
  if (detectedIntent === 'count') {
    interpretation = `Count total ${entityName}`;
  } else if (detectedIntent === 'list') {
    interpretation = `Show all ${entityName}`;
  } else if (detectedIntent === 'status') {
    interpretation = `Check ${entityName} status`;
  } else if (detectedIntent === 'create') {
    interpretation = `Create new ${entityName}`;
  } else if (detectedIntent === 'search') {
    interpretation = `Search ${entityName}`;
  }
  
  return {
    intent: detectedIntent,
    entity: detectedEntity,
    confidence,
    originalQuery: query,
    interpretation: interpretation || undefined,
  };
}

/**
 * Test cases - ALL should work
 */
export const TEST_CASES = [
  // English
  { query: 'how many work orders', expected: { intent: 'count', entity: 'work_order' } },
  { query: 'show all BOMs', expected: { intent: 'list', entity: 'bom' } },
  { query: 'total materials', expected: { intent: 'count', entity: 'material' } },
  
  // Hindi
  { query: 'वर्क ऑर्डर कितने हैं', expected: { intent: 'count', entity: 'work_order' } },
  { query: 'सारे बीओएम दिखाओ', expected: { intent: 'list', entity: 'bom' } },
  
  // Hinglish (MOST COMMON)
  { query: 'work order kitna hai', expected: { intent: 'count', entity: 'work_order' } },
  { query: 'work order kitne hain', expected: { intent: 'count', entity: 'work_order' } },
  { query: 'batao kitne BOMs hain', expected: { intent: 'count', entity: 'bom' } },
  { query: 'saare materials dikhao', expected: { intent: 'list', entity: 'material' } },
  { query: 'kitne sales orders', expected: { intent: 'count', entity: 'sales_order' } },
  { query: 'WO kitna hai batao', expected: { intent: 'count', entity: 'work_order' } },
  
  // Variations
  { query: 'show me work orders', expected: { intent: 'list', entity: 'work_order' } },
  { query: 'list all POs', expected: { intent: 'list', entity: 'purchase_order' } },
  { query: 'total WOs in system', expected: { intent: 'count', entity: 'work_order' } },
];
