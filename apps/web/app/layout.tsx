import WaterFeedback from './water-feedback';
import type { Metadata } from 'next';
import './globals.css';
export const metadata: Metadata = { title: 'MOSAIC · Mobility intelligence', description: 'A considered next move for urban mobility.' };
export default function Layout({children}:{children:React.ReactNode}) { return <html lang="en"><body><WaterFeedback/>{children}</body></html>; }
