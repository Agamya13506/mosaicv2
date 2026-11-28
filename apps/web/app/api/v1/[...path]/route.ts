/**
 * Same-origin API proxy — /api/v1/* → MOSAIC_API_URL/api/v1/*
 *
 * Why this exists:
 *   The browser always calls https://mosaicv2.vercel.app/api/v1/...
 *   Vercel forwards the request server-side to wherever MOSAIC_API_URL points
 *   (e.g. your Cloudflare Tunnel URL or a Render/Railway deployment).
 *
 *   Benefits:
 *   - No CORS issues: the browser talks only to mosaicv2.vercel.app.
 *   - No ISP / ad-blocker blocks on *.trycloudflare.com.
 *   - Works on every preview URL automatically.
 *   - MOSAIC_API_URL is a server-side-only env var — it never leaks to the browser.
 */

import { NextRequest, NextResponse } from 'next/server';

const UPSTREAM = (process.env.MOSAIC_API_URL ?? 'http://localhost:8000').replace(/\/+$/, '');

// Next.js 15: params is a Promise that must be awaited.
type RouteContext = { params: Promise<{ path: string[] }> };

async function proxy(req: NextRequest, ctx: RouteContext): Promise<NextResponse> {
  const { path: segments } = await ctx.params;
  const path = segments.join('/');
  const search = req.nextUrl.search;
  const url = `${UPSTREAM}/api/v1/${path}${search}`;

  const headers = new Headers();
  // Forward Content-Type for POST bodies; skip host/origin so upstream CORS is not confused.
  const ct = req.headers.get('content-type');
  if (ct) headers.set('content-type', ct);
  const adminToken = req.headers.get('x-admin-token');
  if (adminToken) headers.set('x-admin-token', adminToken);

  let body: BodyInit | null = null;
  if (req.method === 'POST') {
    body = await req.arrayBuffer();
  }

  let upstream: Response;
  try {
    upstream = await fetch(url, {
      method: req.method,
      headers,
      body,
      // Vercel Functions time out at 10s on hobby plan; keep under that.
      signal: AbortSignal.timeout(9000),
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    return NextResponse.json({ error: { message: 'API proxy could not reach the backend.', detail: message } }, { status: 502 });
  }

  const responseBody = await upstream.arrayBuffer();
  const responseHeaders = new Headers();
  const contentType = upstream.headers.get('content-type');
  if (contentType) responseHeaders.set('content-type', contentType);

  return new NextResponse(responseBody, { status: upstream.status, headers: responseHeaders });
}

export const GET  = (req: NextRequest, ctx: RouteContext) => proxy(req, ctx);
export const POST = (req: NextRequest, ctx: RouteContext) => proxy(req, ctx);

// Vercel Edge is not suitable here because we need secrets; keep Node runtime.
export const runtime = 'nodejs';
// Disable static caching — these are live API calls.
export const dynamic = 'force-dynamic';
