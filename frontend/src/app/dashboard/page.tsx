'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import api from '@/lib/api'

interface Summary {
  total_verifications: number
  completed: number
  failed: number
  risk_breakdown: Record<string, number>
  avg_processing_time_ms: number
}

export default function Dashboard() {
  const [summary, setSummary] = useState<Summary | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get('/reports/summary?days=30')
      .then((r) => setSummary(r.data))
      .catch((e) => setError(e?.response?.status === 401 ? 'Sign in to view the identity dashboard.' : 'Dashboard unavailable'))
  }, [])

  return (
    <div className="max-w-5xl mx-auto p-6 space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-3xl font-bold text-gray-900">Aadhaar Identity Verification & Trust Gateway</h1>
          <p className="text-gray-500 mt-2">
            Consent-based Aadhaar offline credential verification with optional authorised biometric authentication.
          </p>
        </div>
        <Link href="/upload" className="px-5 py-3 bg-blue-600 text-white rounded-xl font-semibold">
          New verification
        </Link>
      </div>

      {error && (
        <div className="border rounded-xl p-4 bg-yellow-50 text-yellow-800">
          {error} <Link href="/login" className="underline font-medium">Login</Link>
        </div>
      )}

      {summary && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="bg-white border rounded-xl p-5">
            <p className="text-sm text-gray-500">30-day requests</p>
            <p className="text-3xl font-bold">{summary.total_verifications}</p>
          </div>
          <div className="bg-white border rounded-xl p-5">
            <p className="text-sm text-gray-500">Completed</p>
            <p className="text-3xl font-bold">{summary.completed}</p>
          </div>
          <div className="bg-white border rounded-xl p-5">
            <p className="text-sm text-gray-500">Failed</p>
            <p className="text-3xl font-bold">{summary.failed}</p>
          </div>
          <div className="bg-white border rounded-xl p-5">
            <p className="text-sm text-gray-500">Average processing</p>
            <p className="text-3xl font-bold">{Math.round(summary.avg_processing_time_ms)}ms</p>
          </div>
        </div>
      )}

      <div className="grid md:grid-cols-3 gap-4">
        <Link href="/upload" className="bg-white border rounded-xl p-5 hover:border-blue-400">
          <h2 className="font-semibold">Verify Aadhaar credential</h2>
          <p className="text-sm text-gray-500 mt-2">Validate signed Offline e-KYC ZIP/XML with recorded consent.</p>
        </Link>
        <Link href="/results" className="bg-white border rounded-xl p-5 hover:border-blue-400">
          <h2 className="font-semibold">Lookup result</h2>
          <p className="text-sm text-gray-500 mt-2">Review credential authenticity and biometric outcome.</p>
        </Link>
        <Link href="/reports" className="bg-white border rounded-xl p-5 hover:border-blue-400">
          <h2 className="font-semibold">Audit reports</h2>
          <p className="text-sm text-gray-500 mt-2">Tenant-scoped operational and verification reporting.</p>
        </Link>
      </div>
    </div>
  )
}
