import { DelhiShell } from '../delhi/shell';
import '../delhi/delhi.css';
export default function Layout({children}:{children:React.ReactNode}) {
  return <DelhiShell>{children}</DelhiShell>;
}
