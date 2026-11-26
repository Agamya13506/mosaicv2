'use client';

import { useEffect, useRef } from 'react';
import { entryRevealMs, waterEntryEvent } from './water-entry-motion';
import { fragmentSource, vertexSource } from './water-shader';

export function WaterSurface() {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const surface = canvas.current;
    const gl = surface?.getContext('webgl', {
      alpha: false, antialias: false, depth: false, powerPreference: 'low-power'
    });
    if (!surface || !gl) return;
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    let frame = 0, last = 0, time = 0;
    let program: WebGLProgram | null = null;
    let buffer: WebGLBuffer | null = null;
    let sizeUniform: WebGLUniformLocation | null;
    let timeUniform: WebGLUniformLocation | null;

    let diveStart = -Infinity;
    let diveUniform: WebGLUniformLocation | null;
    function dive() { diveStart = performance.now(); }
    function draw(now: number) {
      if (!motion.matches) frame = requestAnimationFrame(draw);
      if (last && now - last < 1000 / 30 - 1) return;
      if (last) time += Math.min(now - last, 100) / 1000;
      last = now;
      const phase = Math.max(0, (now - diveStart) / entryRevealMs);
      const strength = phase <= 1 ? phase * phase * (3 - 2 * phase)
        : Math.pow(Math.max(0, 1 - (phase - 1) / .72), 2);
      gl!.uniform1f(diveUniform, motion.matches ? 0 : strength);
      gl!.uniform1f(timeUniform, time);
      gl!.drawArrays(gl!.TRIANGLES, 0, 3);
    }
    function resize() {
      cancelAnimationFrame(frame);
      if (!program || document.hidden || gl!.isContextLost()) return;
      const width = surface!.clientWidth, height = surface!.clientHeight;
      if (!width || !height) return;
      const ratio = Math.min(devicePixelRatio, 1.5, Math.sqrt(2600000 / (width * height)));
      surface!.width = Math.round(width * ratio);
      surface!.height = Math.round(height * ratio);
      gl!.viewport(0, 0, surface!.width, surface!.height);
      gl!.uniform2f(sizeUniform, surface!.width, surface!.height);
      last = 0;
      draw(performance.now());
      surface!.style.opacity = '1';
    }
    function initialize() {
      const context = gl!;
      const linked = context.createProgram();
      if (!linked) return;
      for (const [type, source] of [[context.VERTEX_SHADER, vertexSource], [context.FRAGMENT_SHADER, fragmentSource]] as const) {
        const shader = context.createShader(type);
        if (!shader) { context.deleteProgram(linked); return; }
        context.shaderSource(shader, source);
        context.compileShader(shader);
        context.attachShader(linked, shader);
        context.deleteShader(shader);
      }
      context.linkProgram(linked);
      if (!context.getProgramParameter(linked, context.LINK_STATUS)) { context.deleteProgram(linked); return; }
      program = linked;
      context.useProgram(program);
      buffer = context.createBuffer();
      context.bindBuffer(context.ARRAY_BUFFER, buffer);
      context.bufferData(context.ARRAY_BUFFER, new Float32Array([-1,-1,3,-1,-1,3]), context.STATIC_DRAW);
      const position = context.getAttribLocation(program,'position');
      context.enableVertexAttribArray(position);
      context.vertexAttribPointer(position,2,context.FLOAT,false,0,0);
      sizeUniform = context.getUniformLocation(program,'resolution');
      diveUniform = context.getUniformLocation(program,'dive');
      timeUniform = context.getUniformLocation(program,'time');
      resize();
    }
    function lost(event: Event) {
      event.preventDefault();
      cancelAnimationFrame(frame);
      surface!.style.opacity = '0';
      program = null; buffer = null;
    }
    initialize();
    window.addEventListener(waterEntryEvent, dive);
    window.addEventListener('resize',resize);
    document.addEventListener('visibilitychange',resize);
    motion.addEventListener('change',resize);
    surface.addEventListener('webglcontextlost',lost);
    surface.addEventListener('webglcontextrestored',initialize);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener(waterEntryEvent, dive);
      window.removeEventListener('resize',resize);
      document.removeEventListener('visibilitychange',resize);
      motion.removeEventListener('change',resize);
      surface.removeEventListener('webglcontextlost',lost);
      surface.removeEventListener('webglcontextrestored',initialize);
      gl.deleteBuffer(buffer);
      gl.deleteProgram(program);
    };
  }, []);
  return <canvas ref={canvas} className="water-surface" aria-hidden="true" style={{opacity:0}}/>;
}
