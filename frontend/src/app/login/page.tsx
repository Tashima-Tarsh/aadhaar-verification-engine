'use client'

import { FormEvent, useState } from 'react'
import axios from 'axios'
import { useRouter } from 'next/navigation'

export default function LoginPage() {
  const router = useRouter()
  const [tenant, setTenant] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setLoading(true)
    setError('')
    try {
      const body = new URLSearchParams()
      body.set('username', tenant)
      body.set('password', apiKey)
      await axios.post('/api/v1/auth/browser-login', body, {
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        withCredentials: true,
      })
      setApiKey('')
      router.push('/upload')
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Login failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="max-w-md mx-auto p-6 mt-12">
      <div className="bg-white border rounded-2xl p-6 shadow-sm">
        <h1 className="text-2xl font-bold mb-2">Identity Operator Login</h1>
        <p className="text-sm text-gray-500 mb-6">
          Use the tenant name and API key issued by the platform administrator.
          The API key is exchanged for an HttpOnly browser session and is never retained in browser-readable storage.
        </p>
        <form onSubmit={submit} className="space-y-4">
          <input
            value={tenant}
            onChange={(e) => setTenant(e.target.value)}
            placeholder="Tenant / organisation name"
            className="w-full border rounded-xl px-4 py-3"
            autoComplete="username"
          />
          <input
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder="Tenant API key"
            type="password"
            className="w-full border rounded-xl px-4 py-3"
            autoComplete="current-password"
          />
          {error && <div className="text-sm text-red-600">{error}</div>}
          <button
            disabled={loading || !tenant || !apiKey}
            className="w-full rounded-xl bg-blue-600 text-white py-3 font-semibold disabled:opacity-50"
          >
            {loading ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
      </div>
    </div>
  )
}
