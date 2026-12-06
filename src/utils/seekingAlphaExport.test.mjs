import test from 'node:test'
import assert from 'node:assert/strict'

import {
  SEEKING_ALPHA_TYPE_KEYS,
  buildSeekingAlphaQuery,
  formatSeekingAlphaNumber,
  seekingAlphaTypeOptions,
  subcategoryChoices,
} from './seekingAlphaExport.js'

test('no filters sends an empty query', () => {
  assert.equal(buildSeekingAlphaQuery(), '')
  assert.equal(buildSeekingAlphaQuery({ types: [...SEEKING_ALPHA_TYPE_KEYS] }), '')
})

test('category, sub-category and unticked types reach the query', () => {
  const query = new URLSearchParams(buildSeekingAlphaQuery({
    category: 10,
    subcategory: 100,
    types: SEEKING_ALPHA_TYPE_KEYS.filter(key => key !== 'mutual_fund'),
  }))
  assert.equal(query.get('category'), '10')
  assert.equal(query.get('subcategory'), '100')
  assert.equal(query.get('types'), 'stock,etf,cef,money_market,unknown')
})

test('uncategorized ignores a leftover sub-category', () => {
  const query = new URLSearchParams(buildSeekingAlphaQuery({ category: 'uncategorized', subcategory: 100 }))
  assert.equal(query.get('category'), 'uncategorized')
  assert.equal(query.has('subcategory'), false)
})

test('no ticked types is sent as none rather than all', () => {
  assert.equal(new URLSearchParams(buildSeekingAlphaQuery({ types: [] })).get('types'), 'none')
})

test('sub-category choices indent nested ones', () => {
  const categories = [
    { id: 10, name: 'Income', subcategories: [
      { id: 100, name: 'Covered calls', depth: 0 },
      { id: 101, name: 'Index', depth: 1 },
    ] },
  ]
  assert.deepEqual(subcategoryChoices(categories, '10').map(c => [c.id, c.label]), [
    [100, 'Covered calls'],
    [101, '  Index'],
  ])
  assert.deepEqual(subcategoryChoices(categories, ''), [])
})

test('numbers format with blank for a missing cost', () => {
  assert.equal(formatSeekingAlphaNumber(12.5, 6), '12.5')
  assert.equal(formatSeekingAlphaNumber(51.123456, 4), '51.1235')
  assert.equal(formatSeekingAlphaNumber(null, 4), '')
  assert.equal(formatSeekingAlphaNumber(0.00002, 4), '0.00002')
  assert.equal(formatSeekingAlphaNumber(0, 4), '0')
})

test('type options fall back to readable labels without counts', () => {
  const fallback = seekingAlphaTypeOptions(undefined)
  assert.deepEqual(fallback.map(t => t.label), [
    'Stocks', 'ETFs', 'Closed-end funds', 'Mutual funds', 'Money market funds', 'Unknown type',
  ])
  assert.ok(fallback.every(t => t.count === null))
  const server = [{ key: 'etf', label: 'ETFs', count: 3 }]
  assert.equal(seekingAlphaTypeOptions(server), server)
})
