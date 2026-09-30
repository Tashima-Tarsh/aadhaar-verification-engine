'use client'

import { FormEvent, useState } from 'react'
import { useRouter } from 'next/navigation'
import axios from 'axios'

export default function LoginPage() {
  const router = useRouter()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setLoading(true)
    setError('')
    try {
      const body = new URLSearchParams({ username: email, password })
      await axios.post('/api/v1/auth/token', body, {
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        withCredentials: true,
      })
      router.replace('/dashboard')
      router.refresh()
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Login failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="max-w-md mx-auto mt-20 bg-white border rounded-2xl p-8 shadow-sm">
      <h1 className="text-2xl font-bold">Hotel Identity Gateway</h1>
      <p className="text-sm text-gray-500 mt-2 mb-6">Staff sign-in</p>
      <form onSubmit={submit} className="space-y-4">
        <input className="w-full border rounded-xl p-3" type="email" placeholder="Work email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <input className="w-full border rounded-xl p-3" type="password" placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        {error && <div className="text-sm text-red-700 bg-red-50 p-3 rounded-xl">{error}</div>}
        <button className="w-full rounded-xl bg-blue-700 text-white p-3 font-semibold disabled:opacity-50" disabled={loading}>
          {loading ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </div>
  )
}
