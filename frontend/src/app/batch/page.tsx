'use client'

import { useCallback, useState } from 'react'
import { useDropzone } from 'react-dropzone'
import api from '@/lib/api'

interface BatchJob {
  job_id: string
  status: string
  total_count: number
  completed_count: number
  failed_count: number
}

export default function BatchPage() {
  const [files, setFiles] = useState<File[]>([])
  const [shareCode, setShareCode] = useState('')
  const [consent, setConsent] = useState(false)
  const [purpose, setPurpose] = useState('IDENTITY_VERIFICATION')
  const [loading, setLoading] = useState(false)
  const [job, setJob] = useState<BatchJob | null>(null)
  const [error, setError] = useState<string | null>(null)

  const onDrop = useCallback((dropped: File[]) => {
    setFiles((prev) => [...prev, ...dropped].slice(0, 100))
  }, [])

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      'application/zip': ['.zip'],
      'text/xml': ['.xml'],
      'application/xml': ['.xml'],
    },
    maxFiles: 100,
  })

  const containsZip = files.some((f) => f.name.toLowerCase().endsWith('.zip'))

  const pollJob = async (jobId: string) => {
    for (let i = 0; i < 60; i++) {
      await new Promise((r) => setTimeout(r, 3000))
      const res = await api.get(`/batch/${jobId}/status`)
      setJob(res.data)
      if (['COMPLETED', 'PARTIAL', 'FAILED'].includes(res.data.status)) return
    }
    setError('Batch is still processing. You can return to this job later.')
  }

  const handleSubmit = async () => {
    if (!files.length || !consent || (containsZip && !shareCode)) return
    setLoading(true)
    setError(null)

    const form = new FormData()
    files.forEach((f) => form.append('files', f))
    form.append('consent_obtained', 'true')
    form.append('consent_version', 'identity-verification-v1')
    form.append('purpose', purpose.trim() || 'IDENTITY_VERIFICATION')
    if (shareCode) form.append('password', shareCode)

    try {
      const res = await api.post('/batch', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      setJob({
        ...res.data,
        completed_count: 0,
        failed_count: 0,
      })
      await pollJob(res.data.job_id)
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Submission failed')
    } finally {
      setLoading(false)
    }
  }

  const progress = job
    ? Math.round(((job.completed_count + job.failed_count) / (job.total_count || 1)) * 100)
    : 0

  return (
    <div className="max-w-3xl mx-auto p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Bulk Offline e-KYC Verification</h1>
        <p className="text-gray-500 text-sm mt-2">
          Up to 100 signed Aadhaar Paperless Offline e-KYC ZIP/XML files per batch.
        </p>
      </div>

      <div
        {...getRootProps()}
        className={`border-2 border-dashed rounded-xl p-10 text-center cursor-pointer transition ${
          isDragActive ? 'border-blue-500 bg-blue-50' : 'border-gray-300 hover:border-blue-400'
        }`}
      >
        <input {...getInputProps()} />
        <p className="text-gray-500">
          {files.length ? `${files.length} file(s) selected` : 'Drop signed Offline e-KYC ZIP/XML files here'}
        </p>
      </div>

      {containsZip && (
        <input
          type="password"
          value={shareCode}
          onChange={(e) => setShareCode(e.target.value)}
          placeholder="Offline e-KYC Share Code"
          className="w-full border rounded-xl px-4 py-3"
        />
      )}

      <div className="space-y-2">
        <label htmlFor="batch-purpose" className="text-sm font-medium text-gray-700">Verification purpose</label>
        <input
          id="batch-purpose"
          type="text"
          value={purpose}
          onChange={(e) => setPurpose(e.target.value.toUpperCase().replace(/[^A-Z0-9_-]/g, '_').slice(0, 64))}
          list="batch-purpose-options"
          className="w-full border rounded-xl px-4 py-3"
          placeholder="IDENTITY_VERIFICATION"
        />
        <datalist id="batch-purpose-options">
          <option value="IDENTITY_VERIFICATION" />
          <option value="CUSTOMER_ONBOARDING" />
          <option value="EMPLOYEE_VERIFICATION" />
          <option value="VISITOR_ACCESS" />
          <option value="HOTEL_CHECKIN" />
          <option value="SERVICE_ACTIVATION" />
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
          Consent has been recorded for every person represented in this batch for the stated
          verification purpose, and each person has been informed of the applicable alternative
          identification route.
        </span>
      </label>

      <button
        onClick={handleSubmit}
        disabled={!files.length || !consent || loading || (containsZip && !shareCode)}
        className="w-full py-3 bg-blue-600 text-white rounded-xl font-semibold disabled:opacity-50"
      >
        {loading ? 'Processing…' : 'Submit Batch'}
      </button>

      {error && <div className="p-4 bg-red-50 border border-red-200 rounded-xl text-red-700">{error}</div>}

      {job && (
        <div className="p-6 bg-white border rounded-xl shadow-sm space-y-4">
          <div className="flex justify-between">
            <span className="font-medium">Job {job.job_id.slice(0, 8)}…</span>
            <span className="px-3 py-1 rounded-full text-sm font-medium bg-gray-100">
              {job.status}
            </span>
          </div>
          <div className="w-full bg-gray-100 rounded-full h-3">
            <div className="bg-blue-600 h-3 rounded-full" style={{ width: `${progress}%` }} />
          </div>
          <div className="flex justify-between text-sm text-gray-600">
            <span>{job.completed_count} completed</span>
            <span>{job.failed_count} failed</span>
            <span>{job.total_count} total</span>
          </div>
        </div>
      )}
    </div>
  )
}
