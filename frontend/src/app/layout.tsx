import './globals.css'
import type { Metadata } from 'next'
import { Inter } from 'next/font/google'
import Link from 'next/link'
import LogoutButton from '@/components/LogoutButton'

const inter = Inter({ subsets: ['latin'] })

export const metadata: Metadata = {
  title: 'Aadhaar Identity Verification & Trust Gateway',
  description: 'Consent-based Aadhaar credential verification and identity trust infrastructure',
}

const navItems = [
  { href: '/dashboard', label: 'Dashboard' },
  { href: '/upload', label: 'Verify' },
  { href: '/batch', label: 'Bulk' },
  { href: '/results', label: 'Results' },
  { href: '/reports', label: 'Reports' },
  { href: '/login', label: 'Login' },
]

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className={`${inter.className} bg-gray-50 min-h-screen`}>
        <nav className="bg-white border-b px-6 py-3 flex items-center gap-8 sticky top-0 z-50">
          <span className="font-bold text-blue-700 text-lg tracking-tight">IDENTITY TRUST GATEWAY</span>
          <div className="flex gap-6 flex-wrap items-center">
            {navItems.map(({ href, label }) => (
              <Link
                key={href}
                href={href}
                className="text-sm text-gray-600 hover:text-blue-600 font-medium transition"
              >
                {label}
              </Link>
            ))}
            <LogoutButton />
          </div>
        </nav>
        <main className="p-6">{children}</main>
      </body>
    </html>
  )
}
