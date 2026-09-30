'use client'

import { useState } from 'react'
import api from '@/lib/api'

export default function ResultsPage() {
  const [requestId, setRequestId] = useState('')
  const [result, setResult] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function lookup() {
    if (!requestId.trim()) return
    setLoading(true)
    setError('')
    try {
      const response = await api.get(`/verify/${requestId.trim()}/status`)
      setResult(response.data)
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Verification not found')
    } finally {
      setLoading(false)
    }
  }

  const trusted = result?.trust_level === 'IDENTITY_AUTHENTICATED'
  const credentialVerified = result?.credential_status === 'VERIFIED'

  return (
    <div className="max-w-3xl mx-auto p-6 space-y-6">
      <h1 className="text-2xl font-bold">Verification Result</h1>
      <div className="flex gap-3">
        <input value={requestId} onChange={(e) => setRequestId(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && lookup()} placeholder="Verification request UUID" className="flex-1 border rounded-xl px-4 py-3" />
        <button onClick={lookup} disabled={loading} className="bg-blue-700 text-white px-6 rounded-xl font-semibold disabled:opacity-50">{loading ? '…' : 'Lookup'}</button>
      </div>
      {error && <div className="bg-red-50 border border-red-200 text-red-700 p-4 rounded-xl">{error}</div>}
      {result && (
        <div className="bg-white border rounded-2xl p-6 space-y-5 shadow-sm">
          <div className="flex justify-between gap-4 items-start">
            <div>
              <h2 className="text-xl font-semibold">{result.name || 'Guest identity'}</h2>
              <p className="text-sm text-gray-500">{result.masked_aadhaar || 'Aadhaar number is not stored'}</p>
            </div>
            <span className={`px-3 py-1 rounded-full text-xs font-semibold ${trusted ? 'bg-green-100 text-green-800' : credentialVerified ? 'bg-blue-100 text-blue-800' : 'bg-gray-100 text-gray-700'}`}>
              {trusted ? 'IDENTITY AUTHENTICATED' : credentialVerified ? 'CREDENTIAL VERIFIED' : result.credential_status}
            </span>
          </div>
          <div className="grid md:grid-cols-2 gap-4 text-sm">
            <div><span className="text-gray-500">Processing</span><div className="font-medium">{result.status}</div></div>
            <div><span className="text-gray-500">Trust level</span><div className="font-medium">{result.trust_level}</div></div>
            <div><span className="text-gray-500">UIDAI signature</span><div className="font-medium">{result.signature_valid === true ? 'VALID' : result.signature_valid === false ? 'INVALID' : 'NOT AVAILABLE'}</div></div>
            <div><span className="text-gray-500">Biometric authentication</span><div className="font-medium">{result.biometric_status || 'NOT PERFORMED'}</div></div>
            <div><span className="text-gray-500">DOB/YOB</span><div className="font-medium">{result.dob || '—'}</div></div>
            <div><span className="text-gray-500">Gender</span><div className="font-medium">{result.gender || '—'}</div></div>
          </div>
          {result.biometric_transaction_id && <p className="text-xs text-gray-500">Biometric transaction: {result.biometric_transaction_id}</p>}
          {result.error_message && <div className="bg-red-50 p-3 rounded-xl text-red-700 text-sm">{result.error_message}</div>}
        </div>
      )}
    </div>
  )
}
