import { NextRequest, NextResponse } from 'next/server'

export function middleware(request: NextRequest) {
  const authenticated = Boolean(request.cookies.get('hotel_access_token')?.value)
  if (!authenticated) {
    const login = new URL('/login', request.url)
    login.searchParams.set('next', request.nextUrl.pathname)
    return NextResponse.redirect(login)
  }
  return NextResponse.next()
}

export const config = {
  matcher: ['/dashboard/:path*', '/upload/:path*', '/results/:path*', '/reports/:path*'],
}
