'use client'
import { useEffect } from 'react'
import Link from 'next/link'
export default function Home() {
  useEffect(() => { window.location.replace('/login/') }, [])
  return <Link href="/login/">Open operator login</Link>
}
