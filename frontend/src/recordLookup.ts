export function parseLookup(text: string) {
  const match = /^(?:(?:show|get|find|look up)(?: me)?\s+)?(?:(?:records|details|information) (?:for|of|about) )?(patient|study|accession|record)(?:\s+(?:id|number))?(?:\s*[:#]\s*|\s+)(.+)$/i.exec(text.trim())
  if (!match) return null
  const identifier = match[2].trim()
  if (/^id:?$/i.test(identifier) || /[?\r\n]/.test(identifier)) return null
  if (/\s/.test(identifier) && !text.includes(':')) return null
  return { kind: match[1].toLowerCase(), identifier }
}
