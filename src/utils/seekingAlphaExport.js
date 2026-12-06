// Pure helpers behind the Export page's "Export for Seeking Alpha" card: the
// filter query string sent to /api/export/seeking-alpha(/csv) and the
// sub-category choices for the selected category. No React here, so
// node --test can cover it.

export const SEEKING_ALPHA_TYPE_KEYS = ['stock', 'etf', 'cef', 'mutual_fund', 'money_market', 'unknown']

// Shown before the server's list (with counts) arrives, or if it fails.
export const SEEKING_ALPHA_TYPE_LABELS = {
  stock: 'Stocks',
  etf: 'ETFs',
  cef: 'Closed-end funds',
  mutual_fund: 'Mutual funds',
  money_market: 'Money market funds',
  unknown: 'Unknown type',
}

export function seekingAlphaTypeOptions(serverTypes) {
  if (Array.isArray(serverTypes) && serverTypes.length) return serverTypes
  return SEEKING_ALPHA_TYPE_KEYS.map(key => ({ key, label: SEEKING_ALPHA_TYPE_LABELS[key], count: null }))
}

// category: '' (all), 'uncategorized' or a category id.
// subcategory: '' (all) or a sub-category id.
// types: the security type keys that are ticked. All ticked sends nothing, so
// a type the server adds later is not silently dropped.
export function buildSeekingAlphaQuery({ category = '', subcategory = '', types = SEEKING_ALPHA_TYPE_KEYS } = {}) {
  const params = new URLSearchParams()
  if (category !== '' && category != null) params.set('category', String(category))
  if (category !== 'uncategorized' && subcategory !== '' && subcategory != null) {
    params.set('subcategory', String(subcategory))
  }
  const ticked = SEEKING_ALPHA_TYPE_KEYS.filter(key => types.includes(key))
  if (ticked.length < SEEKING_ALPHA_TYPE_KEYS.length) {
    // Nothing ticked still has to reach the server as "no types", not "all".
    params.set('types', ticked.length ? ticked.join(',') : 'none')
  }
  return params.toString()
}

// The chosen category's sub-categories, nested ones indented under their
// parent, for a <select>. The server includes nested sub-categories when a
// parent is chosen.
export function subcategoryChoices(categories, categoryId) {
  const category = (categories || []).find(c => String(c.id) === String(categoryId))
  return (category?.subcategories || []).map(sub => ({
    id: sub.id,
    label: `${'  '.repeat(Math.max(0, Number(sub.depth) || 0))}${sub.name}`,
  }))
}

// Shares and cost per share as the preview shows them; null cost reads as
// blank, which is what the CSV holds for a holding with no recorded cost.
// Like the CSV, a positive amount too small for `places` decimals gets more,
// up to 10, instead of reading as 0.
export function formatSeekingAlphaNumber(value, places) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return ''
  const number = Number(value)
  let digits = places
  while (number > 0 && digits < 10 && Number(number.toFixed(digits)) === 0) digits += 1
  return number.toLocaleString('en-US', { maximumFractionDigits: digits })
}
