'use client'

import Link from 'next/link'

export default function Dashboard() {
  return (
    <div className="max-w-5xl mx-auto p-6 space-y-6">
      <div>
        <h1 className="text-3xl font-bold text-gray-900">Hotel Identity Verification</h1>
        <p className="text-gray-500 mt-2">Verify a consented UIDAI Paperless Offline e-KYC credential before check-in.</p>
      </div>
      <div className="grid md:grid-cols-3 gap-4">
        <Link href="/upload" className="bg-white border rounded-2xl p-6 shadow-sm hover:border-blue-500">
          <h2 className="font-semibold text-lg">Verify Guest</h2>
          <p className="text-sm text-gray-500 mt-2">Upload signed Offline e-KYC ZIP/XML and validate the UIDAI signature.</p>
        </Link>
        <Link href="/results" className="bg-white border rounded-2xl p-6 shadow-sm hover:border-blue-500">
          <h2 className="font-semibold text-lg">Find Verification</h2>
          <p className="text-sm text-gray-500 mt-2">Review credential authenticity and biometric authentication status.</p>
        </Link>
        <Link href="/reports" className="bg-white border rounded-2xl p-6 shadow-sm hover:border-blue-500">
          <h2 className="font-semibold text-lg">Audit & Reports</h2>
          <p className="text-sm text-gray-500 mt-2">Tenant-isolated verification reporting and exports.</p>
        </Link>
      </div>
      <div className="bg-amber-50 border border-amber-200 rounded-2xl p-5 text-sm text-amber-900">
        Aadhaar Secure QR is intentionally not decoded by a custom local verifier. Use UIDAI's official Aadhaar App/QR Scanner for that credential path.
      </div>
    </div>
  )
}
