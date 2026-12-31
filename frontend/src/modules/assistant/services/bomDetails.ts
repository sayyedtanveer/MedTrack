import { bomService } from "@/services/bom.service"
import { productService } from "@/services/product.service"
import workOrderService from "@/services/work-order.service"
import type { BOM, BOMTreeNode } from "@/types/bom.types"
import type { SearchResult } from "../types/assistantTypes"

const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i
const quantity = new Intl.NumberFormat(undefined, { maximumFractionDigits: 6 })
const decimal = new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 6 })

export interface BomPageContext {
  bomId?: string
  productId?: string
  workOrderId?: string
}

interface Product {
  id: string
  name: string
  code: string
  variant: boolean
}

interface BomAnswer {
  text: string
  details?: { label: string; lines: string[] }[]
  results?: SearchResult[]
  reference?: string
  awaitingQuery?: boolean
}

export function bomPageContext(pathname: string, workOrderId?: string): BomPageContext {
  const match = /^\/(bom|products)\/([^/]+)\/?$/.exec(pathname)
  if (!match || !uuid.test(match[2])) return { workOrderId }
  return match[1] === "bom" ? { bomId: match[2] } : { productId: match[2] }
}

function bomResult(bom: BOM): SearchResult {
  return {
    id: bom.id,
    href: `/bom/${bom.id}`,
    label: `Open BOM ${bom.version}`,
    detail: bom.is_active ? "Active" : "Inactive",
  }
}

async function productMatches(reference: string): Promise<Product[]> {
  const [templates, variants] = await Promise.all([
    bomService.getTemplates({ query: reference, page_size: 8 }),
    productService.searchVariants({ search: reference, is_active: true, page_size: 8 }),
  ])
  const candidates = [
    ...templates.items.map(item => ({ id: item.id, name: item.name, code: item.code, variant: false })),
    ...variants.items.map(item => ({ id: item.id, name: item.name, code: item.code, variant: true })),
  ]
  const key = reference.toLowerCase()
  const exactCodes = candidates.filter(item => item.code.toLowerCase() === key)
  if (exactCodes.length) return exactCodes
  const exactNames = candidates.filter(item => item.name.toLowerCase() === key)
  return exactNames.length ? exactNames : candidates
}

function versionKey(version: string): string {
  return version.toLowerCase().replace(/^v(?=\d)/, "")
}

async function productBom(
  product: Product, versions: boolean, version?: string | null,
): Promise<{ bom: BOM; product: Product } | { answer: BomAnswer }> {
  const target = `${product.name} (${product.code})`
  let page = 1
  const first = await bomService.getBOMsForProduct(product.id, !product.variant, { page })
  if (!first.total) {
    if (!product.variant) {
      const variants = await productService.getVariants(product.id, { is_active: true, page_size: 8 })
      if (variants.total === 1 && variants.items[0]) {
        return productBom({ ...variants.items[0], variant: true }, versions, version)
      }
      if (variants.items.length) {
        return {
          answer: {
            text: [`${target} has multiple variants. Enter a variant code to check its BOM.`,
              ...variants.items.map(variant => `• ${variant.code} · ${variant.name}`),
            ].join("\n"),
            awaitingQuery: true,
          },
        }
      }
    }
    return { answer: { text: `No BOM is recorded for ${target}.` } }
  }
  const reference = product.code
  const source = product.variant && first.items.some(item => item.template_id) ? " · Inherited from product template" : ""
  if (versions) {
    const results = first.items.map(bomResult)
    const pages = Math.ceil(first.total / first.page_size)
    for (let nextPage = 2; nextPage <= pages; nextPage++) {
      const next = await bomService.getBOMsForProduct(product.id, !product.variant, { page: nextPage })
      results.push(...next.items.map(bomResult))
    }
    return {
      answer: {
        text: `${target} · ${first.total} BOM version${first.total === 1 ? "" : "s"}${source}.`,
        results,
        reference,
      },
    }
  }
  const matches = (bom: BOM): boolean => version
    ? bom.version.toLowerCase() === version.toLowerCase() || versionKey(bom.version) === versionKey(version)
    : bom.is_active
  let current = first
  let found = current.items.filter(matches)
  while (!found.length && page * current.page_size < current.total && current.items.length) {
    current = await bomService.getBOMsForProduct(product.id, !product.variant, { page: ++page })
    found = current.items.filter(matches)
  }
  if (found.length === 1) return { bom: found[0], product }
  const reason = found.length ? "More than one version matched." : version
    ? `BOM version ${version} was not found.` : "There is no active BOM."
  return { answer: {
    text: `${target}. ${reason} Choose a version or ask for all BOM versions.`,
    results: first.items.slice(0, 12).map(bomResult), reference,
  } }
}

