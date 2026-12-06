/** CSV mapping for historical files, including quoted names and embedded commas. */
export function parseHistoryManifest(text: string): Record<string, string>[] {
  const rows: string[][] = []
  let row: string[] = [], field = '', quoted = false
  const source = text.replace(/^\uFEFF/, '')
  for (let index = 0; index < source.length; index++) {
    const char = source[index]
    if (char === '"') {
      if (quoted && source[index + 1] === '"') { field += '"'; index++ }
      else quoted = !quoted
    } else if (!quoted && (char === ',' || char === '\n')) {
      row.push(field.replace(/\r$/, '').trim()); field = ''
      if (char === '\n') { rows.push(row); row = [] }
    } else field += char
  }
  if (quoted) throw new Error('CSV contains an unclosed quoted field')
  if (field || row.length) { row.push(field.replace(/\r$/, '').trim()); rows.push(row) }
  const headers = rows.shift()?.map(value => value.toLowerCase()) ?? []
  if (!headers.includes('filename')) throw new Error('CSV requires a filename column')
  const records = rows.filter(row => row.some(Boolean)).map(row => Object.fromEntries(headers.map((key, index) => [key, row[index] ?? ''])))
  const names = records.map(record => record.filename)
  if (new Set(names).size !== names.length) throw new Error('Each filename must appear once in the CSV')
  return records
}
