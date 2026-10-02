'use client'

import { useCallback, useState } from 'react'
import { useDropzone } from 'react-dropzone'
import api from '@/lib/api'

interface VerifyResult {
  request_id: string
  reference_id: string
  status: string
  verification_outcome?: string
  name?: string
  dob?: string
  gender?: string
  masked_aadhaar?: string
  credential_signature_valid?: boolean
  biometric_mode?: string
  biometric_result?: string
  risk_score?: string
  processing_time_ms?: number
  error_message?: string
}

export default function UploadPage() {
  const [file, setFile] = useState<File | null>(null)
  const [shareCode, setShareCode] = useState('')
  const [consent, setConsent] = useState(false)
  const [purpose, setPurpose] = useState('IDENTITY_VERIFICATION')
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<VerifyResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  const onDrop = useCallback((files: File[]) => {
    if (files[0]) {
      setFile(files[0])
      setShareCode('')
      setResult(null)
      setError(null)
    }
  }, [])

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      'application/zip': ['.zip'],
      'text/xml': ['.xml'],
      'application/xml': ['.xml'],
    },
    maxFiles: 1,
    maxSize: 20 * 1024 * 1024,
    onDropRejected: () => setError('Choose one Offline e-KYC ZIP/XML file up to 20 MB.'),
  })

  const pollStatus = async (requestId: string) => {
    for (let i = 0; i < 45; i++) {
      await new Promise((r) => setTimeout(r, 2000))
      const res = await api.get(`/verify/${requestId}/status`)
      setResult(res.data)
      if (res.data.status === 'COMPLETED' || res.data.status === 'FAILED') return
    }
    setError('Verification is still processing. Use Results to check this request later.')
  }

  const handleSubmit = async () => {
    if (!file || !consent) return
    setLoading(true)
    setError(null)
    setResult(null)

    const form = new FormData()
    form.append('file', file)
    form.append('reference_id', `IDV-${Date.now()}`)
    form.append('consent_obtained', 'true')
    form.append('consent_version', 'identity-verification-v1')
    form.append('purpose', purpose.trim() || 'IDENTITY_VERIFICATION')
    if (shareCode) form.append('password', shareCode)

    try {
      const res = await api.post('/verify', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      setResult(res.data)
      if (res.data.status === 'PENDING' || res.data.status === 'PROCESSING') {
        await pollStatus(res.data.request_id)
      }
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Submission failed')
    } finally {
      setLoading(false)
    }
  }

  const verified = result?.verification_outcome === 'CREDENTIAL_VERIFIED' ||
    result?.verification_outcome === 'IDENTITY_AUTHENTICATED'

  return (
    <div className="max-w-2xl mx-auto p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Aadhaar Identity Verification</h1>
        <p className="text-sm text-gray-500 mt-2">
          Upload your signed Aadhaar Paperless Offline e-KYC ZIP or XML.
          This checks the digital signature and shows the verified document details.
        </p>
      </div>

      <div
        {...getRootProps()}
        className={`border-2 border-dashed rounded-xl p-10 text-center cursor-pointer transition ${
          isDragActive ? 'border-blue-500 bg-blue-50' : 'border-gray-300 hover:border-blue-400'
        }`}
      >
        <input {...getInputProps()} />
        <p className="text-gray-600">
          {file ? file.name : 'Drop Offline e-KYC ZIP/XML here, or select a file'}
        </p>
      </div>

      {file?.name.toLowerCase().endsWith('.zip') && (
        <input
          type="password"
          value={shareCode}
          onChange={(e) => setShareCode(e.target.value)}
          placeholder="Offline e-KYC Share Code"
          className="w-full border rounded-xl px-4 py-3"
        />
      )}

      <div className="space-y-2">
        <label htmlFor="purpose" className="text-sm font-medium text-gray-700">Verification purpose</label>
        <input
          id="purpose"
          type="text"
          value={purpose}
          onChange={(e) => setPurpose(e.target.value.toUpperCase().replace(/[^A-Z0-9_-]/g, '_').slice(0, 64))}
          list="verification-purpose-options"
          className="w-full border rounded-xl px-4 py-3"
          placeholder="IDENTITY_VERIFICATION"
        />
        <datalist id="verification-purpose-options">
          <option value="IDENTITY_VERIFICATION" />
          <option value="CUSTOMER_ONBOARDING" />
          <option value="EMPLOYEE_VERIFICATION" />
          <option value="VISITOR_ACCESS" />
          <option value="HOTEL_CHECKIN" />
          <option value="SERVICE_ACTIVATION" />
          <option value="SELF_TEST" />
        </datalist>
      </div>

      <label className="flex gap-3 items-start border rounded-xl p-4 bg-white">
        <input
          type="checkbox"
          checked={consent}
          onChange={(e) => setConsent(e.target.checked)}
          className="mt-1"
        />
        <span className="text-sm text-gray-700">
          The person being verified has been informed of the stated Aadhaar verification
          purpose, has provided explicit consent, and has been informed of the applicable
          alternative identification route.
        </span>
      </label>

      <button
        onClick={handleSubmit}
        disabled={!file || !consent || loading || (file?.name.toLowerCase().endsWith('.zip') && !shareCode)}
        className="w-full py-3 bg-blue-600 text-white rounded-xl font-semibold disabled:opacity-50"
      >
        {loading ? 'Verifying…' : 'Verify Aadhaar Credential'}
      </button>

      {error && <div className="p-4 bg-red-50 border border-red-200 rounded-xl text-red-700">{error}</div>}

      {result && (
        <div className="p-6 bg-white border rounded-xl shadow-sm space-y-3">
          <div className="flex justify-between items-center">
            <h2 className="font-semibold text-lg">Verification Result</h2>
            <span className={`px-3 py-1 rounded-full text-sm font-medium ${
              verified ? 'bg-green-100 text-green-700' :
              result.status === 'FAILED' ? 'bg-red-100 text-red-700' :
              'bg-yellow-100 text-yellow-700'
            }`}>
              {result.verification_outcome || result.status}
            </span>
          </div>
          {result.name && <p><span className="text-gray-500">Name:</span> {result.name}</p>}
          {result.dob && <p><span className="text-gray-500">DOB:</span> {result.dob}</p>}
          {result.gender && <p><span className="text-gray-500">Gender:</span> {result.gender}</p>}
          {result.masked_aadhaar && <p><span className="text-gray-500">Aadhaar:</span> {result.masked_aadhaar}</p>}
          {typeof result.credential_signature_valid === 'boolean' && (
            <p>
              <span className="text-gray-500">UIDAI signature:</span>{' '}
              {result.credential_signature_valid ? '✓ Valid' : '✗ Invalid'}
            </p>
          )}
          {result.error_message && <p className="text-red-600 text-sm">{result.error_message}</p>}
          <p className="text-xs text-gray-400">Request ID: {result.request_id}</p>
        </div>
      )}
    </div>
  )
}
