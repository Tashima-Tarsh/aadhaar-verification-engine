'use client'

import { useState } from 'react'
import api from '@/lib/api'

export default function UploadPage() {
  const [file, setFile] = useState<File | null>(null)
  const [shareCode, setShareCode] = useState('')
  const [bookingId, setBookingId] = useState('')
  const [consent, setConsent] = useState(false)
  const [result, setResult] = useState<any>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function poll(requestId: string) {
    for (let i = 0; i < 45; i++) {
      await new Promise((resolve) => setTimeout(resolve, 2000))
      const response = await api.get(`/verify/${requestId}/status`)
      setResult(response.data)
      if (['COMPLETED', 'FAILED'].includes(response.data.status)) return
    }
    setError('Verification is still processing. Use Results to check it later.')
  }

  async function submit() {
    if (!file || !consent) return
    setLoading(true)
    setError('')
    setResult(null)
    try {
      const form = new FormData()
      form.append('file', file)
      form.append('reference_id', `HOTEL-${Date.now()}`)
      form.append('consent_confirmed', 'true')
      form.append('consent_text_version', 'hotel-checkin-v1')
      if (bookingId) form.append('booking_id', bookingId)
      if (shareCode) form.append('share_code', shareCode)
      const response = await api.post('/verify', form)
      setResult(response.data)
      if (['PENDING', 'PROCESSING'].includes(response.data.status)) await poll(response.data.request_id)
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Verification submission failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="max-w-2xl mx-auto p-6 space-y-5">
      <div>
        <h1 className="text-2xl font-bold">Verify Guest Aadhaar Credential</h1>
        <p className="text-sm text-gray-500 mt-1">Use the UIDAI Paperless Offline e-KYC ZIP/XML supplied by the guest.</p>
      </div>
      <div className="bg-white border rounded-2xl p-6 space-y-4">
        <input type="file" accept=".zip,.xml,application/zip,text/xml,application/xml" onChange={(e) => setFile(e.target.files?.[0] || null)} className="w-full" />
        <input value={bookingId} onChange={(e) => setBookingId(e.target.value)} placeholder="Hotel booking / check-in reference" className="w-full border rounded-xl p-3" />
        <input value={shareCode} onChange={(e) => setShareCode(e.target.value)} placeholder="UIDAI Offline e-KYC share code (ZIP only)" className="w-full border rounded-xl p-3" type="password" autoComplete="off" />
        <label className="flex gap-3 text-sm items-start">
          <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-1" />
          <span>The guest has explicitly consented to Aadhaar offline verification for hotel check-in and has been informed of the purpose and available alternative identification methods.</span>
        </label>
        <button onClick={submit} disabled={!file || !consent || loading} className="w-full bg-blue-700 text-white rounded-xl p-3 font-semibold disabled:opacity-50">
          {loading ? 'Verifying…' : 'Verify credential'}
        </button>
      </div>
      {error && <div className="bg-red-50 border border-red-200 text-red-700 rounded-xl p-4">{error}</div>}
      {result && (
        <div className="bg-white border rounded-2xl p-6 space-y-2">
          <div className="flex justify-between"><strong>{result.name || 'Verification'}</strong><span>{result.status}</span></div>
          <p>Credential: <strong>{result.credential_status}</strong></p>
          <p>Trust level: <strong>{result.trust_level}</strong></p>
          {result.masked_aadhaar && <p>Aadhaar: {result.masked_aadhaar}</p>}
          {result.signature_valid !== undefined && result.signature_valid !== null && <p>UIDAI signature: {result.signature_valid ? 'Valid' : 'Invalid'}</p>}
          {result.request_id && <p className="text-xs text-gray-500 break-all">Request ID: {result.request_id}</p>}
          {result.error_message && <p className="text-red-700">{result.error_message}</p>}
        </div>
      )}
    </div>
  )
}
