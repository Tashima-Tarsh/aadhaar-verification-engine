'use client'

import { useRouter } from 'next/navigation'
import { useState } from 'react'
import api from '@/lib/api'

export default function LogoutButton() {
  const router = useRouter()
  const [busy, setBusy] = useState(false)

  const logout = async () => {
    setBusy(true)
    try {
      await api.post('/auth/logout')
    } finally {
      router.push('/login')
      router.refresh()
      setBusy(false)
    }
  }

  return (
    <button
      type="button"
      onClick={logout}
      disabled={busy}
      className="text-sm text-gray-600 hover:text-blue-600 font-medium transition disabled:opacity-50"
    >
      {busy ? 'Signing out…' : 'Sign out'}
    </button>
  )
}
