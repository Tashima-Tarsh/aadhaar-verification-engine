'use client'

import { useEffect, useState } from 'react'
import api from '@/lib/api'

export default function ReportsPage() {
  const [summary, setSummary] = useState<any>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get('/reports/summary?days=30')
      .then((r) => setSummary(r.data))
      .catch((e) => setError(e?.response?.data?.detail || 'Unable to load reports'))
  }, [])

  async function exportCsv() {
    try {
      const response = await api.get('/reports/export/csv?days=30', { responseType: 'blob' })
      const url = URL.createObjectURL(response.data)
      const a = document.createElement('a')
      a.href = url
      a.download = 'hotel_identity_verifications.csv'
      a.click()
      URL.revokeObjectURL(url)
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Unable to export report')
    }
  }

  return (
    <div className="max-w-4xl mx-auto p-6 space-y-6">
      <div className="flex justify-between items-center">
        <h1 className="text-2xl font-bold">Verification Report</h1>
        <button onClick={exportCsv} className="bg-blue-700 text-white rounded-xl px-4 py-2">Export CSV</button>
      </div>
      {error && <div className="text-red-700 bg-red-50 border border-red-200 p-3 rounded-xl">{error}</div>}
      {summary && (
        <>
          <div className="grid md:grid-cols-4 gap-4">
            {[
              ['Total', summary.total_verifications],
              ['Completed', summary.completed],
              ['Failed', summary.failed],
              ['Avg ms', Math.round(summary.avg_processing_time_ms)],
            ].map(([label, value]) => (
              <div key={label as string} className="bg-white border rounded-2xl p-5">
                <div className="text-2xl font-bold">{value}</div>
                <div className="text-sm text-gray-500">{label}</div>
              </div>
            ))}
          </div>
          <div className="bg-white border rounded-2xl p-5">
            <h2 className="font-semibold mb-3">Risk distribution</h2>
            <div className="grid sm:grid-cols-4 gap-3">
              {Object.entries(summary.risk_breakdown || {}).map(([key, value]) => (
                <div key={key} className="border rounded-xl p-3">
                  <div className="font-semibold">{String(value)}</div>
                  <div className="text-xs text-gray-500">{key}</div>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  )
}