function componentRows(nodes: BOMTreeNode[], currency: string, depth = 0): string[] {
  return nodes.flatMap(node => {
    const amount = `${quantity.format(node.quantity)}${node.unit ? ` ${node.unit}` : ""}`
    const scrap = Number(node.scrap_percentage) > 0 ? ` (includes ${node.scrap_percentage}% scrap)` : ""
    const contribution = node.cost == null ? "" : ` · ${decimal.format(node.cost)}${currency} contribution`
    const unitCost = node.unit_cost == null ? "" : ` · ${decimal.format(node.unit_cost)}${currency}/${node.unit || "unit"}`
    const component = `${node.code ? `${node.code} · ` : ""}${node.name}`
    return [
      `${"  ".repeat(depth)}• ${component} · ${amount}${scrap}${unitCost}${contribution}`,
      ...componentRows(node.children ?? [], currency, depth + 1),
    ]
  })
}

async function describeBom(bom: BOM, requestedProduct?: Product): Promise<BomAnswer> {
  const owner = bom.variant_id ? productService.getVariant : productService.getTemplate
  const ownerId = bom.variant_id ?? bom.template_id
  const [tree, costing, product] = await Promise.allSettled([
    bomService.getBOMTree(bom.id), bomService.getBOMCost(bom.id),
    requestedProduct ?? (ownerId ? owner(ownerId) : undefined),
  ])
  const item = tree.status === "fulfilled" ? tree.value : undefined
  const cost = costing.status === "fulfilled" ? costing.value : undefined
  const name = product.status === "fulfilled" && product.value
    ? `${product.value.name} (${product.value.code}) · ` : ""
  const inherited = requestedProduct?.variant && bom.template_id ? " · Product template BOM" : ""
  const lines = [`${name}BOM ${bom.version} · ${bom.is_active ? "Active" : "Inactive"}${inherited}`]
  const details: NonNullable<BomAnswer["details"]> = []
  if (bom.valid_from) lines.push(`Effective from ${bom.valid_from.slice(0, 10)}${bom.valid_to ? ` to ${bom.valid_to.slice(0, 10)}` : ""}.`)
  if (cost && cost.is_complete !== false && cost.total_cost != null) {
    const currency = cost.currency_code || cost.currency_symbol || ""
    const money = (value: number): string => `${decimal.format(value)} ${currency}`.trim()
    lines.push(
      `Standard cost per unit: ${money(cost.total_cost)}`,
      `Materials: ${money(cost.material_cost)}`,
      `Operations: ${money(cost.operation_cost)}`,
      `Making: ${money(cost.making_cost ?? 0)}`,
    )
  } else if (cost) {
    lines.push("Standard cost is incomplete.")
    const issues = (cost.missing_costs ?? []).map(issue =>
      `• ${issue.code || issue.name}${issue.message ? ` · ${issue.message}` : ""}`,
    )
    lines.push(...issues.slice(0, 4))
    if (issues.length > 4) details.push({ label: `Show ${issues.length - 4} more costing issues`, lines: issues.slice(4) })
  } else {
    lines.push("Standard costing could not be loaded. Open the BOM to retry.")
  }
  if (item) {
    const currency = cost?.currency_code || item.currency_code
    const components = componentRows(item.children ?? [], currency ? ` ${currency}` : "")
    lines.push(components.length ? "Components and available cost contributions" : "No components are listed.")
    lines.push(...components.slice(0, 8))
    if (components.length > 8) {
      details.push({ label: `Show ${components.length - 8} more components`, lines: components.slice(8) })
    }
    if (item.has_more) lines.push("Open the BOM for the full component tree.")
  } else {
    lines.push("Components could not be loaded. Open the BOM to retry.")
  }
  return { text: lines.join("\n"), details, results: [bomResult(bom)], reference: bom.id }
}

export async function bomDetails(
  reference: string, context: BomPageContext, versions: boolean, version?: string | null,
): Promise<BomAnswer> {
  const query = reference.trim()
  let bomId = uuid.test(query) ? query : !query ? context.bomId : undefined
  if (!bomId && !query && context.workOrderId) {
    bomId = (await workOrderService.get(context.workOrderId)).data.bom_id
  }
  let product: Product | undefined
  if (bomId) {
    const bom = await bomService.getBOM(bomId)
    if (!versions && (!version || versionKey(bom.version) === versionKey(version))) return describeBom(bom)
    if (bom.variant_id) product = { ...await productService.getVariant(bom.variant_id), variant: true }
    else if (bom.template_id) product = { ...await bomService.getTemplate(bom.template_id), variant: false }
  } else if (!query && context.productId) {
    product = { ...await bomService.getTemplate(context.productId), variant: false }
  } else if (query) {
    const matches = await productMatches(query)
    if (matches.length === 1) product = matches[0]
    else if (matches.length > 1) {
      return {
        text: ["Which product or variant did you mean? Enter the exact code.",
          ...matches.map(item => `• ${item.code} · ${item.name} (${item.variant ? "variant" : "product template"})`),
        ].join("\n"),
        awaitingQuery: true,
      }
    } else {
      return { text: "No matching product or variant. Try its exact name or code, or open its BOM.", awaitingQuery: true }
    }
  }
  if (!product) {
    return {
      text: "Enter a product or variant name or code, or open a BOM to check its versions, materials and costing.",
      awaitingQuery: true,
    }
  }
  const selected = await productBom(product, versions, version)
  return "bom" in selected ? describeBom(selected.bom, selected.product) : selected.answer
}
