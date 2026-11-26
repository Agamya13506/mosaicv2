import { Component, Suspense, type ReactNode } from 'react';
import { WaterLoader } from './water-mark';

export class ScreenBoundary extends Component<{label:string; children:ReactNode}, {failed:boolean}> {
  state = {failed:false};
  static getDerivedStateFromError() { return {failed:true}; }
  render() {
    if (this.state.failed) return <div className="glass text-panel" role="alert"><p>{this.props.label} could not be opened.</p><button className="button" onClick={()=>location.reload()}>Reload workspace</button></div>;
    return <Suspense fallback={<WaterLoader label={'Opening '+this.props.label}/>}>{this.props.children}</Suspense>;
  }
}
