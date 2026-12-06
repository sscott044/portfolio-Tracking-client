import React, { useState, useEffect } from 'react'
import { API_BASE } from '../config'
import { useProfile, useProfileFetch } from '../context/ProfileContext'
import { useCurrency } from '../context/CurrencyContext'
import {
  SEEKING_ALPHA_TYPE_KEYS,
  buildSeekingAlphaQuery,
  formatSeekingAlphaNumber,
  seekingAlphaTypeOptions,
  subcategoryChoices,
} from '../utils/seekingAlphaExport'

export default function Export() {
  const pf = useProfileFetch()
  const { selection, isAggregate, currentProfileName, profileQueryString } = useProfile()
  const { displayCurrency, usdToCadRate, rateInfo } = useCurrency()
  const [exportCurrency, setExportCurrency] = useState(displayCurrency)
  const [loading, setLoading] = useState(null)   // null | 'excel' | 'csv'
  const [wlLoading, setWlLoading] = useState(null) // null | 'excel' | 'csv'
  const [combinedLoading, setCombinedLoading] = useState(false)
  const [hasData, setHasData] = useState(false)
  const [watchlistCount, setWatchlistCount] = useState(0)
  const [error, setError] = useState(null)
  const [success, setSuccess] = useState(null)
  // Categories belong to the selected account (or are combined for an
  // aggregate), so a pick is kept with the selection it was made on and
  // reads as "all" anywhere else. Deriving it, rather than clearing it in an
  // effect, keeps the old account's category out of the first preview
  // request after a switch.
  const [saPick, setSaPick] = useState({ selection: null, category: '', subcategory: '' })
  const saCategory = saPick.selection === selection ? saPick.category : ''
  const saSubcategory = saPick.selection === selection ? saPick.subcategory : ''
  const [saTypes, setSaTypes] = useState(SEEKING_ALPHA_TYPE_KEYS)
  const [saPreview, setSaPreview] = useState(null)
  const [saPreviewFor, setSaPreviewFor] = useState(null)
  const [saPreviewError, setSaPreviewError] = useState(null)
  const [saLoading, setSaLoading] = useState(false)
  const [saError, setSaError] = useState(null)
  const [saSuccess, setSaSuccess] = useState(null)
  const saQuery = buildSeekingAlphaQuery({ category: saCategory, subcategory: saSubcategory, types: saTypes })
  // The preview answers one selection and one set of filters; until the
  // answer for the current ones arrives, the download stays off so the file
  // never differs from what the table shows.
  const saPreviewKey = `${profileQueryString}|${saQuery}`
  const saPreviewCurrent = saPreview !== null && saPreviewFor === saPreviewKey

  useEffect(() => {
    pf('/api/data/stats')
      .then(r => r.json())
      .then(d => setHasData(d.holdings > 0))
      .catch(() => setHasData(false))
    pf('/api/watchlist/watching')
      .then(r => r.json())
      .then(d => setWatchlistCount((d.rows || []).length))
      .catch(() => setWatchlistCount(0))
  }, [pf, selection])

  useEffect(() => {
    let cancelled = false
    const key = saPreviewKey
    setSaPreviewError(null)
    setSaError(null)
    setSaSuccess(null)
    pf(`/api/export/seeking-alpha${saQuery ? `?${saQuery}` : ''}`)
      .then(async r => {
        const data = await r.json().catch(() => ({}))
        if (!r.ok) throw new Error(data.error || 'Could not load the Seeking Alpha preview')
        return data
      })
      .then(d => { if (!cancelled) { setSaPreview(d); setSaPreviewFor(key) } })
      .catch(e => { if (!cancelled) { setSaPreview(null); setSaPreviewFor(null); setSaPreviewError(e.message) } })
    return () => { cancelled = true }
  }, [pf, saQuery, saPreviewKey])

  const toggleSaType = (key) => {
    setSaTypes(current => current.includes(key) ? current.filter(k => k !== key) : [...current, key])
  }

  const handleSeekingAlphaExport = async () => {
    setSaLoading(true)
    setSaError(null)
    setSaSuccess(null)
    try {
      const url = `${API_BASE}/api/export/seeking-alpha/csv?${profileQueryString}${saQuery ? `&${saQuery}` : ''}`
      const res = await fetch(url)
      if (!res.ok) {
        const data = await res.json().catch(() => ({}))
        throw new Error(data.error || 'Export failed')
      }

      const disposition = res.headers.get('Content-Disposition') || ''
      const match = disposition.match(/filename=([^;]+)/)
      const filename = match ? match[1].trim() : 'seeking_alpha.csv'

      const blob = await res.blob()
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(link.href)

      setSaSuccess(`Seeking Alpha file exported as ${filename}`)
    } catch (e) {
      setSaError(e.message)
    } finally {
      setSaLoading(false)
    }
  }

  const saCategories = saPreview?.categories || []
  const saSubChoices = saCategory && saCategory !== 'uncategorized'
    ? subcategoryChoices(saCategories, saCategory)
    : []
  const saRows = saPreview?.rows || []
  const saOverLimit = Boolean(saPreview?.over_limit)
  const saExcluded = saPreview?.excluded || []

  const handleExport = async (format) => {
    setLoading(format)
    setError(null)
    setSuccess(null)

    const endpoint = format === 'csv'
      ? '/api/export/holdings/csv'
      : '/api/export/holdings'
    const fallbackName = format === 'csv'
      ? 'portfolio_export.csv'
      : 'portfolio_export.xlsx'

    try {
      const url = `${API_BASE}${endpoint}?${profileQueryString}&currency=${exportCurrency}`
      const res = await fetch(url)
      if (!res.ok) {
        const data = await res.json().catch(() => ({}))
        throw new Error(data.error || 'Export failed')
      }

      const disposition = res.headers.get('Content-Disposition') || ''
      const match = disposition.match(/filename=([^;]+)/)
      const filename = match ? match[1].trim() : fallbackName

      const blob = await res.blob()
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(link.href)

      setSuccess(`Exported successfully as ${filename}`)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(null)
    }
  }

  const handleWatchlistExport = async (format) => {
    setWlLoading(format)
    setError(null)
    setSuccess(null)

    const endpoint = format === 'csv'
      ? '/api/export/watchlist/csv'
      : '/api/export/watchlist'
    const fallbackName = format === 'csv'
      ? 'watchlist_export.csv'
      : 'watchlist_export.xlsx'

    try {
      const url = `${API_BASE}${endpoint}`
      const res = await fetch(url)
      if (!res.ok) {
        const data = await res.json().catch(() => ({}))
        throw new Error(data.error || 'Export failed')
      }

      const disposition = res.headers.get('Content-Disposition') || ''
      const match = disposition.match(/filename=([^;]+)/)
      const filename = match ? match[1].trim() : fallbackName

      const blob = await res.blob()
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(link.href)

      setSuccess(`Watchlist exported successfully as ${filename}`)
    } catch (e) {
      setError(e.message)
    } finally {
      setWlLoading(null)
    }
  }

  const handleCombinedExport = async () => {
    setCombinedLoading(true)
    setError(null)
    setSuccess(null)

    const fallbackName = 'portfolio_with_transactions.xlsx'

    try {
      const url = `${API_BASE}/api/export/holdings-transactions?${profileQueryString}&currency=${exportCurrency}`
      const res = await fetch(url)
      if (!res.ok) {
        const data = await res.json().catch(() => ({}))
        throw new Error(data.error || 'Export failed')
      }

      const disposition = res.headers.get('Content-Disposition') || ''
      const match = disposition.match(/filename=([^;]+)/)
      const filename = match ? match[1].trim() : fallbackName

      const blob = await res.blob()
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(link.href)

      setSuccess(`Holdings and transactions exported successfully as ${filename}`)
    } catch (e) {
      setError(e.message)
    } finally {
      setCombinedLoading(false)
    }
  }

  return (
    <div className="page">
      <h1>Export Portfolio Data</h1>
      <p style={{ color: 'var(--accent-bright)', marginBottom: '1rem', fontSize: '0.9rem' }}>
        Exporting from: <strong>{currentProfileName}</strong>
      </p>

      <div className="card" style={{ marginBottom: '1.5rem' }}>
        <h2>Export Currency</h2>
        <div className="theme-toggle" role="group" aria-label="Export currency">
          <button type="button" className={`theme-toggle-btn${exportCurrency === 'USD' ? ' active' : ''}`}
            onClick={() => setExportCurrency('USD')} aria-pressed={exportCurrency === 'USD'}>
            Source USD
          </button>
          <button type="button" className={`theme-toggle-btn${exportCurrency === 'CAD' ? ' active' : ''}`}
            onClick={() => setExportCurrency('CAD')} aria-pressed={exportCurrency === 'CAD'}>
            Display CAD
          </button>
        </div>
        {exportCurrency === 'USD' ? (
          <p style={{ color: 'var(--text-dim-2)', marginTop: '0.7rem', fontSize: '0.85rem' }}>
            Preserves source values and remains compatible with portfolio reimport.
          </p>
        ) : (
          <p style={{ color: 'var(--warning-money)', marginTop: '0.7rem', fontSize: '0.85rem' }}>
            Converts monetary fields at 1 USD = {usdToCadRate.toFixed(4)} CAD ({rateInfo.mode === 'manual' ? 'manual override' : 'cached live rate'}).
            CAD report exports include rate metadata and are not intended for reimport.
          </p>
        )}
      </div>

      <div className="card">
        <h2>Export Holdings</h2>
        <p style={{ color: 'var(--text-dim-2)', marginBottom: '1rem' }}>
          Download your portfolio data. Source USD exports use the upload-template format and can be reimported.
          Display CAD exports are presentation copies with converted monetary values and exchange-rate metadata.
        </p>

        {isAggregate && (
          <p style={{ color: 'var(--text-dim-2)', marginBottom: '1rem' }}>
            Aggregate mode: Excel export creates a separate sheet per portfolio.
            CSV combines all portfolios into one file.
            Reimport Excel with <strong>"Import all sheets as separate portfolios"</strong> checked.
          </p>
        )}

        {!hasData ? (
          <div className="alert alert-info">
            No holdings data to export. Import a portfolio first.
          </div>
        ) : (
          <div style={{ display: 'flex', gap: '1rem' }}>
            <button
              className="btn btn-primary"
              onClick={() => handleExport('excel')}
              disabled={loading}
            >
              {loading === 'excel' ? <><span className="spinner" /> Exporting...</> : 'Export to Excel'}
            </button>
            <button
              className="btn btn-secondary"
              onClick={() => handleExport('csv')}
              disabled={loading}
            >
              {loading === 'csv' ? <><span className="spinner" /> Exporting...</> : 'Export to CSV'}
            </button>
          </div>
        )}
      </div>

      <div className="card" style={{ marginTop: '1.5rem' }}>
        <h2>Export for Seeking Alpha</h2>
        <p style={{ color: 'var(--text-dim-2)', marginBottom: '1rem' }}>
          Download a CSV for Seeking Alpha&apos;s portfolio import (New Portfolio &rarr; Upload File):
          Symbol, Quantity, Cost per share and purchase Date (YYYY-MM-DD), up to 500 holdings per file.
          Cost follows the cost-basis setting in the header. The purchase date is when the current position
          was opened, from the holding or its buy and sell history.
          {isAggregate && ' A ticker held in several portfolios becomes one row: shares added up, cost per share weighted by cost, earliest purchase date.'}
        </p>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', marginBottom: '1rem' }}>
          <label style={{ display: 'flex', flexDirection: 'column', gap: '0.3rem', fontSize: '0.85rem' }}>
            Category
            <select
              value={saCategory}
              onChange={e => setSaPick({ selection, category: e.target.value, subcategory: '' })}
            >
              <option value="">All categories</option>
              {saCategories.map(c => (
                <option key={c.id} value={String(c.id)}>{c.name}</option>
              ))}
              <option value="uncategorized">Uncategorized</option>
            </select>
          </label>
          {saSubChoices.length > 0 && (
            <label style={{ display: 'flex', flexDirection: 'column', gap: '0.3rem', fontSize: '0.85rem' }}>
              Sub-category
              <select
                value={saSubcategory}
                onChange={e => setSaPick({ selection, category: saCategory, subcategory: e.target.value })}
              >
                <option value="">All sub-categories</option>
                {saSubChoices.map(s => (
                  <option key={s.id} value={String(s.id)}>{s.label}</option>
                ))}
              </select>
            </label>
          )}
        </div>

        <fieldset style={{ border: 'none', padding: 0, margin: '0 0 1rem' }}>
          <legend style={{ fontSize: '0.85rem', marginBottom: '0.4rem' }}>Security types</legend>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem 1.2rem' }}>
            {seekingAlphaTypeOptions(saPreview?.types).map(t => (
              <label key={t.key} style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.9rem' }}>
                <input
                  type="checkbox"
                  checked={saTypes.includes(t.key)}
                  onChange={() => toggleSaType(t.key)}
                />
                {t.label}{t.count !== null && <span style={{ color: 'var(--text-dim-2)' }}>{` (${t.count})`}</span>}
              </label>
            ))}
          </div>
        </fieldset>

        {saPreviewError && <div className="alert alert-error">{saPreviewError}</div>}

        {saPreview && (
          <>
            <p style={{ color: 'var(--text-dim-2)', marginBottom: '0.6rem', fontSize: '0.9rem' }}>
              {saPreview.count} holding{saPreview.count === 1 ? '' : 's'} will be exported.
              {!saPreviewCurrent && ' Updating…'}
            </p>
            {saOverLimit && (
              <div className="alert alert-error">
                {saPreview.count} holdings match these filters, and Seeking Alpha takes at most {saPreview.max_rows} per file.
                Narrow the filters (for example one category at a time) and export in parts.
              </div>
            )}
            {saPreview.partial_cost > 0 && (
              <div className="alert alert-info">
                {saPreview.partial_cost} holding{saPreview.partial_cost === 1 ? ' is' : 's are'} held in an account with no recorded
                cost (marked &dagger;). Its Cost is the per-share cost of the shares whose cost is known, applied to every share.
              </div>
            )}
            {saPreview.check_symbols?.length > 0 && (
              <div className="alert alert-info">
                Check how Seeking Alpha spells these symbols before uploading (preferreds and other punctuated symbols differ by broker):{' '}
                {saPreview.check_symbols.join(', ')}.
              </div>
            )}
            {saExcluded.length > 0 && (
              <div className="alert alert-info">
                Left out because Seeking Alpha needs every column:{' '}
                {saExcluded.map(x => `${x.symbol} (${x.reason})`).join(', ')}.
              </div>
            )}
            {saRows.length > 0 && (
              <div style={{ maxHeight: '260px', overflowY: 'auto', marginBottom: '1rem', opacity: saPreviewCurrent ? 1 : 0.5 }}>
                <table className="data-table" style={{ width: '100%' }}>
                  <thead>
                    <tr>
                      <th>Symbol</th>
                      <th style={{ textAlign: 'right' }}>Quantity</th>
                      <th style={{ textAlign: 'right' }}>Cost</th>
                      <th>Date</th>
                    </tr>
                  </thead>
                  <tbody>
                    {saRows.map(r => (
                      <tr key={r.symbol}>
                        <td title={r.description || ''}>
                          {r.symbol}
                          {r.stored_symbols?.length > 0 && (
                            <span style={{ color: 'var(--text-dim-2)', fontSize: '0.8rem' }}>
                              {` (stored as ${r.stored_symbols.join(', ')})`}
                            </span>
                          )}
                        </td>
                        <td style={{ textAlign: 'right' }}>{formatSeekingAlphaNumber(r.quantity, 6)}</td>
                        <td style={{ textAlign: 'right' }} title={r.cost_partial ? 'Cost known for only some of these shares' : ''}>
                          {formatSeekingAlphaNumber(r.cost_per_share, 4)}{r.cost_partial ? ' \u2020' : ''}
                        </td>
                        <td>{r.date}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}

        <button
          className="btn btn-primary"
          onClick={handleSeekingAlphaExport}
          disabled={saLoading || !saPreviewCurrent || saPreview.count === 0 || saOverLimit}
        >
          {saLoading ? <><span className="spinner" /> Exporting...</> : 'Export for Seeking Alpha'}
        </button>
        {saError && <div className="alert alert-error" style={{ marginTop: '1rem' }}>{saError}</div>}
        {saSuccess && <div className="alert alert-success" style={{ marginTop: '1rem' }}>{saSuccess}</div>}
      </div>

      <div className="card" style={{ marginTop: '1.5rem' }}>
        <h2>Export Watchlist</h2>
        <p style={{ color: 'var(--text-dim-2)', marginBottom: '1rem' }}>
          Download your watchlist (tickers and notes). Watchlist is global &mdash; not tied to the
          selected portfolio. The exported file can be reimported on the Import page under the
          <strong> Generic Upload</strong> tab.
        </p>

        {watchlistCount === 0 ? (
          <div className="alert alert-info">
            No watchlist tickers to export. Add some on the Watchlist page first.
          </div>
        ) : (
          <>
            <p style={{ color: 'var(--text-dim-2)', marginBottom: '1rem', fontSize: '0.9rem' }}>
              {watchlistCount} ticker{watchlistCount === 1 ? '' : 's'} in watchlist.
            </p>
            <div style={{ display: 'flex', gap: '1rem' }}>
              <button
                className="btn btn-primary"
                onClick={() => handleWatchlistExport('excel')}
                disabled={wlLoading}
              >
                {wlLoading === 'excel' ? <><span className="spinner" /> Exporting...</> : 'Export Watchlist to Excel'}
              </button>
              <button
                className="btn btn-secondary"
                onClick={() => handleWatchlistExport('csv')}
                disabled={wlLoading}
              >
                {wlLoading === 'csv' ? <><span className="spinner" /> Exporting...</> : 'Export Watchlist to CSV'}
              </button>
            </div>
          </>
        )}
      </div>

      <div className="card" style={{ marginTop: '1.5rem' }}>
        <h2>Export Holdings with Transactions</h2>
        <p style={{ color: 'var(--text-dim-2)', marginBottom: '1rem' }}>
          Download one Excel workbook containing your holdings plus a Transactions sheet
          for the related ticker activity in the selected portfolio.
        </p>

        {isAggregate && (
          <p style={{ color: 'var(--text-dim-2)', marginBottom: '1rem' }}>
            Aggregate mode: holdings are split by portfolio sheet, and transactions are
            combined into one Transactions sheet with the source portfolio included.
          </p>
        )}

        {!hasData ? (
          <div className="alert alert-info">
            No holdings data to export. Import a portfolio first.
          </div>
        ) : (
          <div style={{ display: 'flex', gap: '1rem' }}>
            <button
              className="btn btn-primary"
              onClick={handleCombinedExport}
              disabled={combinedLoading}
            >
              {combinedLoading ? <><span className="spinner" /> Exporting...</> : 'Export Holdings + Transactions'}
            </button>
          </div>
        )}
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {success && <div className="alert alert-success">{success}</div>}
    </div>
  )
}
