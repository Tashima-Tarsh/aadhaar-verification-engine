'use client'

import { useRouter } from 'next/navigation'
import api from '@/lib/api'

export default function LogoutButton() {
  const router = useRouter()

  async function logout() {
    try {
      await api.post('/auth/logout')
    } finally {
      router.replace('/login')
      router.refresh()
    }
  }

  return (
    <button onClick={logout} className="text-sm text-gray-500 hover:text-blue-700">
      Sign out
    </button>
  )
}
