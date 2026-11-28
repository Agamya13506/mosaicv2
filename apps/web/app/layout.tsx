import WaterFeedback from './water-feedback';
import type { Metadata, Viewport } from 'next';
import './globals.css';
export const metadata: Metadata = { title: 'MOSAIC · Mobility intelligence', description: 'A considered next move for urban mobility.' };
export const viewport: Viewport = { width: 'device-width', initialScale: 1, viewportFit: 'cover' };
export default function Layout({children}:{children:React.ReactNode}) { return <html lang="en"><body><WaterFeedback/>{children}</body></html>; }
